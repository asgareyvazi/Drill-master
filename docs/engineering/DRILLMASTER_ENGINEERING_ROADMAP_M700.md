# DrillMaster engineering roadmap after M700

**PARTIAL — UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED.**

- Written against the M601–M700 code.
- Supersedes `DRILLMASTER_ENGINEERING_ROADMAP_M600.md` for ordering. That file is kept unchanged as the M600 record.
- Capability states (58 domains): `DRILLMASTER_COMPLETE_ENGINEERING_CAPABILITY_CATALOGUE_M700.md`.
- Current methods: 71 live catalogue entries in `DRILLMASTER_METHOD_REGISTRY_M700.md`; M700-era delivery records describe the historical 70-entry snapshot.
- Backlog: `M601_M700_CANONICAL_BACKLOG.md`. Assurance: `M685_M700_ASSURANCE_REPORT.md`.
- Evidence: `docs/mission-reports/M601_M700_INTEGRATED_ENGINEERING_DELIVERY_REPORT.md`.
- No item here approves an owner decision (P1–P19) or adopts external code or data.

## 0. What M601–M700 closed from the M600 roadmap

| M600 item | Outcome |
|---|---|
| E8b open-ended surge flow split | **Done as a separate method**, `m617.surge_swab_open_end` (steady laminar HB, concentric, SCREENING): benchmark 10/10, OE-* 14/14. It is re-derived from He et al. 2016 Eqs 1–10, read lawfully. M420 is unchanged. |
| E1b eccentricity | **Done (laminar)** as `m627.hb_annulus_eccentric` (numerical, SCREENING): benchmark 11/11, EC-* 15/15. M416 and M538 are unchanged. Turbulent eccentric: not started. |
| E1b pipe rotation | **BLOCKED BY LICENSE OR DATA RIGHTS** (M637–M646): no lawfully readable source with full equations and data. Nothing implemented from abstracts or snippets. |
| E-ERGE | **Still NOT VERIFIED** (M647–M654). The bibliography is confirmed through Crossref and M416 coefficients are unchanged. EP-1 and EP-3 are **owner-pending**; EP-2 was applied; EP-4 is not proposed. |
| E-WITSML hardening | **Done for the pilot** (M655–M664): redirects, TLS, SSRF literals, XML entity / depth / namespace limits, replay safety, no secrets. **Open:** DNS rebinding (O-1) and XSD validation (O-2). Still a pilot; no real store contacted. |
| U7 sweep export | **Done** (M676–M678): the sweep pages through every record, states its coverage (finding F-2) and exports CSV / HTML. Scheduling is not done. |
| U6 assistant writes v2 | **Not done (scope decision)**: the assistant writes v1. v2 gained check C-1. |
| W14 operational program | **Done** (M665–M674): revisioned program `w14.program/1`, human-only four-eyes approval, PDF, journey. Templates unchanged, classified legacy. |
| R2 D88 / R3 BL-M408 | Re-measured (M689): BL-M408 has 0 recurrences since M601; D88 stays an active risk. |

## 1. Reliability

| # | Item | State after M700 | Exit criterion |
|---|---|---|---|
| R1 | PySide6 pin | **BLOCKED BY OWNER DECISION**, 6.8.1.1 | owner approval, then the M378 checklist |
| R2 | D88 source legs against the 60 min limit | **Active risk; BLOCKED BY OWNER DECISION.** M600 legs took 45.5–54.5 min. At `3026cc7`, 3.12-coverage TIMED OUT (60 min) and 3.13 took 59m19s | owner picks a matrix split, a limit change or a test-only timeout injection |
| R3 | `BL-M408` | OPEN; 0 recurrences (M561 ledger plus the M689 ledger) | owner sets N |
| R4 | Mutation catalogue | `mutation_m601_m700.py`: 67 mutants, all KILLED (2 re-cover M102 invariants whose m101_m120 anchors went INVALID in M263; finding M-2). `test_m473` pins the anchors of seven tools | a mutant for every new invariant |
| R5 | UI accessibility U-1 | W13 stylesheets use px font sizes and ignore the app font scale (M686) | move the W13 stylesheet font sizes to pt / relative units, then re-run the M686 audit and the M352 guard |
| R6 | Calc History width at 1.8× (O-8) | 2076 px; the budget is not raised | split the action rows; the budget may only go down |

## 2. Engineering (ordered)

| # | Item | Notes | Gate |
|---|---|---|---|
| E-ERGE | EP-3: lawful full text of SPE 167950-PA / JPSE 128; line-by-line check of eqs. 17–18 | the only route from NOT VERIFIED to VERIFIED | licence / P-gate (owner) |
| E-ERGE-W | EP-1 citation wording | text only; numbers unchanged | owner review |
| E1d | Pipe rotation | blocked: needs full equations plus data with rights | licence / data |
| E1e | Turbulent HB (concentric and eccentric) | not started | method + validation data |
| E8c | Transient surge | not started | method + data |
| E8d | Eccentric / rotating surge | not started; would build on M617 and M627 | method + data |
| E-VAL | Measured-data validation of M538 / M617 / M627 | today only analytical and cross-engine (M692) | data with rights |
| E-WITSML-2 | DNS-rebinding defence (resolve once, pin the address, connect to the pinned address); XSD validation; real-store trial | pilot only | P17, licence review, owner credentials |
| E6c | Validated downhole drill-off | no data set with rights | data rights |
| E1c / E11 / E12 | Owner packages | unchanged | P12 / product / owner |
| E2, E3, E4, E5, E7 | ISCWSA, stiff string, casing triaxial, well-control worksheets, CRS | unchanged; E7 scope stated precisely (F-3) | P19, P3, P12+P18, P11, P10 |

## 3. Product

| # | Item | Notes |
|---|---|---|
| U6 | Assistant writes citation v2 | owner decision (v1 stays readable) |
| U8 | Legacy-template review | the 19 flagged numbers need an engineer's review per well; the program builder enforces a resolution per program |
| U9 | W14 program signatures | P16; today approval is a workflow state only |
| U10 | Scheduled integrity sweep | manual today (on screen and exported) |
| U11 | KA evidence quality thresholds | the 0.5 coverage display threshold is not validated |

## 4. Data, standards, licences, security, acceptance

The P1–P19 matrix is in `M576_M580_GOVERNANCE_PACKAGES.md`. No requirement or lock file changed in M601–M700. The
vulnerability audit (M690) reported 26 pins with NO PUBLISHED ADVISORY. There is no encryption claim (P13) and no
signing claim (P16). Real DDR acceptance, Windows desktop acceptance and field acceptance: **NOT RUN**.
