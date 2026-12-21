"""Route validated catalogue artifacts from trusted default-branch automation."""

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

if __package__:
    from .catalogue_ci import api, emit, pr_for_branch
    from .catalogue_state import OUTPUTS, RAW_PATH, PRICE, PAIR, copy, digest, read_json, source_fingerprint, git, order
    from .catalogue_triggers import classify
else:
    from catalogue_ci import api, emit, pr_for_branch
    from catalogue_state import OUTPUTS, RAW_PATH, PRICE, PAIR, copy, digest, read_json, source_fingerprint, git, order
    from catalogue_triggers import classify

REPOSITORY = "djebaz/list-boosteroid"
WORKFLOW = ".github/workflows/build-catalogue.yml"
MARKER = "<!-- catalogue-preview-status -->"
ROOT = Path("pipeline")
PREVIEW_PREFIX = "catalogue-preview/"
PREVIEW_BLOCK = r"<!-- latest-preview -->\n(.*?)\n<!-- /latest-preview -->"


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


def update_status(pr, run, message, *, latest=None):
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
    if latest is None and comments:
        previous = re.search(PREVIEW_BLOCK, comments[0]["body"], re.DOTALL)
        if previous:
            latest = previous.group(1)
    # Only promote our known private HTML download links, including a retained preview.
    html = re.search(
        rf"\]\((https://github\.com/{re.escape(REPOSITORY)}/"
        r"(?:actions/runs/\d+/artifacts/\d+|raw/[0-9a-f]{40}/data/output-test/boosteroid-catalogue\.html))\)",
        latest or "",
    )
    headline = f"## [View HTML catalogue]({html.group(1)})\n\n" if html else ""
    body = (f"{MARKER}\n<!-- run:{key[0]}:{key[1]} -->\n"
            f"### Catalogue preview\n\n{headline}{message}\n\n"
            f"Source: `{run['head_sha']}` · [Actions run](https://github.com/{REPOSITORY}/actions/runs/{run['id']})")
    if latest:
        body += f"\n\n<!-- latest-preview -->\n{latest}\n<!-- /latest-preview -->"
    if comments:
        subprocess.run(["gh", "api", "--method", "PATCH",
                        f"repos/{REPOSITORY}/issues/comments/{comments[0]['id']}", "-f", f"body={body}"], check=True)
    else:
        subprocess.run(["gh", "api", "--method", "POST", endpoint, "-f", f"body={body}"], check=True)


def commit_preview(pr, run, meta):
    """Archive verified outputs on a private output-only ref, never on a PR head."""
    number = pr["number"]
    require(type(number) is int and number > 0, "Invalid preview PR number")
    current_main()
    p = current_pr(pr, run)
    branch = p["head"]["ref"]
    require(branch != "main" and branch == run["head_branch"] and
            not branch.startswith(PREVIEW_PREFIX), "Unsafe preview destination")
    ref = f"refs/heads/{PREVIEW_PREFIX}{number}"
    # A missing ref is expected on the first successful build. Other git errors
    # propagate, and a normal fast-forward push protects concurrent writers.
    prior_head = None
    if git(ROOT, "ls-remote", "--refs", "origin", ref).strip():
        git(ROOT, "fetch", "--no-tags", "origin", ref)
        prior_head = git(ROOT, "rev-parse", "FETCH_HEAD").decode().strip()
        names = git(ROOT, "ls-tree", "-r", "--name-only", "-z", prior_head).split(b"\0")
        require(set(filter(None, names)) == {os.fsencode("data/output-test/" + n) for n in OUTPUTS},
                "Unexpected files on private preview ref")
        prior = json.loads(git(ROOT, "show", prior_head + ":data/output-test/run-provenance.json"))
        require(prior.get("pr") == number and prior.get("production") is False,
                "Unexpected preview ref owner")
        require(order(prior) <= order(meta), "A newer preview already exists on this PR")
        if order(prior) == order(meta):
            require(prior == meta, "Preview run metadata changed")
            return prior_head
    with tempfile.TemporaryDirectory() as area:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(area) / "index"),
                   GIT_AUTHOR_NAME="github-actions[bot]",
                   GIT_AUTHOR_EMAIL="41898282+github-actions[bot]@users.noreply.github.com",
                   GIT_COMMITTER_NAME="github-actions[bot]",
                   GIT_COMMITTER_EMAIL="41898282+github-actions[bot]@users.noreply.github.com")

        def index_git(*args):
            return subprocess.check_output(["git", "-C", str(ROOT), *args], env=env)

        index_git("read-tree", "--empty")
        for filename in OUTPUTS:
            source = Path("snapshot") / filename
            digest(source)  # Reject symlinks and unsafe paths before writing a blob.
            blob = index_git("hash-object", "-w", "--no-filters", "--", str(source.resolve())).decode().strip()
            index_git("update-index", "--add", "--cacheinfo", "100644," + blob + ",data/output-test/" + filename)
        tree = index_git("write-tree").decode().strip()
        parent = ["-p", prior_head] if prior_head else []
        commit = index_git("commit-tree", tree, *parent, "-m",
                           f"Archive catalogue preview (PR #{number}, run {run['id']})").decode().strip()
    current_main()
    current_pr(pr, run)
    subprocess.run(["git", "-C", str(ROOT), "push", "origin", f"{commit}:{ref}"], check=True)
    return commit


def publish_preview_status(run, commit):
    """Report the saved preview on the source commit without claiming Offline passed."""
    run_id = run["id"]
    require(type(run_id) is int and run_id > 0, "Invalid source run ID")
    require(re.fullmatch(r"[a-f0-9]{40}", commit) is not None, "Invalid preview commit")
    subprocess.run(["gh", "api", "--method", "POST", "--silent",
                    f"repos/{REPOSITORY}/statuses/{commit}",
                    "-f", "state=success", "-f", "context=catalogue/preview-saved",
                    "-f", "description=Private preview saved; see the source build",
                    "-f", f"target_url=https://github.com/{REPOSITORY}/actions/runs/{run_id}"],
                   check=True)

def persist_preview(run):
    pr = preview_pr(run)
    if not pr:
        emit({"decision": "skip", "reason": "No current matching open PR"})
        return
    if run["conclusion"] != "success":
        update_status(pr, run, f"Build {run['conclusion']}. Any previous successful preview is retained below; it does not represent this commit.")
        emit({"decision": "unchanged", "pr": pr["number"], "reason": "Source build did not succeed"})
        return
    name = f"pr-output-{pr['number']}"
    if not any(a["name"] == name for a in artifacts(run["id"])):
        emit({"decision": "skip", "pr": pr["number"], "reason": "No eligible preview bundle"})
        return
    meta = load_bundle(run, name)
    require(meta["pr"] == pr["number"] and meta["production"] is False, "Wrong PR output identity")
    commit = commit_preview(pr, run, meta)
    emit({"decision": "committed", "pr": pr["number"], "commit": commit})
    raw = {a["name"]: a for a in artifacts(run["id"])}
    base_url = f"https://github.com/{REPOSITORY}"
    snapshot = f"[Browse private snapshot]({base_url}/tree/{commit}/data/output-test)"
    html = f"[Download archived HTML]({base_url}/raw/{commit}/data/output-test/boosteroid-catalogue.html)"
    download = raw.get("boosteroid-catalogue.html")
    links = [html, snapshot]
    if download:
        links.insert(0, f"[Download HTML artifact]({base_url}/actions/runs/{run['id']}/artifacts/{download['id']}) (expires after 7 days)")
    latest = f"**Last successful preview** · `{run['head_sha']}`\n\n" + " · ".join(links)
    update_status(pr, run, "Validated private preview. The PR branch was not changed.", latest=latest)
    publish_preview_status(run, run["head_sha"])


def main():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    run = event.get("workflow_run")
    require(run is not None, "A verified build event is required")
    require(os.environ["GITHUB_REPOSITORY"] == REPOSITORY and
            run["head_repository"]["full_name"] == REPOSITORY and
            run["path"] == WORKFLOW,
            "Untrusted workflow origin")
    route = os.environ["PUBLISH_ROUTE"]
    if route == "production":
        require(run["head_branch"] == "main" and run["event"] in ("push", "schedule", "workflow_dispatch")
                and run["conclusion"] == "success", "Ineligible production run")
        name = f"catalogue-{run['id']}-attempt-{run['run_attempt']}"
        if not any(a["name"] == name for a in artifacts(run["id"])):
            emit({"decision": "skip", "reason": "No eligible production bundle"})
            return
        verify_production(run)
    elif route == "preview":
        require(run["head_branch"] != "main" and run["event"] in ("pull_request", "workflow_dispatch"),
                "Ineligible preview event")
        persist_preview(run)
    else:
        raise ValueError("Unknown publication route")


if __name__ == "__main__":
    main()
