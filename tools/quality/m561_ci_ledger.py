#!/usr/bin/env python3
"""M561/M564: reproducible CI ledger: per-test recurrence evidence (M129 / BL-M408) and per-leg durations (D88).

Collects Source release gate runs from the GitHub REST API (``gh api``; job logs are not needed: failing pytest node
ids are published as "pytest failure" check-run annotations) and classifies every job with the M377 rules of
``ci_run_states.classify_job`` (SUCCESS / IN_PROGRESS / SUPERSEDED / TIMEOUT / FAILURE; a cancel is never a pass).

Per test pattern (default ``test_m129``), each completed job is evidence of exactly one kind:

    PASSED       job SUCCESS: the whole collected suite passed, the pattern included
    RECURRENCE   a "pytest failure" annotation names the pattern
    OTHER        FAILURE whose annotations name other tests only (the pattern passed or was not reached: unknown)
    NOT_RUN      TIMEOUT / SUPERSEDED / FAILURE without pytest annotations (no evidence either way)

The closure criterion of BL-M408 is the owner's ("N clean CI runs"); this tool reports the number of consecutive
PASSED legs and runs since the last RECURRENCE and never closes the item itself.

Durations (D88): for each leg (job name) median / p90 / max duration of SUCCESS jobs and the headroom of the max
to the job's ``timeout-minutes``; TIMEOUT jobs are counted separately (TIMEOUT is never SUCCESS).

Usage::

    python tools/quality/m561_ci_ledger.py collect --max-runs 200 --out ledger_raw.json
    python tools/quality/m561_ci_ledger.py report ledger_raw.json [--pattern test_m129] [--since ISO] [--json OUT]
"""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ci_run_states as crs  # noqa: E402

REPO = "asgareyvazi/Drill-master"
WORKFLOW_FILE = "ci.yml"
TIMEOUT_MINUTES = 60.0
PASSED, RECURRENCE, OTHER, NOT_RUN, PENDING = "PASSED", "RECURRENCE", "OTHER", "NOT_RUN", "PENDING"
FAILURE_TITLE = "pytest failure"


def _api(path: str) -> Any:
    out = subprocess.run(["gh", "api", path], capture_output=True, text=True, check=True, timeout=90)
    return json.loads(out.stdout)


def collect(max_runs: int, repo: str = REPO) -> List[Dict[str, Any]]:
    runs: List[Dict[str, Any]] = []
    page = 1
    while len(runs) < max_runs:
        batch = _api(f"repos/{repo}/actions/workflows/{WORKFLOW_FILE}/runs?per_page=100&page={page}")
        items = batch.get("workflow_runs") or []
        if not items:
            break
        for run in items[: max_runs - len(runs)]:
            jobs = []
            for job in _api(f"repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100").get("jobs", []):
                notes = []
                if job.get("status") == "completed" and job.get("conclusion") != "success":
                    notes = [{"title": n.get("title") or "", "message": (n.get("message") or "")[:600]}
                             for n in _api(f"repos/{repo}/check-runs/{job['id']}/annotations")]
                jobs.append({"id": job.get("id"), "name": job.get("name"), "status": job.get("status"),
                             "conclusion": job.get("conclusion"), "startedAt": job.get("started_at"),
                             "completedAt": job.get("completed_at"), "notes": notes,
                             "annotations": [n["message"] for n in notes]})
            runs.append({"databaseId": run.get("id"), "workflowName": run.get("name"),
                         "headBranch": run.get("head_branch"), "headSha": run.get("head_sha"),
                         "status": run.get("status"), "conclusion": run.get("conclusion"),
                         "createdAt": run.get("created_at"), "attempt": run.get("run_attempt"), "jobs": jobs})
        page += 1
    return runs


def evidence(job_state: str, notes: Sequence[Mapping[str, str]], pattern: str) -> str:
    if job_state == crs.IN_PROGRESS:
        return PENDING
    if job_state == crs.SUCCESS:
        return PASSED
    failures = [n.get("message", "") for n in notes if n.get("title") == FAILURE_TITLE]
    if any(pattern in m.split(" - ", 1)[0] for m in failures):
        return RECURRENCE
    if job_state == crs.FAILURE and failures:
        return OTHER
    return NOT_RUN


def report(runs: Sequence[Mapping[str, Any]], pattern: str, timeout_minutes: float = TIMEOUT_MINUTES
           ) -> Dict[str, Any]:
    ordered = sorted(runs, key=lambda r: (r.get("createdAt") or "", r.get("databaseId") or 0))
    rows = []
    for run in ordered:
        sup = crs.superseded_time(run, ordered)
        for job in run.get("jobs") or []:
            c = crs.classify_job(job, timeout_minutes=timeout_minutes, superseded_at=sup)
            rows.append({"run": run.get("databaseId"), "sha": (run.get("headSha") or "")[:7],
                         "branch": run.get("headBranch"), "created": run.get("createdAt"), "job": job.get("name"),
                         "state": c["state"], "duration_s": c["duration_s"],
                         "evidence": evidence(c["state"], job.get("notes") or [], pattern),
                         "failed_tests": [n["message"].split(" - ", 1)[0] for n in job.get("notes") or []
                                          if n.get("title") == FAILURE_TITLE]})
    counts: Dict[str, int] = {}
    for r in rows:
        counts[r["evidence"]] = counts.get(r["evidence"], 0) + 1
    recurrences = [r for r in rows if r["evidence"] == RECURRENCE]
    last = recurrences[-1]["created"] if recurrences else None
    after = [r for r in rows if last is None or (r["created"] or "") > last]
    legs_since = sum(1 for r in after if r["evidence"] == PASSED)
    by_run: Dict[Any, List[str]] = {}
    for r in after:
        by_run.setdefault(r["run"], []).append(r["evidence"])
    clean_runs = sum(1 for ev in by_run.values() if ev and all(e == PASSED for e in ev))
    durations: Dict[str, Dict[str, Any]] = {}
    for name in sorted({r["job"] for r in rows if r["job"]}):
        ok = sorted(r["duration_s"] / 60 for r in rows if r["job"] == name and r["state"] == crs.SUCCESS
                    and r["duration_s"] is not None)
        timeouts = sum(1 for r in rows if r["job"] == name and r["state"] == crs.TIMEOUT)
        entry: Dict[str, Any] = {"success_jobs": len(ok), "timeouts": timeouts}
        if ok:
            p90 = ok[min(len(ok) - 1, int(round(0.9 * (len(ok) - 1))))]
            entry.update({"median_min": round(statistics.median(ok), 2), "p90_min": round(p90, 2),
                          "max_min": round(ok[-1], 2),
                          "headroom_of_max_pct": round(100 * (timeout_minutes - ok[-1]) / timeout_minutes, 1)})
        durations[name] = entry
    return {"pattern": pattern, "runs": len(ordered), "jobs": len(rows), "evidence_counts": counts,
            "recurrences": [{k: r[k] for k in ("run", "sha", "job", "created", "failed_tests")} for r in recurrences],
            "last_recurrence": last, "passed_legs_since_last_recurrence": legs_since,
            "all_legs_passed_runs_since_last_recurrence": clean_runs,
            "closure": "OPEN - closing BL-M408 is the owner's decision (criterion: N clean CI runs); not closed here",
            "durations": durations, "timeout_minutes": timeout_minutes, "rows": rows}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--max-runs", type=int, default=200)
    c.add_argument("--out", type=Path, required=True)
    r = sub.add_parser("report")
    r.add_argument("raw", type=Path)
    r.add_argument("--pattern", default="test_m129")
    r.add_argument("--json", type=Path)
    r.add_argument("--since", default="", help="only runs created at or after this ISO time (e.g. 2026-11-01)")
    args = parser.parse_args(argv)
    if args.cmd == "collect":
        args.out.write_text(json.dumps(collect(args.max_runs), indent=1, sort_keys=True) + "\n", encoding="utf-8")
        return 0
    runs = [run for run in json.loads(args.raw.read_text(encoding="utf-8"))
            if (run.get("createdAt") or "") >= args.since]
    result = report(runs, args.pattern)
    result["since"] = args.since or None
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=2, sort_keys=True))
    if args.json:
        args.json.write_text(json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
