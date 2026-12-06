# DrillMaster prioritized product roadmap — after the Product-First transformation (PF)

**Product label: PARTIAL — UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED.**
Companion to `DRILLMASTER_PRODUCT_CAPABILITY_CATALOGUE_PF.md` (areas 1–30, cited as "A-n"). The current
whole-product status and evidence boundary are maintained in `DRILLMASTER_MASTER_CAPABILITY_STATUS_EN.md` and
`DRILLMASTER_MASTER_CAPABILITY_STATUS_FA.md`; the PF delivery report is historical.

**How to read it**
- Each item is a product outcome an engineer would see in the GUI. "R-n" refers to transformation phase n.
- Priority within a bucket: **P-A** (next), **P-B** (soon), **P-C** (later).
- Nothing below is approved by the owner. P1–P19 stay unapproved and `OWNER_APPROVALS` is empty. No item asks for
  any pin, budget, timeout, matrix or coverage change.

## Bucket 1 — DELIVERED IN PF
*Integrated through the GUI and tested on synthetic data; listed so the remaining buckets are complete.*

| Item | What the engineer gets | Area |
|---|---|---|
| R-1 shell + U-1 | Context bar on 21/21 tabs; no stale well pickers; no modal on opening a tab; 0 dead controls (launch probe); `ui.utils` uses `core.ui_scale`; current M686 audit at 1.8× measures W13 at 1685 px and Calc History at 1466 px; M352 guard passes without raising budgets; WITSML DNS-rebinding pin | A-1, A-2, A-3, A-8 |
| R-2 workspace and source freshness | Well Info › Well workspace: 13 areas with OK / ATTENTION / EMPTY and navigation; Calc History sources cover survey / architecture revisions and verifiable M130 bit-run / M133 mud DDR snapshots; W14 uses the same canonical wellbore-scoped freshness check; no silent recalculation; `current_well` defect fixed | A-2, A-4, A-5, A-25, A-28 |
| R-3 architecture remainder | First-class float collar/shoe elements; UI-authored depth labels and annotations; PNG/SVG/PDF exports bound to a selected SHA-verified immutable revision; comparison of two explicitly selected revisions, including non-adjacent pairs | A-6, A-7 |
| R-9 geomechanics | Planning › Wellbore Stability: single depth and depth profile, saved, re-checkable and re-runnable (SCREENING) | A-17 |
| R-16 procedures | Stale references explained, current successor proposed and replaced only on confirmation; Well Info flags programs that rely on superseded results | A-25 |
| R-18 integrated reporting | Read-only Well Workspace summary and stored P9 stability cases/profile plot in EOWR HTML, PDF, Excel, per-sheet CSV and JSON; package formats share one data/provenance snapshot and an incomplete package cannot verify | A-27 |

## Bucket 2 — NEXT: INTEGRATION GAPS IN EXISTING CAPABILITY
*No new method needed; own code only.*

| Pri | Item | Outcome | Area |
|---|---|---|---|
| P-A | R-3 desktop/release acceptance | Exercise float equipment, standalone annotation lifecycle, selected-revision PNG/SVG/PDF export and non-adjacent comparison in the supported Windows desktop; verify exact-SHA CI. Current evidence is synthetic/offscreen only; do not mark R-3 complete or release-approved before acceptance evidence exists. | A-6, A-7 |
| P-B | R-5 scenarios | Side-by-side comparison of saved hydraulics / hole-cleaning cases (deltas, units, method versions) in one workspace view | A-12 |
| P-B | DDR source coverage | Extend freshness only for additional DDR-derived methods whose immutable snapshots carry verifiable source identity; current Sources coverage is survey / architecture revisions plus M130 bit-run and M133 mud inputs. Typed or incomplete snapshots must stay NOT LINKED / not assessed. | A-5, A-28 |
| P-B | R-4 directional | Plan interpolation at a requested MD; named S / J / build-hold templates on the multi-segment solver; plan-vs-actual report | A-9, A-10 |
| P-C | Legacy engines | Retire, or document as legacy, `core/mud_ledger.py`, `core/profile_import_engine.py`, `core/ai_tools.py`, `core/rag_search.py` and `core/witsml_import.py` (unreachable from the UI and overlapping canonical paths). Do not wire them as second engines | A-15, A-23, A-26 |
| P-C | R-15 analytics | AFE / budget vs actual by phase, from existing cost semantics | A-24 |
| P-C | R-7 mud | Mud programme and product-inventory planning on the canonical inventory, not `mud_ledger` | A-15 |

## Bucket 3 — NEXT: NEW METHODS WITH A PRIMARY SOURCE IN HAND
*Each one is a new versioned method; old methods stay reproducible.*

| Pri | Item | Condition | Area |
|---|---|---|---|
| P-B | Geomechanics: Mogi-Coulomb or Drucker-Prager variant (vertical well) | A textbook form exists (Fjær et al.; Zoback); needs a hand oracle like P9's | A-17 |
| P-B | Geomechanics: high-pressure shear limit in the window (upper bound) | Same sources; one more Kirsch failure mode | A-17 |
| P-C | MSE / drill-off: bit-specific confidence reporting | Existing screening data only | A-21 |

## Bucket 4 — BLOCKED: SOURCE

| Item | Exact blocker | Area |
|---|---|---|
| Turbulent, rotating-pipe and transient surge / swab | No primary source read in full; the Erge Re1/Re2 coefficients are NOT VERIFIED (which paper holds them is unresolved) | A-13 |
| Deviated-well wellbore stability (stress rotation) | Needs a reviewed primary transcription and an owner decision on scope; nothing will be implemented from an abstract | A-17 |
| Stiff-string torque and drag | No implementation source adopted; soft-string must never be relabelled | A-16 |

## Bucket 5 — BLOCKED: LICENCE / DATA

| Item | Exact blocker | Area |
|---|---|---|
| O-2 WITSML XSD validation | The Energistics schema licence cannot be verified offline, and a validator needs a new dependency (owner) | A-8 |
| M637 eccentric HB data validation | No lawful tabulated eccentric-annulus dataset | A-14 |
| Tubular reference dataset (ratings) | No licensed dataset; P12 / P18 forbid invented ratings | A-18 |
| Real DDR acceptance | Confidential `08-DDR` files are not opened; needs owner-provided lawful data | A-22, A-23 |
| LGPL references (pwptemp, torque_drag) | P3: no LGPL code | A-16, A-30 |

## Bucket 6 — BLOCKED: OWNER DECISION / EXTERNAL ACCEPTANCE

| Item | Decision needed | Area |
|---|---|---|
| P1–P19 approvals | All unapproved; catalogue methods carry "NOT APPROVED" | all |
| ISCWSA error model, separation factor (P19) | Owner decision and a licensed model; centre-line distance stays distance | A-11, A-30 |
| Wellbore temperature model (pwptemp is LGPL) | Owner decision on another source | A-30 |
| Windows desktop acceptance (P17) | A human on a real Windows desktop; CI or offscreen runs are not acceptance | A-1, A-3 |
| Signing (P16), encryption (P13) | Not claimed; owner decision | A-29 |
| D88: the 3.12-coverage job timed out on earlier tips | Investigate separately with evidence; no timeout, workflow, matrix or coverage change. `d61624e` was fully green, but on `d54a87e` 3.12 and 3.13 hit the 1 h limit: intermittent (delivery report §E) | — |
