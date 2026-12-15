"""Classify catalogue automation changes and enforce protected PR paths."""

from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import PurePosixPath

RAW = ("data/input/boosteroid-catalogue.csv", "data/boosteroid-catalogue-*.csv")
GENERATED = ("data/cache/**", "data/steam-price-watch/**", "data/output/**", "data/output-test/**")
CATALOGUE = RAW + (
    "src-py/**", ".github/workflows/build-catalogue.yml",
    ".github/workflows/build-catalogue-job.yml",
    ".github/workflows/publish-catalogue-pages.yml",
    ".github/workflows/enrich-catalogue*.yml",
    ".github/workflows/refresh-steam-prices.yml",
    ".github/workflows/generate-catalogue-html.yml",
    "tools/actions_summary.py", "tools/catalogue_pages.py",
    "tools/catalogue_triggers.py", "tools/catalogue_ci.py",
)
ORION = ("src-ext/**", ".github/workflows/build-orion-extension.yml")
OFFLINE = CATALOGUE + ORION + (
    "tests/**", "src-js/**", ".github/workflows/check-enrichment-review.yml",
)

def matches(path, patterns):
    """Match repository-relative paths against the shared path inventory."""
    return any(fnmatchcase(path, pattern) for pattern in patterns)

@dataclass(frozen=True)
class Decision:
    """Independent workflow decisions for a complete changed-path set."""
    build: bool
    offline: bool
    orion: bool
    guard: bool
    rejected: tuple[str, ...]

def classify(paths, *, pull_request=False, draft=False, same_repository=True,
             manual=False):
    """Classify both old and new names for renames; callers must supply the complete diff."""
    paths = tuple(paths)
    if any(not p or p.startswith("/") or ".." in PurePosixPath(p).parts
           for p in paths):
        raise ValueError("Invalid repository-relative path")
    rejected = tuple(sorted({p for p in paths if pull_request and
                             matches(p, RAW + GENERATED)}))
    relevant = any(matches(p, CATALOGUE) for p in paths)
    offline = any(matches(p, OFFLINE) for p in paths)
    orion = any(matches(p, ORION) for p in paths)
    return Decision(
        build=not rejected and (not pull_request or same_repository)
              and (manual or relevant),
        offline=offline and (not pull_request or not draft),
        orion=orion and not rejected,
        guard=pull_request,
        rejected=rejected,
    )


def main():
    """Classify a GitHub event using a complete local Git diff."""
    import json
    import os
    import subprocess
    from pathlib import Path

    def git(*args):
        return subprocess.check_output(["git", *args])

    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    kind = os.environ["GITHUB_EVENT_NAME"]
    pr = event.get("pull_request")
    if pr:
        base, head = pr["base"]["sha"], pr["head"]["sha"]
        # Disable rename detection so both sides are always classified.
        changed = git("diff", "--no-renames", "--name-only", "-z", base + "..." + head)
        decision = classify(
            [os.fsdecode(p) for p in changed.split(b"\0") if p],
            pull_request=True, draft=pr["draft"],
            same_repository=pr["head"]["repo"]["full_name"] == os.environ["GITHUB_REPOSITORY"],
        )
    elif kind == "push":
        before, after = event["before"], event["after"]
        changed = git("diff", "--no-renames", "--name-only", "-z", before, after)
        decision = classify([os.fsdecode(p) for p in changed.split(b"\0") if p])
    elif kind == "workflow_dispatch":
        decision = Decision(False, True, False, False, ())
    else:
        raise ValueError(f"Unsupported event: {kind}")
    print(decision)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        for name in ("build", "offline", "orion", "guard"):
            print(f"{name}={str(getattr(decision, name)).lower()}", file=output)
    if decision.rejected:
        raise SystemExit("Protected paths changed: " + repr(decision.rejected))


if __name__ == "__main__":
    main()
