# M571–M575 — integrity: well integrity sweep, catalogue/replay, isolation and security re-checks

## M571 — service `core/integrity_sweep.py` (`M571 well integrity sweep v1`)

The sweep re-checks every stored history record of **one** well with the current methods. Its source is
`calculation_history.load_history` with the well filter, then `recalculate_entry` for each record. Covered record
types: calculation cases with replay adapters, engine snapshots, survey revisions, architecture revisions,
trajectory comparisons and directional plans.

Read-only: nothing is stored, repaired or re-labelled (the tests compare a full database dump before and after).
The verdicts are those of `recalculate_entry`; the sweep invents none. A capped sweep is reported as TRUNCATED and
a cancel as CANCELLED. The report carries the version, well, UTC time and a SHA-256 of the canonical rows, and its
HTML escapes stored text.

UI: Calculation history tab → **Re-check all records of this well**. The button is enabled only with a selected
well. It shows the report in the detail pane and the summary line in the status.

## M572 — cross-hydraulics

M538 (exact concentric HB, laminar) against M416 (slot approximation, κ ≥ 0.3) is checked in
`tests/test_m538_hb_annulus_exact.py::test_agrees_with_m416_slot_in_its_narrow_laminar_range_and_m416_is_unchanged`.
The gap shrinks as κ → 1 (−1.09 % / −0.257 % / −0.0153 % at κ 0.3 / 0.6 / 0.9), and the Newtonian limit
reproduces Lamb's solution. No hydraulic method was changed in M571–M575.

## M573 — well isolation and replay

- Any record whose well differs is refused as ISOLATION_BREACH and never counted. A test injects a loader that
  ignores the filter.
- The M538 and M475 cases and a survey revision replay as MATCH.
- A tampered stored gradient is reported for attention and left as stored.
- The catalogue has 68 entries; `OWNER_APPROVALS` is empty and every entry is NOT APPROVED.

## M574 — security

- The WITSML pilot password field is masked and never saved. The no-secret checks cover the revision, the preview,
  logs and a database dump (M566 / M570).
- The new dialogs render summaries as plain text.
- The sweep HTML is escaped (mutant IS-html-unescaped killed).
- The citation v2 reader refuses symlinks and tampering (M546).

## M575 — evidence

- `tests/test_m571_integrity_sweep.py`: 7 tests, including the History tab button.
- Mutants IS-*: 6/6 killed.


## M603 note — which records a capped sweep skips

`calculation_history.load_history` returns records **newest first**. With the default cap of 500, a well with more
records is reported as TRUNCATED (`checked` of `total`), and the **oldest** records beyond the cap are the ones not
re-checked. The sweep never presents a truncated or cancelled run as complete.
