"""Write the private HTML artifact link from the existing preview job."""

import json
import os
import re
import subprocess

if __package__:
    from .catalogue_ci import api, emit
else:
    from catalogue_ci import api, emit

REPOSITORY = "djebaz/list-boosteroid"
MARKER = "<!-- catalogue-preview-status -->"
PREVIEW_BLOCK = r"<!-- latest-preview -->\n(.*?)\n<!-- /latest-preview -->"


def update_status(pr, run, message, *, latest=None):
    """Maintain one bot-owned status comment without rewriting user-authored PR text."""
    p = api(f"repos/{REPOSITORY}/pulls/{pr['number']}")
    if (p["state"] != "open" or p["base"]["ref"] != "main" or
            p["head"]["repo"]["full_name"] != REPOSITORY or
            p["head"]["ref"] != run["head_branch"] or p["head"]["sha"] != run["head_sha"]):
        return False
    endpoint = f"repos/{REPOSITORY}/issues/{pr['number']}/comments"
    pages = json.loads(subprocess.check_output(["gh", "api", "--paginate", "--slurp", endpoint + "?per_page=100"]))
    comments = [c for page in pages for c in page
                if c["user"]["login"] == "github-actions[bot]" and c["body"].startswith(MARKER)]
    key = (run["run_number"], run["run_attempt"])
    for c in comments:
        match = re.search(r"<!-- run:(\d+):(\d+) -->", c["body"])
        if match and tuple(map(int, match.groups())) > key:
            return False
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
    return True


def preview_comment(run, pr, artifact_id):
    if artifact_id:
        if not re.fullmatch(r"[1-9][0-9]*", artifact_id):
            raise ValueError("Invalid preview artifact ID")
        url = f"https://github.com/{REPOSITORY}/actions/runs/{run['id']}/artifacts/{artifact_id}"
        latest = (f"**Last successful preview** · `{run['head_sha']}`\n\n"
                  f"[Download HTML artifact]({url}) (expires after 7 days)")
        return update_status(pr, run, "Validated private preview. The PR branch was not changed.", latest=latest)
    return update_status(pr, run, "Build failed. Any previous preview below is from an earlier run.")


def main():
    if os.environ["GITHUB_REPOSITORY"] != REPOSITORY or os.environ["GITHUB_EVENT_NAME"] not in (
            "pull_request", "workflow_dispatch"):
        raise ValueError("Invalid private preview context")
    branch, head = os.environ["PREVIEW_BRANCH"], os.environ["PREVIEW_HEAD"]
    number = int(os.environ["BUILD_PR"])
    if number <= 0 or branch == "main" or not re.fullmatch(r"[a-f0-9]{40}", head):
        raise ValueError("Invalid private preview identity")
    run = {"id": int(os.environ["GITHUB_RUN_ID"]), "run_number": int(os.environ["GITHUB_RUN_NUMBER"]),
           "run_attempt": int(os.environ["GITHUB_RUN_ATTEMPT"]), "head_sha": head, "head_branch": branch}
    artifact_id = os.environ.get("PREVIEW_HTML_ARTIFACT", "") if os.environ["PREVIEW_RESULT"] == "success" else ""
    if os.environ["PREVIEW_RESULT"] == "success" and not artifact_id:
        raise ValueError("Validated preview is missing its HTML artifact")
    updated = preview_comment(run, {"number": number}, artifact_id)
    emit({"decision": "updated" if updated else "stale"})


if __name__ == "__main__":
    main()
