"""Classify catalogue automation changes and enforce protected PR paths."""

from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import PurePosixPath

AUTHORITATIVE_RAW = "data/input/boosteroid-catalogue.csv"
RAW = (AUTHORITATIVE_RAW, "data/boosteroid-catalogue-*.csv")
GENERATED = ("data/cache/**", "data/steam-price-watch/**", "data/xbox-price-watch/**", "data/output/**")
TEST_OUTPUT = ("data/output-test/**",)
CATALOGUE = RAW + (
    "src-py/**", ".github/workflows/build-catalogue.yml",
    ".github/workflows/build-catalogue-job.yml",
    ".github/workflows/publish-catalogue-pages.yml",
    "tools/actions_summary.py", ".gitignore",
    "tools/catalogue_triggers.py", "tools/catalogue_ci.py",
    "tools/catalogue_state.py", "tools/catalogue_publish.py",
    "tools/recover_steam_appids.py", "tools/steam_appid_resolution_poc.py",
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
    offline = any(p != AUTHORITATIVE_RAW and matches(p, OFFLINE) for p in paths)
    orion = any(matches(p, ORION) for p in paths)
    return Decision(
        build=not rejected and (not pull_request or same_repository)
              and (manual or relevant),
        offline=offline and (not pull_request or not draft),
        orion=orion and not rejected,
        guard=pull_request,
        rejected=rejected,
    )


def test_output_only(paths):
    """Recognize generated-only updates without changing full-PR guard semantics."""
    paths = tuple(paths)
    return bool(paths) and all(matches(path, TEST_OUTPUT) for path in paths)


def preview_maintenance_only(paths):
    """Changes that cannot affect a catalogue preview or the offline suite."""
    paths = tuple(paths)
    return bool(paths) and all(
        matches(path, TEST_OUTPUT) or path.startswith("devdocs/") or path.endswith(".md")
        for path in paths
    )


def main():
    """Classify a GitHub event using a complete local Git diff."""
    import json
    import os
    from dataclasses import replace
    import subprocess
    from pathlib import Path

    def git(*args):
        return subprocess.check_output(["git", *args])

    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    kind = os.environ["GITHUB_EVENT_NAME"]
    pr = event.get("pull_request")
    changed_count = None
    maintenance_update = False
    if pr:
        base, head = pr["base"]["sha"], pr["head"]["sha"]
        # Disable rename detection so both sides are always classified.
        changed = git("diff", "--no-renames", "--name-only", "-z", base + "..." + head)
        paths = [os.fsdecode(p) for p in changed.split(b"\0") if p]
        changed_count = len(paths)
        decision = classify(
            paths,
            pull_request=True, draft=pr["draft"],
            same_repository=pr["head"]["repo"]["full_name"] == os.environ["GITHUB_REPOSITORY"],
        )
        # A synchronize event can contain a test-only commit even though the
        # entire PR still includes source changes. The full diff is still guarded.
        if event.get("action") == "synchronize" and event.get("before"):
            delta = git("diff", "--no-renames", "--name-only", "-z", event["before"], head)
            if preview_maintenance_only(os.fsdecode(p) for p in delta.split(b"\0") if p):
                maintenance_update = True
                decision = replace(decision, build=False, offline=False, orion=False)
    elif kind == "push":
        before, after = event["before"], event["after"]
        changed = git("diff", "--no-renames", "--name-only", "-z", before, after)
        paths = [os.fsdecode(p) for p in changed.split(b"\0") if p]
        changed_count = len(paths)
        decision = classify(paths)
    elif kind == "workflow_dispatch":
        decision = Decision(False, True, False, False, ())
    else:
        raise ValueError(f"Unsupported event: {kind}")
    reason = ("Protected production paths changed" if decision.rejected else
              "Manual offline dispatch" if kind == "workflow_dispatch" else
              "Documentation/generated-preview-only update" if maintenance_update else
              "Draft pull request" if pr and pr["draft"] else
              "Relevant source, workflow or test changes" if decision.offline else
              "No relevant offline paths changed")
    print(decision)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        for name in ("build", "offline", "orion", "guard"):
            print(f"{name}={str(getattr(decision, name)).lower()}", file=output)
        print(f"reason={reason}", file=output)
        print(f"protected_count={len(decision.rejected)}", file=output)
        if changed_count is not None:
            print(f"changed_count={changed_count}", file=output)
    if decision.rejected:
        raise SystemExit("Protected paths changed: " + repr(decision.rejected))


if __name__ == "__main__":
    main()
