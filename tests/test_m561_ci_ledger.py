"""M561/M564: CI ledger classification (offline fixtures, no network). A cancel or timeout is never a pass."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "quality"))

import m561_ci_ledger as led  # noqa: E402


def _job(name, conclusion, minutes, notes=(), status="completed", start="2026-11-20T10:00:00Z"):
    end_min = int(minutes)
    end = f"2026-11-20T{10 + end_min // 60:02d}:{end_min % 60:02d}:00Z"
    return {"name": name, "status": status, "conclusion": conclusion, "startedAt": start,
            "completedAt": end if status == "completed" else None, "notes": list(notes),
            "annotations": [n["message"] for n in notes]}


def _run(rid, created, jobs, branch="b"):
    return {"databaseId": rid, "workflowName": "Source release gate", "headBranch": branch, "headSha": f"{rid:07d}",
            "status": "completed", "createdAt": created, "jobs": jobs}


FAIL = {"title": "pytest failure", "message": "tests.test_m129_surveys_anticollision::test_w13 - AssertionError: x"}
OTHER = {"title": "pytest failure", "message": "tests.test_m412::test_table - AssertionError: test_m129 in text"}
TIMEOUT = {"title": "", "message": "The job has exceeded the maximum execution time of 1h0m0s"}


def test_evidence_kinds_are_never_conflated():
    runs = [
        _run(1, "2026-11-20T09:00:00Z", [_job("source (3.11)", "success", 40), _job("source (3.12)", "failure", 50,
                                                                                    [FAIL])]),
        _run(2, "2026-11-21T09:00:00Z", [_job("source (3.11)", "failure", 45, [OTHER]),
                                         _job("source (3.12)", "cancelled", 60, [TIMEOUT])]),
        _run(3, "2026-11-22T09:00:00Z", [_job("source (3.11)", "success", 41), _job("source (3.12)", "success", 55)]),
        _run(4, "2026-11-23T09:00:00Z", [_job("source (3.11)", None, 5, status="in_progress")]),
    ]
    r = led.report(runs, "test_m129")
    ev = [(row["run"], row["job"], row["evidence"]) for row in r["rows"]]
    assert ev == [(1, "source (3.11)", led.PASSED), (1, "source (3.12)", led.RECURRENCE),
                  (2, "source (3.11)", led.OTHER),            # pattern only in the message text, not the node id
                  (2, "source (3.12)", led.NOT_RUN),          # a timeout is no evidence that the test passed
                  (3, "source (3.11)", led.PASSED), (3, "source (3.12)", led.PASSED),
                  (4, "source (3.11)", led.PENDING)]
    assert r["last_recurrence"] == "2026-11-20T09:00:00Z"
    assert r["passed_legs_since_last_recurrence"] == 2 and r["all_legs_passed_runs_since_last_recurrence"] == 1
    assert r["closure"].startswith("OPEN")


def test_duration_statistics_count_only_success_and_report_timeouts_apart():
    runs = [_run(i, f"2026-11-2{i}T09:00:00Z", [_job("source (3.12)", "success", m)])
            for i, m in enumerate([50, 52, 54, 56, 58], start=1)]
    runs.append(_run(9, "2026-11-29T09:00:00Z", [_job("source (3.12)", "cancelled", 60, [TIMEOUT])]))
    d = led.report(runs, "test_m129")["durations"]["source (3.12)"]
    assert d == {"success_jobs": 5, "timeouts": 1, "median_min": 54.0, "p90_min": 58.0, "max_min": 58.0,
                 "headroom_of_max_pct": 3.3}


def test_superseded_cancel_is_not_a_timeout_or_a_pass():
    runs = [_run(1, "2026-11-20T09:00:00Z", [_job("source (3.11)", "cancelled", 10)]),
            _run(2, "2026-11-20T09:05:00Z", [_job("source (3.11)", "success", 40)])]
    rows = led.report(runs, "test_m129")["rows"]
    assert rows[0]["state"] == "SUPERSEDED" and rows[0]["evidence"] == led.NOT_RUN
