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
    "tools/catalogue_triggers.py",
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
