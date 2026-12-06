# Phase Zero — calculation source-lineage audit

**Audit date:** 2026-10-13 (UTC)

**Branch:** `arena/72010272-drill-master`

**Baseline inspected:** `b08f03bf6294ae52f45df72235e134aa7c44d6ec`

**Product boundary:** PARTIAL — UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED

## Result

The source-freshness service is the single read-only assessment path used by Calculation History, the Well Workspace,
and W14 procedure-reference readiness. It does not replay a calculation, mutate a saved result, replace a program
reference, or promote an incomplete source to CURRENT.

This audit reviewed the eleven source tables in `core.calculation_history.COVERAGE`, the revision fields in saved
inputs, DDR-specific M130/M133 snapshots, the M70 calculation-lineage links, and the D87 `record_identity` contract.
The supported source paths are method-specific; this is not a universal freshness claim for all inputs.

## Source paths and evidence boundary

| Source path | Persisted identity available | Assessment | Boundary |
|---|---|---|---|
| Survey revisions | Revision ID, well / wellbore, parent chain, station hash and result hash when recorded | Compare the pinned revision with its same-well / same-wellbore revision chain; missing and newer/branched sources are distinct. | Only methods that store a parseable survey revision ID are covered. Typed stations and legacy inputs remain NOT LINKED. |
| Well-architecture revisions | Revision ID, well / wellbore, parent chain, component hash | Compare the pinned revision with its same-well / same-wellbore chain; architecture integrity is independently checked by its existing verifier. | Only methods that store a parseable architecture revision ID are covered. |
| M130 bit-run scenario | Frozen well / wellbore scope, bit-run key, DDR row identities, and method-specific input fingerprint | Re-read the same scoped bit-run rows and compare the snapshot without re-running cost arithmetic. Changed values / links, missing runs, and foreign scope do not become CURRENT. | A snapshot without a complete persisted source identity stays NOT LINKED / NOT ASSESSED. No historical case is rewritten. |
| M133 mud evaluation | Frozen well scope, mud-report / daily-report identity and method-specific input fingerprint | Re-read the linked report and compare the saved sample inputs; changed, moved, missing, and foreign-well sources are surfaced without re-evaluation. | The DDR mud fields do not contain stored Fann readings; no fluid properties are inferred. |
| M70 structured calculation lineage | Source table / ID, source well and wellbore, immutable link timestamp, and a D87 content fingerprint when supported | For tables with an identity contract, distinguish CURRENT, SOURCE CHANGED, SOURCE REPLACED (created after link), SOURCE FOREIGN (well / wellbore mismatch), and SOURCE MISSING. | This is a provenance-identity check, not proof that the parent record was consumed as a live input. W14 gates changed lineage for review without recalculating; legacy timestamp-only and unsupported sources remain NOT LINKED. |
| Other captured calculations | Frozen numeric inputs and results, but no persistent typed identity to a mutable record | Readable / comparable / reproducible states remain separate from source freshness. | A frozen numeric snapshot is not proof that a current DDR, catalog, or user-entered value is unchanged. These cases remain NOT LINKED unless another supported path above applies. |

`record_identity.IDENTITY_COLUMNS` pins content for the six engine snapshot tables, legacy trajectory calculations,
calculation cases, directional-plan revisions, survey revisions, and well-architecture revisions. The implementation
checks lineage only for those tables. A linked row from another registered table (for example a daily report or
`drilling_parameters`) remains NOT LINKED while present because the table has no D87 identity contract; if the known
row is absent, it is reported as missing. An unregistered table is explicitly unassessable, not asserted missing.

MSE's saved report ID is operational context for a manually entered, self-contained W13 input snapshot; the stored
MSE method documentation states that the five consumed numeric inputs have no source catalog/fingerprint. The audit
therefore does not treat a mutable report as the source of those values. Legacy trajectory records likewise have no
uniform source fingerprint and remain NOT LINKED unless their inputs identify a supported survey revision.

## W14 delegation

`core.procedure_program.evaluate_reference` calls `core.source_freshness.assess` for the referenced case. The W14
path treats changed, replaced, foreign, and missing supported sources as STALE and includes the canonical source
reason. `NOT LINKED` remains explicitly unassessed rather than being described as universally current; the service
does not invent a source or replacement. A new reference is still changed only through the explicit W14 update action.

## Regression evidence

Synthetic tests cover changed survey / architecture revisions, missing revision IDs, same-well lineage, changed,
missing, replaced and foreign structured lineage, an unsupported live DDR source remaining NOT LINKED, M130 and M133
source changes / movement / deletion / foreign scope, and W14 blocking a foreign structured source. Saved inputs and
results are asserted unchanged where freshness is checked.

No confidential workbook was opened. No real-field or owner data was used. These checks are software regressions,
not exact-SHA CI, Windows desktop acceptance, owner approval, real-data acceptance, or field qualification.
