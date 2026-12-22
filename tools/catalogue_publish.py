"""Route validated catalogue artifacts from trusted default-branch automation."""

import json
import os
from pathlib import Path
import subprocess

if __package__:
    from .catalogue_ci import api, emit
    from .catalogue_state import OUTPUTS, RAW_PATH, PRICE, XBOX_PRICE, XBOX_METADATA, PAIR, copy, digest, read_json, source_fingerprint, git, order, validated_xbox_metadata_digest
else:
    from catalogue_ci import api, emit
    from catalogue_state import OUTPUTS, RAW_PATH, PRICE, XBOX_PRICE, XBOX_METADATA, PAIR, copy, digest, read_json, source_fingerprint, git, order, validated_xbox_metadata_digest

REPOSITORY = "djebaz/list-boosteroid"
WORKFLOW = ".github/workflows/build-catalogue.yml"
ROOT = Path("pipeline")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def artifacts(run_id):
    response = api(f"repos/{REPOSITORY}/actions/runs/{run_id}/artifacts?per_page=100")
    require(response["total_count"] <= 100, "Incomplete artifact inventory")
    return [a for a in response["artifacts"] if not a["expired"]]


def load_bundle(run, name):
    """Treat artifact contents as data, never as code or repository paths."""
    items = [a for a in artifacts(run["id"]) if a["name"] == name]
    require(len(items) == 1, "Expected exactly one validated bundle")
    target = Path("snapshot")
    if not target.exists():
        target.mkdir(exist_ok=False)
        subprocess.run(["gh", "run", "download", str(run["id"]), "--repo", REPOSITORY, "--name", name,
                        "--dir", str(target)], check=True)
    require(set(p.name for p in target.iterdir()) == set(OUTPUTS), "Unexpected output bundle files")
    meta = read_json(target / "run-provenance.json")
    require(order(meta) == (run["run_number"], run["run_attempt"]) and int(meta["workflow_run_id"]) == run["id"], "Wrong run or attempt")
    require(meta["pipeline_commit"] == run["head_sha"], "Wrong source commit")
    require(set(meta["files"]) == set(OUTPUTS[:-1]), "Incomplete output fingerprints")
    for filename in OUTPUTS[:-1]:
        require(digest(target / filename) == meta["files"][filename], "Output hash mismatch")
    return meta


def current_main():
    git(ROOT, "fetch", "--no-tags", "origin", "main")
    git(ROOT, "reset", "--hard", "FETCH_HEAD")


def verify_production(run):
    meta = load_bundle(run, f"catalogue-{run['id']}-attempt-{run['run_attempt']}")
    require(meta["production"] is True and meta["pr"] == 0, "Not a production build")
    require(meta["trigger_ref"] == "refs/heads/main" and meta["trigger_event"] == run["event"],
            "Unexpected production trigger")
    require(meta["mode"] in ("incremental", "refresh_prices", "html_only"), "Unknown build mode")
    require(run["event"] != "schedule" or meta["mode"] == "refresh_prices", "Invalid scheduled mode")
    current_main()
    saved = ROOT / "data/output"
    # The committed state is the publication ledger. It records no-op builds too.
    if not (saved / "run-provenance.json").is_file() or digest(saved / "run-provenance.json") != digest(Path("snapshot/run-provenance.json")):
        emit({"decision": "skip", "reason": "Production persistence is absent or a newer build supersedes this artifact"})
        print("Production persistence is absent or a newer build supersedes this artifact")
        return
    for name in OUTPUTS[:-1]:
        actual = digest(saved / name)
        require(actual == meta["files"][name],
                f"Persisted output differs from validated artifact: {name} "
                f"(expected {meta['files'][name]}, got {actual})")
    html_only = meta["mode"] == "html_only"
    if source_fingerprint(ROOT, html_only=html_only) != meta["source_fingerprint"]:
        emit({"decision": "skip", "reason": "Relevant production source advanced"})
        print("Relevant production source advanced")
        return
    if not html_only and digest(ROOT / "data" / RAW_PATH) != meta["input_sha256"]:
        emit({"decision": "skip", "reason": "Raw production input advanced"})
        print("Raw production input advanced")
        return
    require(digest(ROOT / "data" / PRICE) == meta["steam_price_state_sha256"], "Production price state advanced")
    require(digest(ROOT / "data" / XBOX_PRICE) == meta.get("xbox_price_state_sha256"), "Production Xbox price state advanced")
    require(validated_xbox_metadata_digest(ROOT / "data" / XBOX_METADATA) == meta.get("xbox_metadata_sha256"),
            "Production Xbox metadata cache advanced")
    if html_only:
        require(meta.get("baseline_xbox_metadata") == meta.get("xbox_metadata_sha256"),
                "HTML-only changed Xbox metadata cache")
        require(meta.get("baseline_xbox_price") == meta.get("xbox_price_state_sha256"), "HTML-only changed Xbox price state")
        for name in PAIR:
            require(digest(saved / name) == meta["baseline_csv"][name], "Pinned curated inputs changed")
        require(meta["baseline_price"] == meta["steam_price_state_sha256"], "HTML-only changed price state")
    emit({"decision": "publish"})


def main():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    run = event.get("workflow_run")
    require(run is not None, "A verified build event is required")
    require(os.environ["GITHUB_REPOSITORY"] == REPOSITORY and
            run["head_repository"]["full_name"] == REPOSITORY and
            run["path"] == WORKFLOW,
            "Untrusted workflow origin")
    require(os.environ["PUBLISH_ROUTE"] == "production", "Unknown publication route")
    require(run["head_branch"] == "main" and run["event"] in ("push", "schedule", "workflow_dispatch")
            and run["conclusion"] == "success", "Ineligible production run")
    name = f"catalogue-{run['id']}-attempt-{run['run_attempt']}"
    if not any(a["name"] == name for a in artifacts(run["id"])):
        emit({"decision": "skip", "reason": "No eligible production bundle"})
        return
    verify_production(run)


if __name__ == "__main__":
    main()
