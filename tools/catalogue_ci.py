"""Resolve catalogue build events, including manual dispatch on open PRs."""

import json
import os
from pathlib import Path
import subprocess

if __package__:
    from .catalogue_triggers import AUTHORITATIVE_RAW, classify, preview_maintenance_only
else:
    from catalogue_triggers import AUTHORITATIVE_RAW, classify, preview_maintenance_only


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


MODE_LABELS = {
    "incremental": "Update catalogue",
    "refresh_prices": "Update catalogue + prices",
    "html_only": "HTML only",
}


def catalogue_mode(event, *, production, manual_mode="", paths=()):
    if event == "schedule" or (event == "push" and production and AUTHORITATIVE_RAW in paths):
        return "refresh_prices"
    if event != "workflow_dispatch":
        return "incremental"
    aliases = {label: mode for mode, label in MODE_LABELS.items()}
    mode = aliases.get(manual_mode, manual_mode) or "incremental"
    if mode not in MODE_LABELS:
        raise ValueError("Invalid catalogue mode")
    if mode == "refresh_prices" and not production:
        raise ValueError("Steam price refresh is only available on main")
    return mode


XBOX_REFRESH_PATHS = frozenset({
    "src-py/refresh_xbox_prices.py", "src-py/xbox_price_history.py", "src-py/xbox_store.py",
})


def xbox_preview_scan(*, has_pr, enabled, mode, paths):
    """Only previews changing the Xbox source exercise live collection."""
    return has_pr and enabled and mode != "html_only" and bool(XBOX_REFRESH_PATHS.intersection(paths))


def main():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    kind = os.environ["GITHUB_EVENT_NAME"]
    repository = os.environ["GITHUB_REPOSITORY"]
    head = os.environ["GITHUB_SHA"]
    branch = os.environ["GITHUB_REF_NAME"]
    paths = []
    pr = event.get("pull_request")
    production = kind in ("push", "schedule", "workflow_dispatch") and os.environ["GITHUB_REF"] == "refs/heads/main"
    if kind == "workflow_dispatch" and not production:
        if os.environ.get("GITHUB_REF_TYPE") != "branch":
            raise ValueError("Dispatch requires a branch")
        pr = pr_for_branch(repository, branch, head)
    if pr:
        head = pr["head"]["sha"]
        branch = pr["head"]["ref"]
        paths = changed(pr["base"]["sha"], head, pr=True)
        decision = classify(paths,
                            pull_request=True, draft=pr["draft"],
                            same_repository=pr["head"]["repo"]["full_name"] == repository,
                            manual=kind == "workflow_dispatch")
        if decision.rejected:
            raise ValueError(f"Protected paths changed: {decision.rejected!r}")
        enabled = decision.build
        if kind == "pull_request" and event.get("action") == "synchronize" and event.get("before"):
            if preview_maintenance_only(changed(event["before"], head)):
                enabled = False
    elif kind == "push":
        paths = changed(event["before"], event["after"])
        enabled = production and classify(paths).build
    elif kind in ("schedule", "workflow_dispatch"):
        enabled = True
    else:
        raise ValueError(f"Unsupported event {kind}")
    mode = catalogue_mode(kind, production=production, manual_mode=os.environ.get("BUILD_MODE", ""), paths=paths)
    emit({"build": enabled, "production": production, "pr": pr["number"] if pr else 0,
          "head": head, "branch": branch, "mode": mode, "mode_label": MODE_LABELS[mode],
          "xbox_preview": xbox_preview_scan(has_pr=bool(pr), enabled=enabled, mode=mode, paths=paths)})


if __name__ == "__main__":
    main()
