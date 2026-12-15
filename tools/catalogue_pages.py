"""Verify a production catalogue artifact before Pages credentials are used."""

import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlencode
from urllib.request import Request, urlopen


WORKFLOWS = {
    "main": ("Enrich Boosteroid catalogue", ".github/workflows/enrich-catalogue.yml"),
    "catalogue-data": ("Enrich catalogue-data uploads", ".github/workflows/enrich-catalogue-upload.yml"),
}
PRICE_WORKFLOW = ("Refresh Steam prices", ".github/workflows/refresh-steam-prices.yml")
PRICE_STATE = "data/steam-price-watch/state.json"
SHA = re.compile(r"[0-9a-f]{40}")
SNAPSHOT = re.compile(r"data/boosteroid-catalogue-(\d{4}-\d{2}-\d{2})\.csv")


def git(*args):
    return subprocess.check_output(["git", "-C", "pipeline", *args])


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def sha(value):
    require(isinstance(value, str) and SHA.fullmatch(value), "Invalid commit in run provenance.")
    return value


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fetch(ref):
    git("fetch", "--no-tags", "--depth=1", "origin", ref)
    return git("rev-parse", "FETCH_HEAD").decode().strip()


def snapshots(ref, priority):
    for entry in git("ls-tree", "-z", ref, "data/").split(b"\0"):
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        name = name.decode()
        match = SNAPSHOT.fullmatch(name)
        if not match or not meta.startswith(b"100644 blob "):
            continue
        try:
            date = dt.date.fromisoformat(match[1])
        except ValueError:
            continue
        yield date, priority, name


def blob(ref, name):
    spec = f"{ref}:{name}"
    if subprocess.run(["git", "-C", "pipeline", "cat-file", "-e", spec], capture_output=True).returncode:
        return None
    return git("show", spec)


def result(status, reason=None):
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        print(f"decision={status}", file=output)
        if reason:
            print(f"reason={reason}", file=output)


def newer_success(run):
    # Compare creation time, not completion time, so reruns cannot roll back a
    # newer production build even when that build found no HTML changes.
    repository = os.environ["GITHUB_REPOSITORY"]
    key = lambda item: (item["created_at"], item["id"])
    routes = [(branch, "push", path) for branch, (_, path) in WORKFLOWS.items()]
    routes.append(("main", "workflow_dispatch", PRICE_WORKFLOW[1]))
    for branch, event, path in routes:
        query = urlencode({"branch": branch, "event": event, "status": "success", "per_page": 1})
        url = f"https://api.github.com/repos/{repository}/actions/workflows/{Path(path).name}/runs?{query}"
        request = Request(url, headers={
            "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        })
        with urlopen(request, timeout=20) as response:
            latest = json.load(response)["workflow_runs"]
        if latest and key(latest[0]) > key(run):
            return True
    return False


def main():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    run = event["workflow_run"]
    branch = run["head_branch"]
    trigger = run["event"]
    manual_refresh = branch == "main" and trigger == "workflow_dispatch"
    name, path = PRICE_WORKFLOW if manual_refresh else WORKFLOWS.get(branch, ("", ""))
    head = sha(run["head_sha"])
    require(
        run["name"] == name and run["path"] == path and (trigger == "push" or manual_refresh)
        and run["conclusion"] == "success"
        and run["head_repository"]["full_name"] == os.environ["GITHUB_REPOSITORY"] == "djebaz/list-boosteroid",
        "Trigger is not an eligible production enrichment or price refresh.",
    )
    root = Path("snapshot")
    manifest_path = root / "run-provenance.json"
    html = root / "boosteroid-catalogue.html"
    require(all(p.is_file() and not p.is_symlink() for p in (manifest_path, html)), "Missing or unsafe catalogue artifact.")
    meta = json.loads(manifest_path.read_text(encoding="utf-8"))
    require(
        meta["workflow_run_id"] == str(run["id"]) and meta["workflow_run_attempt"] == run["run_attempt"]
        and meta["trigger_sha"] == head and meta["trigger_ref"] == f"refs/heads/{branch}"
        and meta["trigger_event"] == trigger and digest(html.read_bytes()) == meta["html_sha256"],
        "Artifact does not match the triggering build or HTML fingerprint.",
    )
    pipeline = sha(meta["pipeline_commit"])
    trusted_main = git("rev-parse", "HEAD").decode().strip()
    if branch == "main":
        require(pipeline == head, "Main build did not use its triggering commit.")
    if pipeline != trusted_main:
        result("skip", "The trusted main pipeline has advanced or the build did not use it.")
        return

    input_path = f"data/{meta['input_filename']}"
    require(SNAPSHOT.fullmatch(input_path), "Unexpected catalogue input path.")
    current_data = fetch("refs/heads/catalogue-data")
    price_hash = meta.get("steam_price_state_sha256")
    if manual_refresh:
        require(meta.get("steam_prices_refreshed") is True
                and isinstance(price_hash, str) and re.fullmatch(r"[a-f0-9]{64}", price_hash),
                "Manual publishing requires a verified Steam price refresh.")
    if "steam_price_state_sha256" in meta:
        saved = blob(current_data, PRICE_STATE)
        if price_hash != (digest(saved) if saved is not None else None):
            result("skip", "The private Steam price state has advanced; this build will not replace it.")
            return
    selected = max([*snapshots(current_data, 0), *snapshots(pipeline, 1)], default=None)
    require(selected is not None, "No current production catalogue snapshot.")
    _, priority, current_path = selected
    source_ref = pipeline if priority else current_data
    current_bytes = git("show", f"{source_ref}:{current_path}")
    if input_path != current_path or digest(current_bytes) != meta["input_sha256"]:
        result("skip", "A different source snapshot is now selected; this run will not replace it.")
        return
    require(meta["input_source"] == ("pipeline" if priority else "catalogue-data"), "Input source does not match production selection.")
    input_commit = sha(meta["input_commit"])
    if priority:
        require(input_commit == pipeline, "Pipeline input commit does not match the trusted pipeline.")
    else:
        require(input_commit == sha(meta["data_commit"]), "Input commit does not match the recorded data checkout.")
        if input_commit != current_data:
            fetch(input_commit)
        require(blob(input_commit, input_path) == current_bytes, "The recorded source commit does not contain the input bytes.")

    if branch == "catalogue-data":
        fetch(head)
        require(blob(head, path) == git("show", f"{pipeline}:{path}"), "Upload caller does not match the trusted workflow.")
        before = sha(meta["trigger_before"])
        if before == "0" * 40:
            result("skip", "Branch creation is not a dated snapshot update.")
            return
        fetch(before)
        if priority or blob(head, input_path) != current_bytes or blob(before, input_path) == current_bytes:
            result("skip", "The selected snapshot was not added or changed by this upload.")
            return

    if newer_success(run):
        result("skip", "A newer successful production enrichment run supersedes this one.")
        return
    result("publish")


if __name__ == "__main__":
    main()
