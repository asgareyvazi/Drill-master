# DrillMaster engineering roadmap after M600

**PARTIAL — UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED.**

- Written against the M521–M600 code.
- Supersedes `DRILLMASTER_ENGINEERING_ROADMAP_M520.md` for ordering. That file is kept unchanged as the M520 record.
- Capability states: `DRILLMASTER_COMPLETE_ENGINEERING_CAPABILITY_CATALOGUE_M600.md`.
- Backlog and phase status: `M521_M600_CANONICAL_BACKLOG.md`.
- Evidence: `docs/mission-reports/M521_M600_INTEGRATED_ENGINEERING_DELIVERY_REPORT.md`.
- No item here approves an owner decision (P1–P19) or adopts external code or data.

## 0. What M521–M600 closed from the M520 roadmap

| M520 item | Outcome |
|---|---|
| E1b exact HB annulus for κ < 0.3 | **Done** as `m538.hb_annulus_exact` (concentric, laminar, all κ). Benchmark 14/14; agrees with M416 for κ ≥ 0.3. |
| E1b eccentricity, pipe rotation | **Still BLOCKED** (M529: no usable primary source with rights). |
| E8b open-ended surge | **Still BLOCKED** (M528: no primary-source validation). |
| E-ERGE | **Still NOT VERIFIED.** No access to the primary paper (M526–M527); the record is pinned by `test_m541`. |
| U4 citation v2 | **Done** (M546–M550). The passage SHA-256 is copied only on EXACT verification. The assistant still writes v1 (owner item). |
| U5 EOWR consistency | **Done** (M551–M555). Read-only rules R1–R8; nothing is inferred. |
| E6 drill-off audit | **Done** (M556–M560). No defect found in M475; diagnostics and wording added. |
| R2 D88 / R3 BL-M408 | **Measured** (M561–M565): a CI ledger over 374 runs. BL-M408: 0 recurrences. D88: 3.12 6 of 28 timeouts since 2026-11-15. Both stay owner decisions. |
| N-WITSML | **Read-only trajectory pilot** (M566–M570) against a synthetic mock store only. |
| Integrity | **M571 per-well integrity sweep** (read-only, well-isolated) in the Calculation history tab. |

## 1. Reliability

| # | Item | State after M600 | Exit criterion |
|---|---|---|---|
| R1 | PySide6 pin | **BLOCKED BY OWNER DECISION**, 6.8.1.1. | Owner approval, then the M378 checklist. |
| R2 | D88 3.12 coverage leg against the 60 min limit | **Active risk; BLOCKED BY OWNER DECISION.** Median 53.9 min, p90 56.6 min since 2026-11-15. | Owner picks a matrix split, a limit change or a test-only timeout injection. |
| R3 | `BL-M408` | OPEN; 0 recurrences in the ledger. | Owner sets N and closes against the ledger. |
| R4 | Mutation catalogue | `mutation_m521_m600.py` holds 72 mutants (all KILLED). `test_m473` now pins the anchors of six tools. | Keep a mutant for every new invariant. |

## 2. Engineering (ordered)

| # | Item | Notes | Gate |
|---|---|---|---|
| E1b | HB annulus: eccentricity, pipe rotation, turbulent HB | M529 source audit: blocked. | validation sources with rights |
| E8b | Open-ended surge flow split | M528 source audit: blocked. | validation source |
| E8c | Transient surge | Not started. | method + data |
| E-ERGE | Erge 2015 line-by-line check | Primary paper needed. | source access |
| E6c | Validated downhole drill-off | M558 dossier: no data set with rights. | data rights |
| E-WITSML-2 | WITSML pilot against a real store; logs; growing-object real time | Pilot only; no real store used. | P17, licence review, owner credentials |
| E1c / E11 / E12 | Owner packages | Unchanged (M576–M578). | P12 / product / owner |
| E2, E3, E4, E5, E7 | ISCWSA, stiff string, casing triaxial, well-control worksheets, datum / CRS | Unchanged. | P19, P3, P12+P18, P11, P10 |
| N-BIT-1, N-TEMP | Bit-wear prediction, temperature model | Unchanged. | data rights, P3 |

## 3. Product

| # | Item | Notes |
|---|---|---|
| U6 | The Knowledge Assistant writes citation v2 | Owner decision on adoption (v1 stays readable). |
| U7 | Schedule the integrity sweep, or export its report | The M571 sweep is manual and on-screen only today. |

## 4. Data, standards, licences, security, acceptance

The P1–P19 matrix is in `M576_M580_GOVERNANCE_PACKAGES.md`, and `M196_OWNER_DECISION_PACKAGES.md` has an M600 status
table. There is no encryption, signing or field-acceptance claim. Real DDR acceptance, Windows desktop acceptance and
field acceptance: **NOT RUN**.
