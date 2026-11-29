# M576–M580 — governance: E1c / E11 / E12 packages, P1–P19 matrix, owner portfolio

Product label: **PARTIAL — UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED.** Nothing in M521–M600 approves,
signs or field-accepts anything. `OWNER_APPROVALS` is unchanged (empty).

## M576–M578 — E1c / E11 / E12 (packages only, no behaviour change)

| Package | State | Change in M521–M600 | Still needed from the owner |
|---|---|---|---|
| E1c HB rheology fit | DISABLED | none | P12 approval of the fit method, acceptance data, choice of the fitting rule (M483) |
| E11 `BL-SS-CONSOLIDATE` (two surge methods) | OPEN | M528 confirmed that the open-ended surge (M479) is BLOCKED by sources, so consolidation has no third method to absorb | the product choice between the legacy W13 screening and M420 (M484) |
| E12 `BL-BIT-DEFAULTS` | OPEN | none. The M556 drill-off diagnostics change wording only and touch no bit-performance default | option (a), (b) or (c) of M485; for (b), the migration rule |

## M579 — P1–P19 matrix (state at M600)

| # | Decision | State | Current behaviour (unchanged) |
|---|---|---|---|
| P1 | PyMuPDF (AGPL) | OPEN | pinned as before |
| P2 | PySide6 | OPEN | 6.8.1.1 pinned; lock and packaging unchanged |
| P3 | pwptemp / torque_drag (LGPL) | OPEN | not adopted; own Johancsik T&D |
| P4 | MinerU | OPEN | not adopted |
| P5 | OCR engines | OPEN | not adopted |
| P6 | qtribbon | OPEN | not adopted |
| P7 | AI / GPU / model weights | OPEN | local assistant only, as before |
| P8 | 7.48 vs 7.48052 | OPEN | current behaviour kept |
| P9 | currency | OPEN | unchanged |
| P10 | datum / CRS | OPEN | no conversion or inference (WITSML pilot included) |
| P11 | kill sheet | OPEN | TRAINING AID |
| P12 | method approvals | OPEN | 68 entries, 0 approved |
| P13 | encryption at rest | OPEN | none claimed |
| P14 | Windows ACL | OPEN | unchanged |
| P15 | idle lock | OPEN | unchanged |
| P16 | signing | OPEN | UNSIGNED |
| P17 | Windows / field acceptance | OPEN | NOT RUN; automated Windows CI is not desktop acceptance |
| P18 | tubular reference data | OPEN | no rating table shipped |
| P19 | ISCWSA | OPEN | no separation factor |

## M580 — owner decision portfolio (new or changed items, M521–M600)

| Item | Decision needed | Evidence |
|---|---|---|
| D88 | split / rebalance the matrix, raise the limit, or make the restore drain timeout injectable in tests | `m561_m565_reliability_ledger.md`: 6/28 timeouts on 3.12 since 2026-11-15 |
| BL-M408 | set N and close against the ledger, or keep open | `m561_ci_ledger_all.json` |
| M538 | P12 review of `m538.hb_annulus_exact` | spec M536–M540, benchmark 14/14 |
| M479 / M480–M481 | licensed primary sources (He 2016 full text, Krishna's full equations with verification) | `docs/engineering/sources/M528*`, `M529*` |
| M482 Erge | access to the primary paper for the line-by-line check | `M526_M527*`, `test_m541_erge_record.py` |
| WITSML pilot | a trial against a real store with owner credentials; the Energistics licence review | `M566_M570_WITSML_READ_ONLY_PILOT.md` |
| Citation v2 adoption | whether the Knowledge Assistant should write v2 (it still writes v1; v1 stays readable) | `M546_M550_CITATION_RECORD_V2.md` |
| Drill-off downhole data | a licensed downhole-WOB data set | `M556_M560_DRILLOFF_AUDIT_DIAGNOSTICS_DOSSIER.md` (M558) |
