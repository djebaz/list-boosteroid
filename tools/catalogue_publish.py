"""Route validated catalogue artifacts from trusted default-branch automation."""

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

if __package__:
    from .catalogue_ci import api, emit, pr_for_branch
    from .catalogue_state import OUTPUTS, RAW_PATH, PRICE, PAIR, copy, digest, read_json, source_fingerprint, commit_main, git, order
    from .catalogue_triggers import classify
else:
    from catalogue_ci import api, emit, pr_for_branch
    from catalogue_state import OUTPUTS, RAW_PATH, PRICE, PAIR, copy, digest, read_json, source_fingerprint, commit_main, git, order
    from catalogue_triggers import classify

REPOSITORY = "djebaz/list-boosteroid"
WORKFLOW = ".github/workflows/build-catalogue.yml"
MARKER = "<!-- catalogue-preview-status -->"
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
        subprocess.run(["gh", "run", "download", str(run["id"]), "--name", name,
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
        emit({"decision": "skip"})
        print("Production persistence is absent or a newer build supersedes this artifact")
        return
    for name in OUTPUTS[:-1]:
        require(digest(saved / name) == meta["files"][name], "Persisted output differs from validated artifact")
    html_only = meta["mode"] == "html_only"
    if source_fingerprint(ROOT, html_only=html_only) != meta["source_fingerprint"]:
        emit({"decision": "skip"})
        print("Relevant production source advanced")
        return
    if not html_only and digest(ROOT / "data" / RAW_PATH) != meta["input_sha256"]:
        emit({"decision": "skip"})
        print("Raw production input advanced")
        return
    require(digest(ROOT / "data" / PRICE) == meta["steam_price_state_sha256"], "Production price state advanced")
    if html_only:
        for name in PAIR:
            require(digest(saved / name) == meta["baseline_csv"][name], "Pinned curated inputs changed")
        require(meta["baseline_price"] == meta["steam_price_state_sha256"], "HTML-only changed price state")
    emit({"decision": "publish"})


def preview_pr(run):
    """Resolve the current PR from trusted API data, not from artifact-supplied identity."""
    try:
        return pr_for_branch(REPOSITORY, run["head_branch"], run["head_sha"])
    except ValueError:
        print("PR advanced or is ambiguous; ignoring outdated run")
        return None


def current_pr(pr, run):
    p = api(f"repos/{REPOSITORY}/pulls/{pr['number']}")
    require(p["state"] == "open" and p["base"]["ref"] == "main" and
            p["head"]["repo"]["full_name"] == REPOSITORY and
            p["head"]["sha"] == run["head_sha"], "PR is no longer current")
    git(ROOT, "fetch", "--no-tags", "origin", f"refs/pull/{p['number']}/head")
    fetched = git(ROOT, "rev-parse", "FETCH_HEAD").decode().strip()
    require(fetched == run["head_sha"], "PR advanced during validation")
    paths = git(ROOT, "diff", "--no-renames", "--name-only", "-z", "HEAD..." + fetched)
    decision = classify([os.fsdecode(x) for x in paths.split(b"\0") if x], pull_request=True, draft=p["draft"])
    require(not decision.rejected, "PR changes protected paths")
    return p


def update_status(pr, run, message):
    """Maintain one bot-owned status comment without rewriting user-authored PR text."""
    p = api(f"repos/{REPOSITORY}/pulls/{pr['number']}")
    if p["state"] != "open" or p["head"]["sha"] != run["head_sha"]:
        return
    endpoint = f"repos/{REPOSITORY}/issues/{pr['number']}/comments"
    pages = json.loads(subprocess.check_output(["gh", "api", "--paginate", "--slurp", endpoint + "?per_page=100"]))
    comments = [c for page in pages for c in page
                if c["user"]["login"] == "github-actions[bot]" and c["body"].startswith(MARKER)]
    key = (run["run_number"], run["run_attempt"])
    for c in comments:
        match = re.search(r"<!-- run:(\d+):(\d+) -->", c["body"])
        if match and tuple(map(int, match.groups())) > key:
            return
    body = (f"{MARKER}\n<!-- run:{key[0]}:{key[1]} -->\n"
            f"### Catalogue preview\n\n{message}\n\n"
            f"Source: `{run['head_sha']}` · [Actions run](https://github.com/{REPOSITORY}/actions/runs/{run['id']})")
    if comments:
        subprocess.run(["gh", "api", "--method", "PATCH",
                        f"repos/{REPOSITORY}/issues/comments/{comments[0]['id']}", "-f", f"body={body}"], check=True)
    else:
        subprocess.run(["gh", "api", "--method", "POST", endpoint, "-f", f"body={body}"], check=True)


def mirror(run):
    pr = preview_pr(run)
    if not pr:
        return
    if run["conclusion"] != "success":
        update_status(pr, run, f"Build {run['conclusion']}. The last successful shared test snapshot is unchanged.")
        return
    name = f"pr-output-{pr['number']}"
    if not any(a["name"] == name for a in artifacts(run["id"])):
        return  # No eligible preview (irrelevant paths or a skipped job).
    meta = load_bundle(run, name)
    require(meta["pr"] == pr["number"] and meta["production"] is False, "Wrong PR output identity")
    current_main()
    current_pr(pr, run)
    target = ROOT / "data/output-test"
    prior = target / "run-provenance.json"
    commit = None
    if not prior.exists() or order(read_json(prior)) <= order(meta):
        allowed = {"data/output-test/" + filename for filename in OUTPUTS}
        for filename in OUTPUTS:
            copy(Path("snapshot") / filename, target / filename)
        git(ROOT, "add", "-f", "--", *sorted(allowed))
        current_pr(pr, run)
        commit_main(ROOT, allowed, f"Mirror private catalogue PR #{pr['number']} run {run['id']}")
        commit = git(ROOT, "rev-parse", "HEAD").decode().strip()
    raw = {a["name"]: a for a in artifacts(run["id"])}
    links = []
    for filename in OUTPUTS[:-1]:
        a = raw.get(filename)
        if a:
            links.append(f"- [{filename}](https://github.com/{REPOSITORY}/actions/runs/{run['id']}/artifacts/{a['id']})")
    shared = (f"[Shared test output snapshot](https://github.com/{REPOSITORY}/tree/{commit}/data/output-test)"
              if commit else "Shared test output is already newer.")
    update_status(pr, run, "Validated private preview (raw artifacts retained for one day).\n\n" +
                  shared + "\n\n" + "\n".join(links))


def main():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    run = event.get("workflow_run")
    require(run is not None, "A verified build event is required")
    require(os.environ["GITHUB_REPOSITORY"] == REPOSITORY and
            run["head_repository"]["full_name"] == REPOSITORY and
            run["path"] == WORKFLOW and run["name"] == "Build Boosteroid catalogue",
            "Untrusted workflow origin")
    route = os.environ["PUBLISH_ROUTE"]
    if route == "production":
        require(run["head_branch"] == "main" and run["event"] in ("push", "schedule", "workflow_dispatch")
                and run["conclusion"] == "success", "Ineligible production run")
        name = f"catalogue-{run['id']}-attempt-{run['run_attempt']}"
        if not any(a["name"] == name for a in artifacts(run["id"])):
            emit({"decision": "skip"})
            return
        verify_production(run)
    elif route == "preview":
        require(run["head_branch"] != "main" and run["event"] in ("pull_request", "workflow_dispatch"),
                "Ineligible preview event")
        mirror(run)
    else:
        raise ValueError("Unknown publication route")


if __name__ == "__main__":
    main()
