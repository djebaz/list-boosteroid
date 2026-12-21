"""Write compact, bounded Markdown for catalogue Actions jobs."""

import csv
from datetime import datetime, timezone
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unicodedata
from zoneinfo import ZoneInfo

if __package__:
    from .catalogue_state import latest_scheduled_slot, refresh_outstanding
else:
    from catalogue_state import latest_scheduled_slot, refresh_outstanding


ROOT = os.environ.get("GITHUB_SERVER_URL", "https://github.com") + "/" + os.environ.get("GITHUB_REPOSITORY", "")
RUN = f"{ROOT}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}"
STEPS = json.loads(os.environ.get("SUMMARY_STEPS", "{}"))
TEMP = Path(os.environ.get("RUNNER_TEMP", "."))


def md(value):
    value = str(value if value is not None else "Unavailable")
    return re.sub(r"([\\`*_{}\[\]()|#!])", r"\\\1", html.escape(" ".join(value.split())))


def info(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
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
        payload = info(os.environ.get("GITHUB_EVENT_PATH", ""))
        commits = payload.get("commits", [])
        raw_path = "data/input/boosteroid-catalogue.csv"
        if any(raw_path in change.get(key, []) for change in commits if isinstance(change, dict)
               for key in ("added", "modified", "removed")):
            return "Main raw CSV upload"
        return "Main push"
    if event == "schedule":
        return "Scheduled Steam price refresh (Paris time)"
    if price_dispatch() or (event == "workflow_dispatch" and os.environ.get("BUILD_MODE") == "refresh_prices"):
        return "Manual Steam price refresh"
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
    if not summary:
        return ["## French Steam price refresh — not confirmed", "", "No scan summary was written. No price-scan counts are available; see the run log."]
    counts = summary.get("counts", {})
    lower = counts.get("final_price_decreased", 0)
    higher = counts.get("final_price_increased", 0)
    ok = summary.get("status") == "complete"
    if ok and os.environ.get("BUILD_PRODUCTION", os.environ.get("SUMMARY_PUBLISH_DATA")) == "false":
        detail = "Preview only: production price history was not changed and no public deployment was requested."
    elif ok and (outcome("persist") == "success" or outcome("private") == "success"):
        detail = "Verified observations were saved with the private catalogue. Public Pages has its own deployment result."
    elif ok:
        detail = "The scan completed, but a private catalogue update was not confirmed."
    else:
        detail = "Refresh did not complete; no successful price-history advancement confirmed. See the run log."
    return [f"## French Steam price refresh — {'complete' if ok else 'failed'}", "", detail, "", *table(
        ("Final prices changed", f"{number(lower + higher)} App IDs · {number(lower)} lower · {number(higher)} higher" if ok else "Scan incomplete; counts are not final"),
        ("Promotions / base price", f"{number(counts.get('promotions_started'))} starts · {number(counts.get('promotions_ended'))} ends · {number(counts.get('base_price_changed', 0))} base-price changes (may overlap)"),
        ("Unchanged / retained", f"{number(counts.get('unchanged', 0))} verified unchanged · {number(counts.get('retained_last_observation', 0))} carried forward without a new quote"),
        ("Inventory", f"{md(summary.get('appids'))} linked App IDs · {md(summary.get('unlinked_steam_rows'))} Steam rows without links"),
        ("Requests", f"{md(summary.get('requests'))} total · {md(counts.get('free_checks', 0))} individual free-status checks · {md(summary.get('elapsed_seconds'))} s"),
        ("Verified", f"{md(counts.get('priced', 0))} priced · {md(counts.get('permanently_free', 0))} free to play · {md(counts.get('zero_price_promotions', 0))} explicit zero-price offers"),
        ("Change report", f"{md(summary.get('change_rows'))} rows · {artifact('price_report', 'Private CSV and scan summary')}"),
        ("Unresolved", f"{md(counts.get('no_price', 0))} no price · {md(counts.get('unsuccessful', 0))} unsuccessful · {md(counts.get('needs_free_verification', 0) + counts.get('unverified_free_status', 0))} free status unverified"
                       + f" · {md(counts.get('retained_last_observation', 0))} kept their last verified value"),
    )]


def pages():
    event = info(os.environ.get("GITHUB_EVENT_PATH", "")).get("workflow_run", {})
    run_id = event.get("id")
    run_link = f"[Catalogue build]({ROOT}/actions/runs/{run_id})" if isinstance(run_id, int) else "Unavailable"
    meta = info("snapshot/run-provenance.json")
    destination = output("push", "result")
    if output("provenance", "decision") == "skip" or output("fresh", "decision") == "skip":
        heading, detail = "skipped", md(output("fresh", "reason") or output("provenance", "reason"))
    elif outcome("live") == "success":
        heading = "published and verified" if destination == "updated" else "already current — verified"
        detail = "[Open the public catalogue](https://djebaz.github.io/boosteroid-catalogue/)"
    elif destination == "updated":
        heading, detail = "public commit pushed — live verification not confirmed", failure("Live HTTPS verification")
    else:
        stage = failed({"checkout": "Trusted pipeline checkout", "download": "Artifact download", "provenance": "Provenance verification", "validate": "HTML validation", "credential": "Publishing credential", "destination": "Destination checkout", "fresh": "Final freshness recheck", "push": "Public push", "live": "Live HTTPS verification"})
        heading = "failed — public commit not confirmed" if outcome("push") == "failure" else "failed — no new public commit"
        detail = failure(stage)
    return [f"## Public catalogue — {heading}", "", detail, "", *table(
        ("Source build", f"{run_link} · attempt {md(event.get('run_attempt'))} · {md(event.get('event'))} · {md(event.get('head_branch'))}"),
        ("Mode / source", f"{md(meta.get('mode'))} · {commit(meta.get('pipeline_commit') or event.get('head_sha'))}"),
        ("Input / data snapshot", f"{md(meta.get('input_filename'))} · {commit(meta.get('data_commit'))}" if meta.get("mode") != "html_only" else f"Pinned curated inputs · {commit(meta.get('data_commit'))}"),
        ("Trigger revision", commit(meta.get("trigger_sha") or event.get("head_sha"))),
        ("HTML SHA-256", md(meta.get("html_sha256"))),
        ("Persisted artifact verification", "Passed" if output("provenance", "decision") == "publish" else "Skipped — not eligible" if output("provenance", "decision") == "skip" else state("provenance")),
        ("HTML safety / freshness recheck", f"{state('validate')} / {state('fresh')}"),
        ("Public push / live HTTPS", f"{state('push')} / {state('live')}"),
        ("Verification", "Served HTML matches the validated build artifact" if outcome("live") == "success" else "Not confirmed"),
        ("Destination", commit(output("push", "commit"), "https://github.com/djebaz/boosteroid-catalogue")),
    )]


def extension():
    ok = outcome("upload") == "success"
    fallback = failed({"checkout": "Source checkout", "guard": "Protected-path check", "package": "ZIP packaging or verification", "upload": "Artifact upload"})
    result = "built and verified" if ok else "package verified — artifact upload failed" if outcome("upload") == "failure" and outcome("package") == "success" else "not available"
    archive = Path("dist/orion-boosteroid.zip")
    manifest = info("src-ext/manifest.json") if outcome("package") == "success" else {}
    return [f"## Browser extension package — {result}", "",
            "Package validation only; not installed or tested in a browser." if ok else failure(fallback), "",
            *table(("Source", f"{trigger()} · {commit(head())}"),
                   ("Extension", f"{md(manifest.get('name'))} · version {md(manifest.get('version'))}"),
                   ("ZIP structure, integrity and source bytes", state("package")),
                   ("Download", f"{artifact('upload', archive.name)} · {archive.stat().st_size:,} bytes" if ok and archive.is_file() else "Not available"),
                   ("Retention", "30 days" if ok else "Not applicable"))]


TEST_START = re.compile(r"^(test_[A-Za-z0-9_]+) \(([A-Za-z0-9_.]+)\) \.\.\.\s*(.*)$")
TEST_RESULT = re.compile(r"^(ok|FAIL|ERROR|skipped(?: .*)?|expected failure|unexpected success)$")
TEST_TOTAL = re.compile(r"^Ran (\d+) tests? in ([\d.]+)s$")
TEST_END = re.compile(r"^(OK|FAILED)(?: \(([^)]*)\))?$")


def python_test_metrics(path):
    """Read bounded unittest output; never infer pass counts from a truncated log."""
    try:
        if path.stat().st_size > 2 * 1024 * 1024:
            return {}
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    suites = {}
    pending = None
    total = duration = result = None
    counts = {}
    for raw_line in raw.splitlines():
        line = TERMINAL.sub("", raw_line).strip()
        match = TEST_START.fullmatch(line)
        if match:
            pending = match[2].split(".")[0]
            line = match[3]
        if pending and (match := TEST_RESULT.fullmatch(line)):
            key = "skipped" if line.startswith("skipped") else line
            row = suites.setdefault(pending, {})
            row[key] = row.get(key, 0) + 1
            pending = None
        if match := TEST_TOTAL.fullmatch(line):
            total, duration = int(match[1]), float(match[2])
            result, counts = None, {}
        elif total is not None and (match := TEST_END.fullmatch(line)):
            result = match[1]
            counts = {key.strip(): int(value) for key, value in re.findall(r"([a-z ]+)=(\d+)", match[2] or "")}
    if result is None:
        return {}
    failures, errors = counts.get("failures", 0), counts.get("errors", 0)
    skipped, expected = counts.get("skipped", 0), counts.get("expected failures", 0)
    unexpected = counts.get("unexpected successes", 0)
    # Subtest/fixture errors can outnumber executed tests. Report incidents,
    # not a fabricated count of successful test cases, when logs disagree.
    observed = sum(sum(row.values()) for row in suites.values())
    observed_failures = sum(row.get("FAIL", 0) for row in suites.values())
    observed_errors = sum(row.get("ERROR", 0) for row in suites.values())
    complete = (observed == total and observed_failures == failures and observed_errors == errors
                and all(sum(row.get(key, 0) for row in suites.values()) == count
                        for key, count in (("skipped", skipped), ("expected failure", expected),
                                           ("unexpected success", unexpected))))
    return {"total": total, "duration": duration, "failures": failures, "errors": errors,
            "skipped": skipped, "expected": expected, "unexpected": unexpected,
            "passed": sum(row.get("ok", 0) for row in suites.values()) if complete else None,
            "suites": suites if complete else {}, "result": result}


def offline_context():
    event = info(os.environ.get("GITHUB_EVENT_PATH", ""))
    pr = event.get("pull_request", {})
    return (
        ("Context", f"[PR #{event['number']}]({ROOT}/pull/{event['number']})" if pr and isinstance(event.get("number"), int) else trigger()),
        ("Event / action", f"{md(os.environ.get('GITHUB_EVENT_NAME'))} / {md(event.get('action') or 'None')}"),
        ("PR status", "Draft" if pr.get("draft") else "Ready for review" if pr else "Not a PR event"),
        ("PR head", commit(pr.get("head", {}).get("sha"))),
        ("Base revision", commit(pr.get("base", {}).get("sha"))),
    )


def routing():
    decision = output("paths", "offline")
    reason = output("paths", "reason")
    disposition = ("Full offline suite scheduled" if decision == "true" else "Full offline suite skipped") if outcome("paths") == "success" else "Classification failed; suite not scheduled"
    return ["## Offline check routing", "", disposition, "", *table(
        *offline_context(),
        ("Changed paths", md(output("paths", "changed_count") or "Not applicable")),
        ("Protected production paths", md(output("paths", "protected_count"))),
        ("Decision reason", md(reason or "See classifier log")),
        ("Classification", state("paths")),
    ), "", "The trusted PR guard runs independently of the full offline suite."]


def guard():
    """Summarize trusted-base verification, not a claim of repository enforcement."""
    return [f"## Trusted protected-path guard — {md(job_status())}", "",
            "The guard uses trusted base code and fetches the PR commit only for diff inspection, not execution.", "",
            *table(*offline_context(),
                   ("Trusted checkout", state("checkout")),
                   ("Exact PR head fetched", state("fetch")),
                   ("Changed paths inspected", md(output("guard", "changed_count"))),
                   ("Rejected production paths", md(output("guard", "protected_count"))),
                   ("Protected-path decision", state("guard")),
                   ("Commit status reported", state("report")),
                   ("Status context", "catalogue/protected-paths")),
            "", "Protected: raw input, production cache, price state and production output. PR test outputs are mergeable.",
            "", "A successful status does not establish that repository rules require or independently enforce it."]


def checks():
    status = job_status()
    metrics = python_test_metrics(TEMP / "offline-python.log") if outcome("python") in ("success", "failure") else {}
    lines = [f"## Offline review checks — {md(status)}", "",
             "Offline validation only; no live collection, browser smoke, or deployment.", "",
             "### Execution context", "", *table(*offline_context(),
                 ("Tested commit", commit(head())), ("Run", f"[Full job log]({RUN})")),
             "", "### Check results", "", *table(
                 ("Python suite", state("python")),
                 ("Exporter inventory (Node)", state("inventory")),
                 ("Grouped viewer (Node)", state("viewer")))]
    if metrics:
        lines += ["", "### Python test totals", "", *table(
            ("Executed", number(metrics["total"])),
            ("Passed", number(metrics["passed"])),
            ("Failures / errors", f"{number(metrics['failures'])} / {number(metrics['errors'])}"),
            ("Skipped / expected failures", f"{number(metrics['skipped'])} / {number(metrics['expected'])}"),
            ("Unexpected successes", number(metrics["unexpected"])),
            ("Duration", f"{metrics['duration']:.3f} s"),
        )]
        if metrics["suites"]:
            lines += ["", "### Test suites", "",
                      "| Suite | Passed | Failures / errors | Skipped | Other |",
                      "| --- | ---: | ---: | ---: | ---: |"]
            for name, row in sorted(metrics["suites"].items())[:50]:
                lines.append(f"| {md(name)} | {row.get('ok', 0)} | {row.get('FAIL', 0)} / {row.get('ERROR', 0)} | "
                             f"{row.get('skipped', 0)} | {row.get('expected failure', 0) + row.get('unexpected success', 0)} |")
            if len(metrics["suites"]) > 50:
                lines += ["", "Additional suites: see the full log."]
        else:
            lines += ["", "Per-suite counts unavailable: verbose results do not reconcile with the unittest totals."]
    else:
        lines += ["", "Python totals unavailable (not run, interrupted or incomplete log)."]
    if status == "failed":
        lines += ["", failure(failed({"checkout": "Source checkout", "setup": "Python setup",
                                      "python": "Python suite", "inventory": "Exporter inventory", "viewer": "Grouped viewer"}))]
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


def number(value):
    """Format numeric metrics only; never render arbitrary diagnostic payloads."""
    return f"{value:,}" if isinstance(value, (int, float)) and not isinstance(value, bool) else "Unavailable"


def size(value):
    return f"{value / (1024 * 1024):.2f} MiB ({value:,} bytes)" if isinstance(value, int) else "Unavailable"


def csv_snapshot(path):
    """Read actual curated rows; never count a header or silently merge duplicate IDs."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, delimiter=";", strict=True)
            fields = reader.fieldnames or []
            if not {"boosteroid_id", "steam_tags"} <= set(fields) or len(set(fields)) != len(fields):
                return None
            records = {}
            for row in reader:
                key = row.get("boosteroid_id")
                if not key or key in records or None in row or None in row.values():
                    return None
                records[key] = {k: v.replace("\r\n", "\n").replace("\r", "\n") for k, v in row.items()}
            return {"fields": fields, "records": records}
    except (OSError, ValueError, csv.Error):
        return None


def catalogue_delta(before, after):
    """Compare by Boosteroid ID, excluding only collected_at and row ordering."""
    if before is None or after is None:
        return None
    old, new = before["records"], after["records"]
    common = old.keys() & new.keys()
    fields = (set(before["fields"]) | set(after["fields"])) - {"collected_at"}
    updated = sum(any(old[key].get(f, "") != new[key].get(f, "") for f in fields)
                  for key in common)
    return {"previous": len(old), "current": len(new), "added": len(new.keys() - old.keys()),
            "updated": updated, "removed": len(old.keys() - new.keys()),
            "unchanged": len(common) - updated, "net": len(new) - len(old),
            "schema_changed": set(before["fields"]) != set(after["fields"])}


def record_count(value):
    return len(value) if isinstance(value, (dict, list)) else None


def file_link(sha, filename, label=None, directory="data/output"):
    if not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{40}", sha):
        return "Not confirmed"
    return f"[{md(label or filename)}]({ROOT}/blob/{sha}/{directory}/{filename})"


def price_schedule(production, persisted, mode, cache):
    """Show only recorded successful production refreshes, not a local scan's intent."""
    if not production:
        return ["", "### Production price refresh", "", "Not applicable to private previews."]
    data = (info("data/steam-price-watch/summary.json") if persisted and mode == "refresh_prices"
            else cache.get("production_price_summary"))
    if data is None:
        return ["", "### Production price refresh", "", "Schedule status not confirmed; production snapshot metadata was unavailable."]
    now = datetime.now(timezone.utc)
    slot = latest_scheduled_slot(now)
    def local(value):
        try:
            when = datetime.fromisoformat(value)
            if when.tzinfo is None:
                return "Not recorded"
            return when.astimezone(ZoneInfo("Europe/Paris")).strftime("%Y-%m-%d %H:%M %Z")
        except (ValueError, TypeError):
            return "Not recorded"
    last = data.get("completed_at") if data.get("status") == "complete" else None
    try:
        due = refresh_outstanding(data, now)
    except (TypeError, ValueError):
        due = None
    lines = ["", "### Production price refresh", "", *table(
        ("Last recorded successful refresh", local(last)),
        ("Latest scheduled slot", local(slot.isoformat())),
        ("Schedule", "Monday / Thursday · 21:00 Europe/Paris"),
        ("Status", "Outstanding — run refresh_prices" if due else "Current" if due is False else "Not confirmed"),
    )]
    if due:
        lines += ["", "Ordinary incremental and HTML-only builds do not discharge this refresh."]
    return lines


def build():
    """Summarize the unified build without confusing artifacts with deployment."""
    prepared = outcome("prepare") == "success" or outcome("collect") == "success"
    meta = info("data/output/run-provenance.json") if prepared else {}
    cache = info(TEMP / "catalogue-cache-metrics.json") if prepared else {}
    scan = info("data/cache/steam-appdetails/summary.json") if prepared else {}
    selected = scan.get("selection", {})
    metrics = info(TEMP / "catalogue-html-metrics.json") if prepared else {}
    # Derive display counts from validated output files, not mixed stdout.
    mode = os.environ.get("BUILD_MODE", "incremental")
    production = os.environ.get("BUILD_PRODUCTION") == "true"
    pr = os.environ.get("BUILD_PR", "0")
    successful = outcome("collect") == "success"
    persisted = outcome("persist") == "success"
    status = job_status()
    full_name, steam_name = "boosteroid-curated.csv", "boosteroid-only_steam_curated.csv"
    full = csv_snapshot(Path("data/output") / full_name) if successful else None
    steam = csv_snapshot(Path("data/output") / steam_name) if successful else None
    full_delta = catalogue_delta(csv_snapshot(TEMP / "catalogue-before" / full_name), full) if cache.get("baseline_recorded") else None
    steam_delta = catalogue_delta(csv_snapshot(TEMP / "catalogue-before" / steam_name), steam) if cache.get("baseline_recorded") else None
    stage = failed({"source": "Source checkout", "snapshot": "Production snapshot", "prepare": "Input/cache preparation",
                    "collect": "Collection, curation, rendering or validation", "partial": "Partial cache persistence",
                    "persist": "Production persistence", "cache": "PR cache packaging", "cache_upload": "PR cache upload",
                    "upload": "Validated bundle upload", "raw_html": "HTML upload", "raw_csv": "CSV upload",
                    "raw_steam": "Steam CSV upload", "raw_json": "JSON upload", "price_report": "Private price report upload"})
    labels = {"incremental": "Update catalogue", "refresh_prices": "Update catalogue + prices", "html_only": "HTML only"}
    scope = "Production" if production else f"Private PR #{pr}" if pr.isdecimal() and int(pr) else "Private branch"
    eligible = production and persisted and outcome("upload") == "success" and status == "succeeded"
    previous_hashes = cache.get("previous_output_hashes")
    output_hashes = meta.get("files")
    private_result = ("Updated" if previous_hashes != output_hashes else "Unchanged content — provenance recorded") if persisted and previous_hashes and output_hashes else "Persisted" if persisted else "Not confirmed" if production else "Not requested"
    detail = ("Private production catalogue persisted. Public Pages: eligible for publishing; deployment is reported separately."
              if eligible else "Production files persisted; public publication is not eligible." if persisted else
              "Private preview; no production files or public site changed." if status == "succeeded" and not production else
              "No new production output set confirmed. Public Pages: not eligible." if production else
              "Private preview failed; the last successful PR output is not replaced by this build.")
    lines = [f"## Catalogue build — {md(scope)} · {md(status)}", "", detail, ""]
    if status != "succeeded":
        lines += [failure(stage), ""]
    if pr.isdecimal() and int(pr):
        lines += [f"[Pull request #{pr}]({ROOT}/pull/{pr}) · [Full run log]({RUN})", ""]
    if mode != "refresh_prices":
        lines += ["", "**Steam price scan:** not requested; existing prices kept."]
    else:
        if prepared:
            lines += steam_prices()
        else:
            lines += ["**Steam price scan:** not started; build preparation did not complete."]
        if not prepared or info("data/steam-price-watch/summary.json").get("status") != "complete" or (production and not persisted):
            lines += ["", "**Refresh intent remains outstanding.** Retry the price-refresh mode."]
    lines += [""]
    elapsed = None
    try:
        import time
        elapsed = max(0, round(time.time() - int(os.environ["BUDGET_START"])))
    except (KeyError, ValueError):
        pass
    lines += ["### Build context", "", *table(
        ("Mode / trigger", f"{md(labels.get(mode, mode))} · {trigger()}"),
        ("Branch / source", f"{md(os.environ.get('BUILD_BRANCH'))} · {commit(meta.get('pipeline_commit') or head())}"),
        ("Trigger commit", commit(meta.get("trigger_sha") or os.environ.get("GITHUB_SHA"))),
        ("Production data snapshot", commit(meta.get("data_commit"))),
        ("Raw input", "Not used in HTML-only mode" if mode == "html_only" else file_link(meta.get("data_commit"), "boosteroid-catalogue.csv", meta.get("input_filename") or "Raw input", directory="data/input")),
        ("Raw SHA-256", "Not applicable" if mode == "html_only" else f"`{md(meta.get('input_sha256'))}`"),
        ("Run / budget", f"Attempt {md(os.environ.get('GITHUB_RUN_ATTEMPT'))} · {number(elapsed)} s / {md(os.environ.get('MAX_MINUTES'))} min"),
        ("Source rows / unique IDs", "Existing curated inputs" if mode == "html_only" else f"{number(meta.get('rows'))} / {number(meta.get('unique_ids'))}"),
    )]
    lines += ["", "### Steam cache and collection", ""]
    if mode == "html_only":
        lines += ["HTML-only mode: no Steam collection requested."]
    else:
        total, hits = selected.get("selected_appids"), selected.get("cached_selected_appids")
        hit_rate = f"{100 * hits / total:.1f}%" if isinstance(total, int) and total > 0 and isinstance(hits, int) else "Unavailable"
        lines += table(
            ("Cache origin", md(cache.get("origin")) + (f" · fallback: {md(cache['fallback'])}" if cache.get("fallback") else "")),
            ("Previous PR cache", f"[Source run]({ROOT}/actions/runs/{cache['previous_run']})" if str(cache.get("previous_run", "")).isdigit() else "Not restored"),
            ("Seed inventory", f"{number(cache.get('appdetails_entries'))} appdetails · {number(cache.get('tag_entries'))} tag entries"),
            ("Selected Steam App IDs", number(total)),
            ("Already cached / coverage", f"{number(hits)} / {hit_rate}"),
            ("Uncached selected IDs", number(total - hits) if isinstance(total, int) and isinstance(hits, int) else "Unavailable"),
            ("Successful / unavailable responses", f"{number(scan.get('success'))} / {number(record_count(scan.get('api_success_false')))}"),
            ("Request errors / rows without App IDs", f"{number(record_count(scan.get('request_errors')))} / {number(record_count(scan.get('missing_appids')))}"),
            ("Collector duration", f"{number(scan.get('elapsed_seconds'))} s"),
            ("Cache persistence", f"Main: {state('persist')} · partial: {state('partial')}" if production else f"PR artifact: {state('cache_upload')} · {artifact('cache_upload', 'Cache bundle (1 day)')}"),
        )
    lines += ["", "### Catalogue changes", "",
              "Compared with the exact curated baseline by Boosteroid ID; row order and collected_at are excluded.", "",
              "| Change | All platforms | Steam only |", "| --- | ---: | ---: |"]
    for key, label in (("previous", "Previous entries"), ("current", "Current entries"), ("added", "New"),
                       ("updated", "Updated"), ("removed", "Removed"), ("unchanged", "Unchanged"), ("net", "Net change")):
        def cell(delta, snapshot):
            value = delta.get(key) if delta is not None else len(snapshot["records"]) if key == "current" and snapshot is not None else None
            return f"{value:+,}" if key == "net" and isinstance(value, int) else number(value)
        lines.append(f"| {label} | {cell(full_delta, full)} | {cell(steam_delta, steam)} |")
    if full_delta is None or steam_delta is None:
        lines += ["", "A comparable validated baseline or current export is unavailable for one or both datasets."]
    if any(delta and delta["schema_changed"] for delta in (full_delta, steam_delta)):
        lines += ["", "Curated schema changed; absent fields compare as empty values."]
    lines += ["", "### Catalogue output and viewer metrics", ""]
    lines += table(
        ("Curated baseline", md(cache.get("curated_baseline")) + " · " + commit(cache.get("curated_baseline_source"))),
        ("Baseline build", f"[Source run]({ROOT}/actions/runs/{cache['curated_baseline_run']})" if str(cache.get("curated_baseline_run", "")).isdigit() else "Not recorded"),
        ("All-platform / Steam rows", f"{number(len(full['records']) if full is not None else None)} / {number(len(steam['records']) if steam is not None else None)}"),
        ("Rows with Steam tags", number(sum(bool(row["steam_tags"]) for row in full["records"].values()) if full is not None else None)),
        ("Curated columns", number(len(full["fields"]) if full is not None else None)),
        ("Multi-store groups / grouped rows", f"{number(metrics.get('multi_store_groups'))} / {number(metrics.get('grouped_rows'))}"),
        ("HTML / compact JSON", f"{size(metrics.get('html_bytes'))} / {size(metrics.get('compact_json_bytes'))}"),
        ("JSON reduction vs legacy", f"{number(metrics.get('json_reduction_percent'))}%" if metrics.get("json_reduction_percent") is not None else "Unavailable"),
        ("Price history", f"{number(metrics.get('steam_price_history_apps'))} App IDs · {size(metrics.get('steam_price_history_bytes'))}"),
        ("HTML generation time", f"{number(metrics.get('generation_seconds'))} s"),
        ("Validation", "Generator tests, deterministic HTML/JSON, grouped viewer and publication safety passed" if successful else "Not fully validated"),
    )
    lines += ["", "### Persistence and downloads", "", *table(
        ("Production Git persistence", f"{state('persist')} · {commit(output('persist', 'commit'))}" if production else "Not requested"),
        ("Private output result", private_result),
        ("Partial cache persistence", state("partial") if production and mode != "html_only" else "Not applicable"),
        ("Validated bundle", artifact("upload", "HTML, JSON, both CSVs and provenance")),
        ("HTML", file_link(output("persist", "commit"), "boosteroid-catalogue.html", "Committed HTML") if production and persisted else artifact("raw_html", "Download HTML") if not production else "Not confirmed"),
        ("All-platform CSV", file_link(output("persist", "commit"), full_name, "Committed CSV") if production and persisted else artifact("raw_csv", "Download CSV") if not production else "Not confirmed"),
        ("Steam CSV", file_link(output("persist", "commit"), steam_name, "Committed Steam CSV") if production and persisted else artifact("raw_steam", "Download Steam CSV") if not production else "Not confirmed"),
        ("JSON", file_link(output("persist", "commit"), "boosteroid-catalogue.json", "Committed JSON") if production and persisted else artifact("raw_json", "Download JSON") if not production else "Not confirmed"),
        ("Retention", "30 days (bundle)" if production else "7 days (HTML); 1 day (other preview artifacts)"),
        ("Next step", "Independent public publisher" if status == "succeeded" and persisted and outcome("upload") == "success" else "Trusted private preview writer" if pr.isdecimal() and int(pr) and status == "succeeded" else "No eligible publication"),
    )]
    lines += price_schedule(production, persisted, mode, cache)
    return lines


def preview():
    """Report the actual trusted PR persistence result separately from the build."""
    event = info(os.environ.get("GITHUB_EVENT_PATH", "")).get("workflow_run", {})
    meta = info("snapshot/run-provenance.json")
    run_id = event.get("id")
    pr = output("preview", "pr")
    sha = output("preview", "commit")
    decision = output("preview", "decision")
    saved = decision == "committed"
    link = f"[Browse committed test outputs]({ROOT}/tree/{sha}/data/output-test)" if isinstance(sha, str) and re.fullmatch(r"[a-f0-9]{40}", sha) else "Not confirmed"
    return [f"## Private PR output persistence — {md(job_status())}", "",
            "No public deployment is performed by this job.", "",
            *table(("Source build", f"[Run {run_id}]({ROOT}/actions/runs/{run_id})" if isinstance(run_id, int) else "Unavailable"),
                   ("PR / branch", f"#{md(pr)} · {md(event.get('head_branch'))}"),
                   ("Tested source", commit(event.get("head_sha"))),
                   ("Source rows", number(meta.get("rows"))),
                   ("Test-output commit", commit(sha)),
                   ("Output snapshot", link),
                   ("Disposition", "Archived; status update " + state("preview").lower() if saved else md(output("preview", "reason") or "No successful output commit confirmed")),
                   ("Public Pages", "Not requested")),
            "", failure("Trusted PR output persistence") if outcome("preview") == "failure" else ""]


def main():
    render = {"enrich": enrich, "pages": pages, "extension": extension, "checks": checks,
              "html-build": html_build, "steam-prices": steam_prices, "build": build, "preview": preview, "routing": routing, "guard": guard}
    lines = render[sys.argv[1]]()
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")
    # Mirror the exact bounded Markdown to the log for review without relying
    # on the summary step exit status. Prefix lines to avoid workflow commands.
    print("::group::Rendered job summary")
    for line in lines:
        print("[summary] " + line)
    print("::endgroup::")


if __name__ == "__main__":
    main()
