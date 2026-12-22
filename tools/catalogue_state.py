"""Validate, restore and persist catalogue state without importing PR data into production."""
import csv
import hashlib
import io
import os
import tempfile
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
if __package__:
    from .catalogue_triggers import CATALOGUE, RAW, matches
else:
    from catalogue_triggers import CATALOGUE, RAW, matches

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

# Pages runs from a parent workspace with the source checkout under pipeline/.
SOURCE_DIR = str(Path(__file__).resolve().parents[1] / "src-py")

DETAILS = Path("steam-appdetails")
TAGS = Path("steam-tags")
MARKERS = {
    DETAILS / "cache-locale.json": {"language": "english", "country": "fr"},
    TAGS / "context.json": {"language": "english", "country": "FR", "top": 20, "version": 1},
}

def read_json(path):
    if not path.is_file() or any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError(f"Expected a regular cache file: {path}")
    return json.loads(path.read_text(encoding="utf-8-sig"))

def entries(root):
    for relative, expected in MARKERS.items():
        if read_json(root / relative) != expected:
            raise ValueError(f"Incompatible cache marker: {relative}")
        yield relative
    for directory in (DETAILS / "raw", TAGS):
        for path in sorted((root / directory).glob("*.json")):
            if not re.fullmatch(r"[0-9]+\.json", path.name):
                continue
            if int(path.stem) <= 0:
                raise ValueError(f"Invalid App ID: {path}")
            value = read_json(path)
            if directory == DETAILS / "raw":
                valid = isinstance(value, dict) and isinstance(value.get(path.stem), dict) and isinstance(value[path.stem].get("success"), bool)
            else:
                valid = isinstance(value, dict) and value.get("appid") == path.stem and isinstance(value.get("pairs"), list) and all(
                    isinstance(pair, list) and len(pair) == 2 and isinstance(pair[0], str) and isinstance(pair[1], int) and pair[1] >= 0
                    for pair in value["pairs"]
                )
            if not valid:
                raise ValueError(f"Invalid cache entry: {path}")
            yield directory / path.name
    names = TAGS / "tag_names.json"
    if (root / names).exists():
        value = read_json(root / names)
        if not isinstance(value, dict) or not all(isinstance(v, str) for v in value.values()):
            raise ValueError("Invalid tag dictionary")
        yield names


ROOT = Path("data")
SNAPSHOT = Path("catalogue-snapshot")
OUTPUTS = ("boosteroid-curated.csv", "boosteroid-only_steam_curated.csv",
           "boosteroid-catalogue.html", "boosteroid-catalogue.json", "run-provenance.json")
PAIR = OUTPUTS[:2]
PRICE = Path("steam-price-watch/state.json")
XBOX_PRICE = Path("xbox-price-watch/state.json")
XBOX_METADATA = Path("cache/xbox-metadata/state.json")
RECOVERY = Path("output/steam-appid-recovery.json")
RAW_PATH = Path("input/boosteroid-catalogue.csv")
HEADERS = "id,title,is_free,price_status,collection,developer,publisher,genres,genre_ids,unavailable,store_urls,maintenance,controller_support,platforms,price_type,url".split(",")

def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])

def digest(path):
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError(f"Unsafe file: {path}")
    if not path.exists():
        return None
    if not path.is_file():
        raise ValueError(f"Unsafe file: {path}")
    return hashlib.sha256(path.read_bytes()).hexdigest()

def copy(source, destination):
    digest(source)
    if not source.is_file():
        raise ValueError(f"Missing file: {source}")
    if any(p.is_symlink() for p in (destination, *destination.parents)):
        raise ValueError(f"Unsafe destination: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)

def json_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")

def cache_copy(source, destination):
    selected = list(entries(source))
    for relative in selected:
        copy(source / relative, destination / relative)

def api(path):
    return json.loads(subprocess.check_output(["gh", "api", path]))

def restore_artifact(name, destination):
    """Retrieve a previous same-PR artifact, not a shared preview or a future run."""
    repository = os.environ["GITHUB_REPOSITORY"]
    query = f"repos/{repository}/actions/artifacts?name={name}&per_page=100"
    artifacts = api(query)
    if artifacts["total_count"] > 100:
        raise ValueError("Too many retained artifacts to establish latest state")
    available = [a for a in artifacts["artifacts"] if not a["expired"] and a.get("workflow_run")]
    if not available:
        raise ValueError("No previous retained PR artifact")
    latest = max(available, key=lambda a: (a["workflow_run"]["id"], a["created_at"], a["id"]))
    run_id = latest["workflow_run"]["id"]
    run = api(f"repos/{repository}/actions/runs/{run_id}")
    if (run["path"] != ".github/workflows/build-catalogue.yml"
            or run["head_repository"]["full_name"] != repository
            or run["head_branch"] != os.environ["BUILD_BRANCH"]
            or run["event"] not in ("pull_request", "workflow_dispatch")):
        raise ValueError("Artifact origin does not match this PR")
    subprocess.run(["gh", "run", "download", str(run_id), "--name", name,
                    "--dir", str(destination)], check=True)
    meta = read_json(destination / "state-provenance.json" if name.startswith("pr-state-")
                     else destination / "run-provenance.json")
    if (int(meta["pr"]) != int(os.environ["BUILD_PR"]) or
            int(meta["workflow_run_id"]) != run_id or meta["pipeline_commit"] != run["head_sha"] or
            not 1 <= int(meta["workflow_run_attempt"]) <= run["run_attempt"] or
            int(meta["workflow_run_number"]) != run["run_number"]):
        raise ValueError("Artifact provenance does not match its originating PR run")
    attempt = int(meta["workflow_run_attempt"])
    if run_id == int(os.environ["GITHUB_RUN_ID"]) and attempt >= int(os.environ["GITHUB_RUN_ATTEMPT"]):
        raise ValueError("Artifact does not predate this attempt")
    if name.startswith("pr-output-"):
        previous = api(f"repos/{repository}/actions/runs/{run_id}/attempts/{attempt}")
        if previous["conclusion"] != "success":
            raise ValueError("Previous output attempt was not successful")
    return meta

def price_check(path):
    sys.path.insert(0, SOURCE_DIR)
    from steam_price_history import load_state
    load_state(path)

def xbox_price_check(path):
    sys.path.insert(0, SOURCE_DIR)
    from xbox_price_history import load_state
    load_state(path)


def validated_xbox_metadata_digest(path):
    """Treat an absent or malformed optional provider cache as unavailable."""
    if not path.exists() and not path.is_symlink():
        return None
    try:
        # Validate ancestor paths before reading cache contents.
        if any(p.is_symlink() for p in (path, *path.parents)):
            raise ValueError("Unsafe Xbox metadata cache path")
        sys.path.insert(0, SOURCE_DIR)
        from refresh_xbox_metadata import load_cache
        load_cache(path)
        return digest(path)
    except (OSError, ValueError, RecursionError):
        print("::warning::Ignoring an invalid Xbox metadata cache; continuing without it.")
        return None


def restore_xbox_metadata(source, destination, *, expected=None, check_provenance=False):
    checksum = validated_xbox_metadata_digest(source)
    if checksum is None:
        return
    if check_provenance and checksum != expected:
        print("::warning::Ignoring an Xbox metadata cache with mismatched PR provenance.")
        return
    copy(source, destination)


def source_fingerprint(root, *, html_only=False):
    """Hash tracked catalogue dependencies; generated output and docs are excluded."""
    records = git(root, "ls-tree", "-r", "-z", "HEAD").split(b"\0")
    selected = []
    for record in records:
        if not record:
            continue
        info, raw_path = record.split(b"\t", 1)
        path = os.fsdecode(raw_path)
        if matches(path, CATALOGUE) and not (html_only and matches(path, RAW)):
            selected.append(record)
    return hashlib.sha256(b"\0".join(selected)).hexdigest()

def production_state(root):
    """Fingerprint the exact tracked production state, excluding shared test output."""
    records = git(root, "ls-tree", "-r", "-z", "HEAD", "data/cache", "data/output",
                  "data/steam-price-watch", "data/xbox-price-watch").split(b"\0")
    return hashlib.sha256(b"\0".join(records)).hexdigest()

def order(meta):
    """Workflow run numbers are monotonic within the unified build workflow."""
    return int(meta["workflow_run_number"]), int(meta["workflow_run_attempt"])

def latest_scheduled_slot(now):
    """Return the most recent Monday or Thursday at 21:00 Paris time."""
    local = now.astimezone(ZoneInfo("Europe/Paris"))
    for offset in range(8):
        day = local - timedelta(days=offset)
        slot = day.replace(hour=21, minute=0, second=0, microsecond=0)
        if slot.weekday() in (0, 3) and slot <= local:
            return slot.astimezone(timezone.utc)
    raise AssertionError("Expected a scheduled slot within the previous week")

def refresh_outstanding(summary, now):
    if not summary or summary.get("status") != "complete" or not summary.get("completed_at"):
        return True
    completed = datetime.fromisoformat(summary["completed_at"])
    if completed.tzinfo is None:
        raise ValueError("Price refresh timestamp must include a timezone")
    return completed < latest_scheduled_slot(now)

def prepare():
    mode = os.environ["BUILD_MODE"]
    production = os.environ["BUILD_PRODUCTION"] == "true"
    pr = int(os.environ["BUILD_PR"])
    # The source checkout may contain stale tracked data; use only the independent snapshot.
    for name in ("input", "cache", "output", "output-test", "steam-price-watch", "xbox-price-watch"):
        path = ROOT / name
        if path.is_symlink():
            raise ValueError(f"Unsafe workspace: {path}")
        if path.exists():
            shutil.rmtree(path)
    source = SNAPSHOT / "data"
    raw = source / RAW_PATH
    if (source / XBOX_PRICE).is_file():
        xbox_price_check(source / XBOX_PRICE)
        copy(source / XBOX_PRICE, ROOT / XBOX_PRICE)
    if (source / RECOVERY).is_file():
        copy(source / RECOVERY, ROOT / RECOVERY)
    if production:
        previous_manifest = source / "output/run-provenance.json"
        if previous_manifest.is_file():
            previous_meta = read_json(previous_manifest)
            if "workflow_run_number" in previous_meta and order(previous_meta) > (int(os.environ["GITHUB_RUN_NUMBER"]), int(os.environ["GITHUB_RUN_ATTEMPT"])):
                raise ValueError("A newer production run already persisted outputs")
        summary_path = source / "steam-price-watch/summary.json"
        summary = read_json(summary_path) if summary_path.is_file() else None
        if mode != "refresh_prices" and refresh_outstanding(summary, datetime.now(timezone.utc)):
            print("::warning::Scheduled price refresh remains outstanding; dispatch refresh_prices. Ordinary builds do not discharge it.")
    if mode != "html_only":
        if not raw.is_file():
            raise ValueError("Upload the fixed-name raw CSV to main before building")
        data = raw.read_bytes()
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), delimiter=";", strict=True)
        if reader.fieldnames not in (HEADERS, HEADERS + ['launch_platforms']):
            raise ValueError("Unexpected raw catalogue headers")
        rows = list(reader)
        if not rows or any(None in row or None in row.values() or not row["id"] or not row["title"] for row in rows):
            raise ValueError("Empty or malformed catalogue")
        copy(raw, ROOT / RAW_PATH)
    else:
        rows = []
    # Restore cache independently from successful output snapshots; failures never promote outputs.
    restored = False
    restored_meta = None
    fallback_reason = None
    if pr:
        try:
            with tempfile.TemporaryDirectory() as area:
                artifact = Path(area)
                restored_meta = restore_artifact(f"pr-state-{pr}", artifact)
                cache_copy(artifact / "cache", ROOT / "cache")
                if (artifact / PRICE).exists():
                    price_check(artifact / PRICE)
                    copy(artifact / PRICE, ROOT / PRICE)
                if (artifact / XBOX_PRICE).exists():
                    if digest(artifact / XBOX_PRICE) != restored_meta.get("xbox_price_state_sha256"):
                        raise ValueError("PR Xbox price state fingerprint mismatch")
                    xbox_price_check(artifact / XBOX_PRICE)
                    copy(artifact / XBOX_PRICE, ROOT / XBOX_PRICE)
                restore_xbox_metadata(artifact / XBOX_METADATA, ROOT / XBOX_METADATA,
                                      expected=restored_meta.get("xbox_metadata_sha256"), check_provenance=True)
                if (artifact / RECOVERY).exists():
                    if digest(artifact / RECOVERY) != restored_meta.get("steam_recovery_sha256"):
                        raise ValueError("PR Steam recovery state fingerprint mismatch")
                    copy(artifact / RECOVERY, ROOT / RECOVERY)
                restored = True
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            fallback_reason = type(exc).__name__
            print(f"PR cache restoration failed ({fallback_reason}); reinitializing from main")
            shutil.rmtree(ROOT / "cache", ignore_errors=True)
            shutil.rmtree(ROOT / "steam-price-watch", ignore_errors=True)
    if not restored:
        if mode != "html_only":
            cache_copy(source / "cache", ROOT / "cache")
        if (source / PRICE).exists():
            price_check(source / PRICE)
            copy(source / PRICE, ROOT / PRICE)
    elif mode == "html_only":
        # A previous HTML-only result does not mutate the PR cache.
        pass
    if not (ROOT / XBOX_METADATA).exists():
        restore_xbox_metadata(source / XBOX_METADATA, ROOT / XBOX_METADATA)
    previous = None
    if pr:
        try:
            with tempfile.TemporaryDirectory() as area:
                artifact = Path(area)
                previous = restore_artifact(f"pr-output-{pr}", artifact)
                for name in PAIR:
                    if digest(artifact / name) != previous["files"][name]:
                        raise ValueError("Previous curated CSV fingerprint mismatch")
                if mode == "html_only" and previous.get("steam_price_state_sha256") != digest(ROOT / PRICE):
                    raise ValueError("PR price state changed since the previous successful output")
                if mode == "html_only" and previous.get("xbox_price_state_sha256") != digest(ROOT / XBOX_PRICE):
                    raise ValueError("PR Xbox price state changed since the previous successful output")
                if mode == "html_only":
                    checksum = validated_xbox_metadata_digest(ROOT / XBOX_METADATA)
                    if checksum is not None and previous.get("xbox_metadata_sha256") != checksum:
                        print("::warning::Ignoring an Xbox metadata cache that does not match the pinned PR output.")
                        (ROOT / XBOX_METADATA).unlink()
                if mode == "html_only" and previous.get("steam_recovery_sha256") != digest(ROOT / RECOVERY):
                    raise ValueError("PR Steam recovery state changed since the previous successful output")
                for name in PAIR:
                    copy(artifact / name, ROOT / "output" / name)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            previous = None
            if mode == "html_only":
                raise ValueError("HTML-only requires this PR's own compatible curated outputs") from exc
    if not previous:
        for name in PAIR:
            if (source / "output" / name).exists():
                copy(source / "output" / name, ROOT / "output" / name)
            elif mode == "html_only":
                raise ValueError("HTML-only requires existing curated CSVs")
    cache_info = {
        "origin": "PR artifact" if restored else "Not required" if mode == "html_only" else "Main snapshot",
        "fallback": fallback_reason,
        "previous_run": restored_meta.get("workflow_run_id") if restored else None,
        "curated_baseline": "PR artifact" if previous else "Main snapshot",
        "appdetails_entries": sum(p.is_file() for p in (ROOT / "cache/steam-appdetails/raw").glob("[0-9]*.json")),
        "tag_entries": sum(p.is_file() for p in (ROOT / "cache/steam-tags").glob("[0-9]*.json")),
    }
    if os.environ.get("RUNNER_TEMP"):
        report_dir = Path(os.environ["RUNNER_TEMP"])
        # Preserve the exact curated baseline used by this build for reporting.
        for name in PAIR:
            if (ROOT / "output" / name).is_file():
                copy(ROOT / "output" / name, report_dir / "catalogue-before" / name)
        previous_meta = previous or {}
        if not previous_meta and (source / "output/run-provenance.json").is_file():
            try:
                previous_meta = read_json(source / "output/run-provenance.json")
            except (OSError, ValueError):
                previous_meta = {}  # Optional historical reporting metadata.
        cache_info["curated_baseline_run"] = previous_meta.get("workflow_run_id")
        cache_info["curated_baseline_source"] = previous_meta.get("pipeline_commit")
        cache_info["baseline_recorded"] = True
        if production:
            cache_info["previous_output_hashes"] = {name: digest(source / "output" / name) for name in OUTPUTS[:-1]}
            cache_info["production_price_summary"] = {key: (summary or {}).get(key) for key in ("status", "completed_at")}
        json_write(report_dir / "catalogue-cache-metrics.json", cache_info)
    baseline = {name: digest(ROOT / "output" / name) for name in PAIR}
    manifest = {
        "mode": mode, "pr": pr, "production": production,
        "pipeline_commit": git(".", "rev-parse", "HEAD").decode().strip(),
        "data_commit": git(SNAPSHOT, "rev-parse", "HEAD").decode().strip(),
        "workflow_run_id": os.environ["GITHUB_RUN_ID"],
        "workflow_run_number": int(os.environ["GITHUB_RUN_NUMBER"]),
        "workflow_run_attempt": int(os.environ["GITHUB_RUN_ATTEMPT"]),
        "trigger_event": os.environ["GITHUB_EVENT_NAME"],
        "trigger_ref": os.environ["GITHUB_REF"], "trigger_sha": os.environ["GITHUB_SHA"],
        "input_filename": str(RAW_PATH), "input_sha256": digest(raw),
        "rows": len(rows), "unique_ids": len({row["id"] for row in rows}),
        "source_fingerprint": source_fingerprint(".", html_only=mode == "html_only"),
        "production_state": production_state(SNAPSHOT),
        "baseline_csv": baseline, "baseline_price": digest(ROOT / PRICE),
        "baseline_xbox_price": digest(ROOT / XBOX_PRICE),
        "baseline_xbox_metadata": validated_xbox_metadata_digest(ROOT / XBOX_METADATA),
        "built_at": datetime.now(timezone.utc).isoformat(),
    }
    if production and manifest["source_fingerprint"] != source_fingerprint(SNAPSHOT, html_only=mode == "html_only"):
        raise ValueError("Production source advanced before build; run current main")
    json_write(ROOT / "output/run-provenance.json", manifest)

def finish():
    root = ROOT / "output"
    meta = read_json(root / "run-provenance.json")
    meta["files"] = {name: digest(root / name) for name in OUTPUTS[:-1]}
    if not all(meta["files"].values()):
        raise ValueError("Incomplete output set")
    meta["html_sha256"] = meta["files"]["boosteroid-catalogue.html"]
    meta["steam_price_state_sha256"] = digest(ROOT / PRICE)
    meta["xbox_price_state_sha256"] = digest(ROOT / XBOX_PRICE)
    meta["xbox_metadata_sha256"] = validated_xbox_metadata_digest(ROOT / XBOX_METADATA)
    meta["steam_recovery_sha256"] = digest(ROOT / RECOVERY)
    meta["steam_prices_refreshed"] = meta["mode"] == "refresh_prices"
    if meta["steam_prices_refreshed"]:
        summary = read_json(ROOT / "steam-price-watch/summary.json")
        if summary["status"] != "complete":
            raise ValueError("Price refresh did not complete")
        summary["completed_at"] = datetime.now(timezone.utc).isoformat()
        json_write(ROOT / "steam-price-watch/summary.json", summary)
    json_write(root / "run-provenance.json", meta)

def pack_cache():
    """Only allowlisted validated cache data, never diagnostics or authentication."""
    if os.environ["BUILD_MODE"] == "html_only":
        return
    target = Path("pr-state")
    cache_copy(ROOT / "cache", target / "cache")
    if (ROOT / PRICE).exists():
        price_check(ROOT / PRICE)
        copy(ROOT / PRICE, target / PRICE)
    if (ROOT / XBOX_PRICE).exists():
        xbox_price_check(ROOT / XBOX_PRICE)
        copy(ROOT / XBOX_PRICE, target / XBOX_PRICE)
    meta = read_json(ROOT / "output/run-provenance.json")
    state_meta = {k: meta[k] for k in
                  ("pr", "pipeline_commit", "workflow_run_id", "workflow_run_number", "workflow_run_attempt")}
    if (ROOT / RECOVERY).exists():
        copy(ROOT / RECOVERY, target / RECOVERY)
        state_meta["steam_recovery_sha256"] = digest(ROOT / RECOVERY)
    if (ROOT / XBOX_PRICE).exists():
        state_meta["xbox_price_state_sha256"] = digest(ROOT / XBOX_PRICE)
    if checksum := validated_xbox_metadata_digest(ROOT / XBOX_METADATA):
        copy(ROOT / XBOX_METADATA, target / XBOX_METADATA)
        state_meta["xbox_metadata_sha256"] = checksum
    json_write(target / "state-provenance.json", state_meta)

def verify_staged_bytes(root, expected):
    """Fail before committing if Git filters alter validated artifact bytes."""
    for relative, expected_hash in expected.items():
        actual = hashlib.sha256(git(root, "show", ":" + relative)).hexdigest()
        if actual != expected_hash:
            raise ValueError(f"Staged file differs from validated bytes: {relative} "
                             f"(expected {expected_hash}, got {actual})")


def commit_main(root, allowed, message):
    """Commit only explicit paths; never force-push or overwrite a raced update."""
    staged = git(root, "diff", "--cached", "--name-only", "-z").split(b"\0")
    if any(os.fsdecode(p) not in allowed for p in staged if p):
        raise ValueError("Unexpected staged path")
    if not any(staged):
        return
    git(root, "-c", "user.name=github-actions[bot]", "-c",
        "user.email=41898282+github-actions[bot]@users.noreply.github.com", "commit", "-m", message)
    subprocess.run(["git", "-C", str(root), "push", "origin", "HEAD:refs/heads/main"], check=True)

def persist():
    """Production-only transaction. Failed persistence prevents public publication."""
    if os.environ["BUILD_PRODUCTION"] != "true" or os.environ["GITHUB_REF"] != "refs/heads/main":
        raise ValueError("Production persistence is restricted to main")
    meta = read_json(ROOT / "output/run-provenance.json")
    partial = len(sys.argv) > 2 and sys.argv[2] == "partial"
    if partial and meta["mode"] == "html_only":
        return
    git(SNAPSHOT, "fetch", "--no-tags", "origin", "main")
    git(SNAPSHOT, "reset", "--hard", "FETCH_HEAD")
    if (production_state(SNAPSHOT) != meta["production_state"] or
            source_fingerprint(SNAPSHOT, html_only=meta["mode"] == "html_only") != meta["source_fingerprint"]):
        raise ValueError("Production state or source advanced; retry against current main")
    allowed = set()
    destination = SNAPSHOT / "data"
    if meta["mode"] != "html_only":
        selected = set(entries(ROOT / "cache"))
        existing = set(entries(destination / "cache"))
        for rel in selected:
            copy(ROOT / "cache" / rel, destination / "cache" / rel)
        if not partial:
            for rel in existing - selected:
                (destination / "cache" / rel).unlink()
        allowed.update(str(Path("data/cache") / rel) for rel in selected | existing)
    if not partial:
        if meta["mode"] != "html_only" and meta.get("xbox_metadata_sha256"):
            if validated_xbox_metadata_digest(ROOT / XBOX_METADATA) != meta["xbox_metadata_sha256"]:
                raise ValueError("Production Xbox metadata cache changed after rendering")
            copy(ROOT / XBOX_METADATA, destination / XBOX_METADATA)
            allowed.add(str(Path("data") / XBOX_METADATA))
        if (ROOT / RECOVERY).exists():
            if digest(ROOT / RECOVERY) != meta["steam_recovery_sha256"]:
                raise ValueError("Steam recovery fingerprint mismatch")
            copy(ROOT / RECOVERY, destination / RECOVERY)
            allowed.add(str(Path("data") / RECOVERY))
        for name in OUTPUTS:
            if name != "run-provenance.json" and digest(ROOT / "output" / name) != meta["files"][name]:
                raise ValueError("Output fingerprint mismatch")
            copy(ROOT / "output" / name, destination / "output" / name)
            allowed.add("data/output/" + name)
        if meta["mode"] == "refresh_prices" and (ROOT / XBOX_PRICE).is_file():
            xbox_price_check(ROOT / XBOX_PRICE)
            if digest(ROOT / XBOX_PRICE) != meta.get("xbox_price_state_sha256"):
                raise ValueError("Xbox price state fingerprint mismatch")
            copy(ROOT / XBOX_PRICE, destination / XBOX_PRICE)
            allowed.add(str(Path("data") / XBOX_PRICE))
        if meta["mode"] == "refresh_prices":
            price_check(ROOT / PRICE)
            for name in ("state.json", "changes.csv", "summary.json"):
                rel = Path("steam-price-watch") / name
                copy(ROOT / rel, destination / rel)
                allowed.add(str(Path("data") / rel))
    for offset in range(0, len(allowed), 200):
        git(SNAPSHOT, "add", "-A", "-f", "--", *sorted(allowed)[offset:offset+200])
    # Verify index bytes, not just the pre-staging working tree. Git text
    # normalization or a future clean filter must never change published bytes.
    if not partial:
        expected = {"data/output/" + name: digest(ROOT / "output" / name)
                    for name in OUTPUTS}
        if meta["mode"] != "html_only" and meta.get("xbox_metadata_sha256"):
            expected[str(Path("data") / XBOX_METADATA)] = meta["xbox_metadata_sha256"]
        if (ROOT / RECOVERY).exists():
            expected[str(Path("data") / RECOVERY)] = meta["steam_recovery_sha256"]
        if meta["mode"] == "refresh_prices" and (ROOT / XBOX_PRICE).is_file():
            expected[str(Path("data") / XBOX_PRICE)] = meta["xbox_price_state_sha256"]
        if meta["mode"] == "refresh_prices":
            expected.update({"data/steam-price-watch/" + name: digest(ROOT / "steam-price-watch" / name)
                             for name in ("state.json", "changes.csv", "summary.json")})
        verify_staged_bytes(SNAPSHOT, expected)
    commit_main(SNAPSHOT, allowed, f"Persist catalogue run {os.environ['GITHUB_RUN_ID']}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
            print("commit=" + git(SNAPSHOT, "rev-parse", "HEAD").decode().strip(), file=stream)

if __name__ == "__main__":
    commands = {"prepare": prepare, "finish": finish, "pack-cache": pack_cache, "persist": persist}
    commands[sys.argv[1]]()
