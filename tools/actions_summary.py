"""Write compact, bounded Markdown for catalogue Actions jobs."""

import csv
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unicodedata


ROOT = os.environ.get("GITHUB_SERVER_URL", "https://github.com") + "/" + os.environ.get("GITHUB_REPOSITORY", "")
RUN = f"{ROOT}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}"
STEPS = json.loads(os.environ.get("SUMMARY_STEPS", "{}"))
TEMP = Path(os.environ.get("RUNNER_TEMP", "."))


def md(value):
    value = str(value if value is not None else "Unavailable")
    return re.sub(r"([\\`*_{}\[\]()|#!])", r"\\\1", html.escape(" ".join(value.split())))


def info(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def outcome(step):
    return STEPS.get(step, {}).get("outcome")


def output(step, name):
    return STEPS.get(step, {}).get("outputs", {}).get(name)


def state(step):
    return {"success": "Passed", "failure": "Failed", "cancelled": "Cancelled"}.get(outcome(step), "Not run")


def failed(stages):
    return next((label for key, label in stages.items() if outcome(key) == "failure"), None)


def commit(value, repo=ROOT):
    return f"[`{value[:7]}`]({repo}/commit/{value})" if isinstance(value, str) and re.fullmatch(r"[a-f0-9]{40}", value) else "Unavailable"


def head():
    proc = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True)
    return proc.stdout.strip() if proc.returncode == 0 else None


def artifact(step, label):
    ident = str(output(step, "artifact-id") or "")
    return f"[{label}]({RUN}/artifacts/{ident})" if ident.isdecimal() and outcome(step) == "success" else "Unavailable"


def job_status():
    return {"success": "succeeded", "failure": "failed", "cancelled": "cancelled"}.get(os.environ.get("SUMMARY_STATUS"), "unknown")


def table(*rows):
    return ["| Field | Result |", "| --- | --- |", *(f"| {key} | {value} |" for key, value in rows)]


def failure(label):
    return f"**Failed stage:** {md(label or 'See the job log')} · [Run log]({RUN})"


def trigger():
    event = os.environ.get("GITHUB_EVENT_NAME")
    ref = os.environ.get("GITHUB_REF_NAME")
    if event == "pull_request":
        number = info(os.environ.get("GITHUB_EVENT_PATH", "")).get("number")
        return f"[PR #{number}]({ROOT}/pull/{number})" if isinstance(number, int) else "PR preview"
    if event == "push":
        return "Dated CSV upload to `catalogue-data`" if ref == "catalogue-data" else "Main push"
    if price_dispatch():
        return "Manual Steam price refresh on `main`"
    return f"Manual run · {md(ref)}"


def price_dispatch():
    return (os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and os.environ.get("GITHUB_REF_NAME") == "main"
            and os.environ.get("GITHUB_WORKFLOW") == "Refresh Steam prices")


def rows(filename):
    if outcome("collect") == "success":
        try:
            with (Path("data/output") / filename).open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.reader(stream, delimiter=";")
                if next(reader, None):
                    return f"{sum(1 for row in reader if row):,}"
        except (OSError, ValueError, csv.Error):
            pass
    return "Unavailable"


def enrich():
    data = info("data/output/run-provenance.json")
    status = os.environ.get("SUMMARY_STATUS", "")
    eligible = status == "success" and (price_dispatch() or (
        os.environ.get("GITHUB_EVENT_NAME") == "push" and os.environ.get("GITHUB_REF_NAME") in {"main", "catalogue-data"}))
    private = output("private", "result") or ("Not confirmed" if os.environ.get("SUMMARY_PUBLISH_DATA") == "true" else "Not requested")
    cache = output("cache", "result") or "Not confirmed"
    stage = failed({"source": "Input validation", "seed": "Cache validation", "collect": "Collection or build", "cache": "Cache persistence", "private": "Private output push", "upload": "Artifact upload"})
    public = ("Eligible for publisher validation; not deployed by this workflow" if eligible
              else "Private only" if status == "success" else "Not eligible — enrichment did not succeed")
    return [
        f"## Catalogue enrichment — {job_status()}", "",
        "The publisher reports the public deployment separately." if status == "success" else failure(stage), "",
        *table(
            ("Trigger", trigger()), ("Input", md(data.get("input_filename"))),
            ("Source / pipeline", f"{commit(data.get('input_commit'))} · {commit(data.get('pipeline_commit'))}"),
            ("Trigger commit", commit(os.environ.get("GITHUB_SHA"))),
            ("Source rows / unique Boosteroid IDs", f"{md(data.get('rows'))} / {md(data.get('unique_ids'))}"),
            ("Curated rows", f"All platforms: {rows('boosteroid-curated.csv')} · Steam only: {rows('boosteroid-only_steam_curated.csv')}"),
            ("Private outputs", f"{md(private)} · {commit(output('private', 'commit'))}"),
            ("Steam cache", md(cache)),
            ("Download", artifact("upload", "Curated catalogue bundle")),
            ("Public Pages", public),
        ),
    ]


def steam_prices():
    summary = info("data/steam-price-watch/summary.json")
    counts = summary.get("counts", {})
    ok = summary.get("status") == "complete"
    if ok and os.environ.get("SUMMARY_PUBLISH_DATA") == "false":
        detail = "Preview only: no private baseline was changed and no public deployment was requested."
    elif ok and outcome("private") == "success":
        detail = "Verified observations were saved with the private catalogue. Public Pages has its own deployment result."
    elif ok:
        detail = "The scan completed, but a private catalogue update was not confirmed."
    else:
        detail = f"Stopped without advancing the price history. {md(summary.get('error'))}"
    return [f"## French Steam price refresh — {'complete' if ok else 'failed'}", "", detail, "", *table(
        ("Inventory", f"{md(summary.get('appids'))} linked App IDs · {md(summary.get('unlinked_steam_rows'))} Steam rows without links"),
        ("Requests", f"{md(summary.get('requests'))} total · {md(counts.get('free_checks', 0))} individual free-status checks · {md(summary.get('elapsed_seconds'))} s"),
        ("Verified", f"{md(counts.get('priced', 0))} priced · {md(counts.get('permanently_free', 0))} free to play · {md(counts.get('zero_price_promotions', 0))} explicit zero-price offers"),
        ("Current price movement", f"{md(counts.get('final_price_decreased', 0))} lower · {md(counts.get('final_price_increased', 0))} higher · {md(counts.get('base_price_changed', 0))} base-price changes"),
        ("Change report", f"{md(summary.get('change_rows'))} rows · {artifact('price_report', 'Private CSV and scan summary')}"),
        ("Unresolved", f"{md(counts.get('no_price', 0))} no price · {md(counts.get('unsuccessful', 0))} unsuccessful · {md(counts.get('needs_free_verification', 0) + counts.get('unverified_free_status', 0))} free status unverified"
                       + f" · {md(counts.get('retained_last_observation', 0))} kept their last verified value"),
    )]


def pages():
    event = info(os.environ.get("GITHUB_EVENT_PATH", "")).get("workflow_run", {})
    run_id = event.get("id")
    run_link = f"[Enrichment run]({ROOT}/actions/runs/{run_id})" if isinstance(run_id, int) else "Unavailable"
    meta = info("snapshot/run-provenance.json") if outcome("download") == "success" else {}
    destination = output("push", "result")
    if output("provenance", "decision") == "skip":
        heading, detail = "skipped", md(output("provenance", "reason"))
    elif outcome("live") == "success":
        heading = "published and verified" if destination == "updated" else "already current — verified"
        detail = "[Open the public catalogue](https://djebaz.github.io/boosteroid-catalogue/)"
    elif destination == "updated":
        heading, detail = "public commit pushed — live verification not confirmed", failure("Live HTTPS verification")
    else:
        stage = failed({"checkout": "Trusted pipeline checkout", "download": "Artifact download", "provenance": "Provenance verification", "validate": "HTML validation", "credential": "Publishing credential", "destination": "Destination checkout", "push": "Public push", "live": "Live HTTPS verification"})
        heading = "failed — public commit not confirmed" if outcome("push") == "failure" else "failed — no new public commit"
        detail = failure(stage)
    return [f"## Public catalogue — {heading}", "", detail, "", *table(
        ("Source build", f"{run_link} · attempt {md(event.get('run_attempt'))} · {md(event.get('head_branch'))}"),
        ("Snapshot", f"{md(meta.get('input_filename'))} · {commit(meta.get('input_commit'))}"),
        ("Destination", commit(output("push", "commit"), "https://github.com/djebaz/boosteroid-catalogue")),
    )]


def extension():
    ok = outcome("upload") == "success"
    fallback = failed({"package": "ZIP packaging or verification", "upload": "Artifact upload"})
    result = "built and verified" if ok else "package verified — artifact upload failed" if outcome("upload") == "failure" and outcome("package") == "success" else "not available"
    archive = Path("dist/orion-boosteroid.zip")
    manifest = info("src-ext/manifest.json") if outcome("package") == "success" else {}
    return [f"## Browser extension package — {result}", "",
            "Package validation only; not installed or tested in a browser." if ok else failure(fallback), "",
            *table(("Source", f"{trigger()} · {commit(head())}"),
                   ("Extension version", md(manifest.get("version"))),
                   ("ZIP structure, integrity and source bytes", state("package")),
                   ("Download", f"{artifact('upload', archive.name)} · {archive.stat().st_size:,} bytes" if ok and archive.is_file() else "Unavailable"))]


def checks():
    status = job_status()
    pr_head = info(os.environ.get("GITHUB_EVENT_PATH", "")).get("pull_request", {}).get("head", {}).get("sha")
    lines = [f"## Offline review checks — {md(status)}", "", "Offline validation only; no live collection, browser smoke, or deployment.", "",
             *table(("Context", trigger()), ("Tested commit", commit(head())), ("PR head", commit(pr_head)) if pr_head else ("Run", f"[Job log]({RUN})"),
                    ("Python suite", state("python")), ("Exporter inventory (Node)", state("inventory")), ("Grouped viewer (Node)", state("viewer")))]
    if status == "failed":
        lines += ["", f"[Full job log]({RUN})"]
    excerpts = []
    for step, filename, label in (("python", "offline-python.log", "Python suite"),
                                  ("inventory", "offline-inventory.log", "tests/check_native_inventory.js"),
                                  ("viewer", "offline-viewer.log", "tests/check_grouped_viewer.js")):
        if outcome(step) == "failure":
            excerpts.extend(extract_failures(TEMP / filename, label))
    if excerpts:
        # A fenced plain-text block; no embedded log line can close it.
        lines += ["", "### Failed checks excerpt", "", "````text", *("\n".join(excerpts[:3]).replace("`", "'").splitlines()), "````"]
    return lines


TERMINAL = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
SENSITIVE = re.compile(r"(?i)authorization|bearer|cookie|secret|password|token|api[_ -]?key|https?://|github_pat_|gh[pousr]_|(?:[^;\s]+;){3}|[\"']?\braw[_ -]?csv\b")
FAIL_NAME = re.compile(r"^(?:FAIL|ERROR): ([A-Za-z0-9_.() ]{1,160})$")
FAIL_LINE = re.compile(r"^(?:AssertionError|TypeError|ValueError|ReferenceError|SyntaxError|Error)(?: \[ERR_[A-Z_]+\])?(?::.*)?$")
SOURCE_LINE = re.compile(r"(?:^|[/\\])((?:tests|src-py|src-js|src-ext)/[A-Za-z0-9_./-]+)(?::(\d+)(?::\d+)?|\", line (\d+))")


def extract_failures(path, label):
    if not path.is_file():
        return []
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - 128 * 1024))
        raw = stream.read().decode("utf-8", errors="replace")
    blocks, block = [], []
    for line in raw.splitlines():
        line = "".join(c for c in TERMINAL.sub("", line).strip() if not unicodedata.category(c).startswith("C"))
        match = FAIL_NAME.fullmatch(line)
        if match:
            if block:
                blocks.append(block)
            block = [f"FAILED: {match[1]}"]
        elif FAIL_LINE.fullmatch(line):
            if not block:
                block = [f"FAILED: {label}"]
            if len(line) <= 200 and not SENSITIVE.search(line) and not re.search(r"[\[\]{}<>=]|['\"]", line.split(":", 1)[-1]):
                block.append(line)
            else:
                block.append(line.split(":", 1)[0] + " (see full log for details)")
        elif found := SOURCE_LINE.search(line):
            if block:
                block.append(f"{found[1]}:{found[2] or found[3]}")
    if block:
        blocks.append(block)
    return ["\n".join(list(dict.fromkeys(item))[:10]) for item in blocks[:3]]


def html_build():
    status = os.environ.get("SUMMARY_STATUS", "")
    metrics = info("data/output/html-build-metrics.json")
    production = output("build", "production_code") == "true"
    detail = ("See the separate private write job." if production else "Artifact-only preview.") if status == "success" else failure(failed({"tests": "Offline generator tests", "build": "Build or validation", "upload": "Artifact upload"}))
    return [f"## Standalone catalogue — {job_status()}", "", detail, "", *table(
        ("Curated data / viewer code", f"{commit(metrics.get('data_commit'))} · {commit(metrics.get('pipeline_commit'))}"),
        ("Validation", state("build")), ("Download", artifact("upload", "HTML, JSON and build metrics")),
        ("Build metrics", f"{md(metrics.get('html_bytes'))} HTML bytes · {md(metrics.get('compact_json_bytes'))} compact JSON bytes · {md(metrics.get('generation_seconds'))} seconds"),
    ), "", "This workflow does not deploy to public Pages."]


def main():
    render = {"enrich": enrich, "pages": pages, "extension": extension, "checks": checks,
              "html-build": html_build, "steam-prices": steam_prices}
    lines = render[sys.argv[1]]()
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
