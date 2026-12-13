# M675–M684 — EOWR analyzer review, integrity-sweep coverage and export, citation v2 audit, KA evidence quality, cross-module provenance, end-to-end journey

Date (UTC, sandbox clock): 2026-11-29. Base: `3ab60a4`. Synthetic data only.
Label: PARTIAL — UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED.

## 1. M675 — EOWR consistency analyzer review (`core/eowr_consistency.py`, M551 v1)

I read all eight rules (R1–R8) and probed them with synthetic inputs. The scope of the rule set is unchanged.

| ID | Defect (reproduced) | Correction | Regression test |
|---|---|---|---|
| **E-1** | R3 summed signed durations. A time log of 28 h plus a row of −5 h read **CONSISTENT**, and a negative duration was never reported unless R4 had from/to times. | A negative stored duration is now a listed contradiction. The 24 h check sums only the non-negative rows, so a negative row cannot hide an over-long day. | `test_e1_*` (2), mutants E1-* |
| **E-2** | R1, R2, R6 and R8 read a failed or absent source (`daily_reports` / `surveys` is `None`, or `source_query_status` = query-failed) as **INSUFFICIENT_DATA**, which contradicts the module contract (*query failed → NOT_ASSESSED*). | These rules now return NOT_ASSESSED, like R3–R5 and R7. The EOWR collector loads these two tables unguarded (a failure there fails the whole report), so this hardens direct callers of `analyze`. | `test_e2_*`, mutants E2-* |

Reviewed and kept as they are (documented limitations, not defects):
* R4 treats `from == to` as a 24 h interval (the 00:00–00:00 whole-day row). A zero-length row with equal times is therefore listed for review.
* R5 reports a summary NPT of `None` with complete rows as INCONSISTENT, because the summary should be known.
* R8 compares only the deepest station with the deepest daily depth.

## 2. M676–M678 — integrity-sweep coverage and manual export (finding F-2)

**F-2 (from the M602–M607 forensic audit):** the M571 sweep checked at most `DEFAULT_LIMIT = 500` records, newest
first, and said only "TRUNCATED: n of N". The OLDEST records were never re-checked, the UI offered no way to reach
them, and there was no per-source coverage and no export.

Correction (`core/integrity_sweep.py`; `SWEEP_VERSION` unchanged, the report gains fields):
* `sweep(..., offset=)` re-checks any page. Every report carries `offset`, `unchecked_newer`, `unchecked_older` and
  `coverage` (per history source: records of the well / re-checked). The source names come from the history
  adapters themselves, so they cannot drift.
* `sweep_all(db, well, page=500, max_records=100000)` pages through the **whole** history (pages neither overlap
  nor skip; tested against the single-call result and its rows SHA-256). Cancelling is honoured. If the record
  count changed while it ran, the report says **CHANGED_DURING_SWEEP** (coverage is not guaranteed). If the
  `max_records` cap is reached, the unchecked older records are stated.
* `coverage_statement(report)` is plain text, e.g. *"COVERAGE: records 2-3 of 5 (newest first) re-checked;
  1 NEWER record(s) NOT CHECKED; 2 OLDER record(s) NOT CHECKED."* or *"…; every record of the well was
  re-checked."* It appears in the HTML report, the status line and both exports.
* **The 500 cap still exists**, as the page size of `sweep`. The history-tab button now runs `sweep_all`, so the UI
  re-checks every record (up to `max_records` = 100 000, which is stated if reached).
* Manual export: `export_csv` writes the coverage statement first (line 5), then the summary, then the note
  *"Read-only re-check: nothing was stored, repaired or approved"*, the per-source totals and every row.
  `export_html` writes the escaped HTML report.
* UI (`tabs/calculation_history_tab.py`): an **"Export sweep…"** button (`historySweepExport`), placed next to the
  sweep button on the lineage row. It is disabled until a sweep has run and reset when the well changes, so the
  sweep of the previous well is never exported for another well. The M352 large-font width of the panel is
  unchanged (2076 px; the budget was not raised).

## 3. M679 — citation v2 audit

* The Knowledge Assistant **still writes v1 records** (`cr.build_record`), by the scope decision. v2 is produced
  only by the Documents-tab upgrade. A test pins both facts.
* Verification path reviewed: `citation_problem` → `integrity_problem` → `verify_record` → `content_check` →
  identity check. `Document.sha256` is `NOT NULL` and unique, so a recorded hash always has something to be
  compared with.
* **C-1 (gap):** `upgrade` records the library document hash *only* for VERIFIED_EXACT, but `integrity_problem`
  accepted a NOT_VERIFIED entry that carries a hash. Because `passage_id` can be recomputed, such an edited entry
  passed. It is now refused as UNREADABLE. This is consistency only: records are **not signed** (P16), so v2
  detects accidental or naive edits, not a deliberate forgery.

## 4. M680 — Knowledge Assistant evidence quality (`core/knowledge_evidence_quality.py`, new)

The panel already showed each passage's review status, OCR and coverage, but nothing said how weak the evidence of
the answer is **as a whole**. The new module is deterministic and read-only, and lists countable facts:

* per passage: `OCR_TEXT`, `UNREVIEWED_EXTRACT`, `EDITED_TEXT`, `INSTRUCTION_LIKE`, `PARTIAL_TERM_MATCH`
  (coverage < 0.5, a **display threshold of this summary, not a validated cut-off**) and `IN_CONFLICT`;
* per answer: `NO_EVIDENCE`, `SINGLE_DOCUMENT`, `ALL_OCR`, `NONE_REVIEWED` and `CONFLICTS`;
* `level`:
  * `NO_EVIDENCE`;
  * `WEAK`: any answer flag except CONFLICTS, or every passage flagged;
  * `MIXED`;
  * `NO_FLAG_RAISED`: none of the checks fired. This is **not** a correctness claim, and the text always ends
    with *"Evidence-quality flags describe the sources; they do not verify the answer."*

The panel diagnostics now show an escaped **"Evidence quality"** row. Answers, ranking and evidence are unchanged.
The knowledge panel width stays 1275 px (absolute Windows limit 1300).

## 5. M681 — cross-module provenance

`core/report_provenance.build` lists survey, architecture and directional-plan revisions. It now also lists the
**W14 v2 operational programs** of the well, for `plan` and `eowr` reports:
* head revision, status and content SHA-256;
* the last Approved revision, labelled *"workflow state, not a signature"*, or *"SUPERSEDED by later content"*,
  or *"never approved"*;
* "none recorded" when the well has none.

The output is escaped in the HTML block, isolated per well, and nothing is written.

## 6. M682–M684 — tests and end-to-end synthetic journey

* `tests/test_m675_eowr_sweep_citation_provenance.py`: 16 tests (E-1, E-2, sweep paging, cap, cancel and change
  detection, exports and escaping, the history tab, C-1, the v1 writer pin, KA levels, conflict marking,
  diagnostics escaping, provenance with approved and superseded programs, no writes).
* `tests/test_m684_cross_module_journey.py`, the real MainWindow journey:
  1. a calculation case is saved;
  2. a W14 v2 program referencing it (readiness clean) is reviewed and approved by two other named users;
  3. a negative-duration time log is stored;
  4. the W11 EOWR export lists the E-1 contradiction **and** names the approved program in its provenance;
  5. the Calc History tab re-checks every record (the coverage statement says so) and exports the sweep CSV;
  6. the stored rows are unchanged (reported, never repaired).

## 7. Verification

The commit message and the M700 report record the exact counts.
* Mutation (`tools/quality/mutation_m601_m700.py`): 15 new mutants (E1-*, E2-*, SW-*, C1-*, KA-*, PV-*). The first
  `--only` run had **one survivor** (`KA-all-flagged-not-weak`: no test had all passages flagged with no
  answer-level flag). I added a test and did not weaken the mutant. **Full run: 65/65 killed, complete=True**
  (50 earlier + 15 new), in `docs/mission-reports/m601-m700-evidence/m684_mutation_m601_m700.txt`.
* An old-anchor regression was caught by `test_m473_mutation_anchor_integrity`. My first sweep edit rewrote the
  line `"truncated": total > len(entries),`, which is the M521–M600 anchor `IS-truncation-hidden`. The line was
  restored verbatim (meaning unchanged: more records exist than this page loaded; cancel is reported separately).
  After the restore: anchor test PASS; `IS-truncation-hidden` and `IS-cancel-ignored` killed (2/2); the four
  SW-* mutants were re-run and killed (4/4). The 65/65 full run predates this one-line restore.
* Gates:
  * existing tests of every changed module: `integrity_sweep`, `eowr_consistency`, `citation_*`,
    `report_provenance`, the knowledge assistant and the calculation-history tab;
  * inventories `--check`, privacy and the exception-scan ceiling;
  * the M352 guard.

## 8. Limits / not done

* The sweep remains a re-check against the **current** code. It never repairs, and MATCH means "reproduced", not
  "correct".
* The KA evidence-quality flags are descriptive. There is no semantic verification, and the coverage threshold is
  not validated.
* Citation v2 is unsigned (P16). The Knowledge Assistant writes v1.
* EOWR analyzer: SCREENING data-quality aid; not a signed or approved report.
* Linux offscreen Qt only; no Windows or desktop acceptance.
