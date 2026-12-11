"""Assemble the standalone catalogue UX preview from separate local assets."""

import argparse
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
ASSET_ROOT = ROOT / "html-template"
FIXTURE = ROOT.parent / "tests" / "fixtures" / "catalogue.json"
OUTPUT = ROOT.parent / "data" / "output" / "boosteroid-viewer-preview.html"
REVIEW_OUTPUT = ROOT.parent / "devdocs" / "boosteroid-viewer-prototype.html"
ASSETS = {
    "@@VIEWER_CSS@@": "viewer.css",
    "@@CATALOGUE_JSON@@": "catalogue.json",
    "@@VIEWER_JS@@": "viewer.js",
}


def read_text(path: Path) -> str:
    """Read UTF-8 source without changing its line endings."""
    return path.read_bytes().decode("utf-8")


def build() -> bytes:
    """Return deterministic HTML bytes without fetching external resources."""
    template = read_text(ASSET_ROOT / "template.html")
    values = {marker: read_text(FIXTURE if marker == "@@CATALOGUE_JSON@@" else ASSET_ROOT / name) for marker, name in ASSETS.items()}
    for marker in ASSETS:
        if template.count(marker) != 1:
            raise ValueError(f"Expected exactly one occurrence of {marker}")

    payload = values["@@CATALOGUE_JSON@@"]
    records = json.loads(payload)
    if not isinstance(records, list) or any(not isinstance(record, dict) for record in records):
        raise ValueError("Catalogue fixture must be an array of objects")
    # Preserve the fixture formatting, but prevent embedded JSON from closing its script.
    values["@@CATALOGUE_JSON@@"] = payload.replace("<", r"\u003c")
    for marker, tag in (("@@VIEWER_CSS@@", "style"), ("@@VIEWER_JS@@", "script")):
        if re.search(r"</" + tag + r"(?=[\s/>])", values[marker], re.IGNORECASE):
            raise ValueError(f"Unsafe closing tag in {ASSETS[marker]}")

    pattern = "|".join(re.escape(marker) for marker in ASSETS)
    return re.sub(pattern, lambda match: values[match.group()], template).encode("utf-8")


def main() -> int:
    """Build the preview, or check the existing output without writing."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify existing HTML without writing")
    parser.add_argument("--review", action="store_true", help="Target the temporary PR review artifact")
    args = parser.parse_args()
    output = REVIEW_OUTPUT if args.review else OUTPUT
    result = build()
    if args.check:
        if not output.is_file() or output.read_bytes() != result:
            print(f"Preview differs: {output}")
            return 1
        print(f"Preview matches: {output}")
        return 0
    if not output.is_file() or output.read_bytes() != result:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(result)
    print(f"Preview ready: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
