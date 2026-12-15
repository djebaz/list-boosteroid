"""Resolve catalogue build events, including manual dispatch on open PRs."""

import json
import os
from pathlib import Path
import subprocess

if __package__:
    from .catalogue_triggers import classify, test_output_only
else:
    from catalogue_triggers import classify, test_output_only


def git(*args):
    return subprocess.check_output(["git", *args])


def api(path):
    return json.loads(subprocess.check_output(["gh", "api", path]))


def pr_for_branch(repository, branch, head):
    from urllib.parse import urlencode
    owner = repository.split("/")[0]
    query = urlencode({"state": "open", "base": "main", "head": f"{owner}:{branch}", "per_page": 100})
    candidates = api(f"repos/{repository}/pulls?{query}")
    if len(candidates) >= 100:
        raise ValueError("Too many PR matches; cannot establish a unique PR identity")
    matches = [
        p for p in candidates
        if p["head"]["repo"]["full_name"] == repository and p["head"]["ref"] == branch
    ]
    if len(matches) > 1:
        raise ValueError("Ambiguous PR branch")
    if matches and matches[0]["head"]["sha"] != head:
        raise ValueError("The PR head advanced; dispatch the current revision")
    return matches[0] if matches else None


def changed(before, after, *, pr=False):
    revision = before + "..." + after if pr else before
    args = ["diff", "--no-renames", "--name-only", "-z", revision]
    if not pr:
        args.append(after)
    return [os.fsdecode(p) for p in git(*args).split(b"\0") if p]


def emit(values):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        for key, value in values.items():
            print(f"{key}={str(value).lower() if isinstance(value, bool) else value}", file=stream)


def main():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    kind = os.environ["GITHUB_EVENT_NAME"]
    repository = os.environ["GITHUB_REPOSITORY"]
    head = os.environ["GITHUB_SHA"]
    branch = os.environ["GITHUB_REF_NAME"]
    mode = os.environ.get("BUILD_MODE") or "incremental"
    pr = event.get("pull_request")
    production = kind in ("push", "schedule", "workflow_dispatch") and os.environ["GITHUB_REF"] == "refs/heads/main"
    if kind == "schedule":
        mode = "refresh_prices"
    if kind == "workflow_dispatch" and not production:
        if os.environ.get("GITHUB_REF_TYPE") != "branch":
            raise ValueError("Dispatch requires a branch")
        pr = pr_for_branch(repository, branch, head)
    if pr:
        head = pr["head"]["sha"]
        branch = pr["head"]["ref"]
        decision = classify(changed(pr["base"]["sha"], head, pr=True),
                            pull_request=True, draft=pr["draft"],
                            same_repository=pr["head"]["repo"]["full_name"] == repository,
                            manual=kind == "workflow_dispatch")
        if decision.rejected:
            raise ValueError(f"Protected paths changed: {decision.rejected!r}")
        enabled = decision.build
        if kind == "pull_request" and event.get("action") == "synchronize" and event.get("before"):
            if test_output_only(changed(event["before"], head)):
                enabled = False
    elif kind == "push":
        enabled = production and classify(changed(event["before"], event["after"])).build
    elif kind in ("schedule", "workflow_dispatch"):
        enabled = True
    else:
        raise ValueError(f"Unsupported event {kind}")
    if mode not in ("incremental", "refresh_prices", "html_only"):
        raise ValueError("Invalid catalogue mode")
    emit({"build": enabled, "production": production, "pr": pr["number"] if pr else 0,
          "head": head, "branch": branch, "mode": mode})


if __name__ == "__main__":
    main()
