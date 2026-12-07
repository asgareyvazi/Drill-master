# Phase Zero — source freshness and lineage coverage audit

**Audit date:** 2026-10-13 (UTC)

**Branch:** `arena/72010272-drill-master`

**Initial audit baseline:** `b08f03bf6294ae52f45df72235e134aa7c44d6ec`

**Follow-up review base:** `274672d504072027c6eb84140657c0ea760b8fa4` (active branch HEAD at the start of this follow-up review)

**Current reconciliation state:** local branch fast-forwarded from `4336ea357fc1ae28ccca228cdf7873697cc4cd84` to authorized remote tip `b4b36e12d5942f4fc7cdf764244e1108bfc8e3d9` on 2026-10-13. The current overlay remains unstaged: 26 tracked modifications and 4 local-only additions; no commit or push was made.

**Prior implementation commits:** `ee64a80` (structured lineage) and `0b09ac6` (coverage boundaries and UI reporting). The follow-up changes described below are separate from those commits; their exact-SHA CI has not been verified.

**Product boundary:** PARTIAL — UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED

## Determination

`core.source_freshness` is the read-only assessment path called by Calculation History, the Well Workspace, and W14
calculation-reference evaluation. It does not replay a calculation, mutate its saved result, or repoint a program
reference. A recognized source whose identity cannot be assessed stays NOT LINKED; the service only sees the source
paths described below, so an unparsed direct reference can remain outside its assessment. Reproducibility, record
integrity, provenance links, and current-source freshness are separate properties.

The initial audit reviewed all eleven calculation-history adapters in `core.calculation_history.COVERAGE`, the
revision-reference parsers, M130/M133 DDR snapshots, structured M70 case links, and the D87 `record_identity` table.
The follow-up adds root M318/M368 survey links, directional-plan tie-in / M368 plan references, and mutable DDR
source identity for M314/M317. A revision ID, history adapter, or D87 fingerprint contract does not by itself mean
every calculation input is freshness-checked.

## What the canonical freshness service assesses

| Path | Identity and ownership evidence | States and checks | Explicit limit |
|---|---|---|---|
| Survey revision references | Survey revision ID plus the referenced revision's well, optional wellbore and revision number. Parsed from `survey_source.revision_id` or `extra:survey.revision_id` on torque/drag and calculation-case entries, root `survey_revision_id` on calculation cases (including M318/M368), `tie_in.survey_revision_id` on directional plans, and `survey_revision_id` on a well-architecture revision. Where the input carries a station SHA, it is checked against the referenced row. | Missing revision → SOURCE MISSING. A higher-numbered relevant revision in the same well / compatible wellbore scope → SOURCE CHANGED; the message reports the number of newer revisions and latest revision number. Foreign scope → SOURCE FOREIGN. Otherwise CURRENT. | This check does not inspect parent chains or distinguish a continuation from a branch; any higher-numbered revision in the compatible scope is reported generically as newer. A typed station list, absent ID, or unparsed ID is NOT LINKED, not proof of a current source. References without a stored station SHA cannot detect an identical-ID/content-reuse case beyond their revision/scope evidence. |
| Directional-plan revision references | M368 root `plan_revision_id`, plus the stored plan key, revision number and result SHA when present. Same-plan revisions are selected by `plan_key`, not by the well's highest plan revision. | Missing row → SOURCE MISSING; plan key/revision identity mismatch → SOURCE REPLACED; mismatched results SHA or a newer revision of that same plan → SOURCE CHANGED; foreign well / compatible-bore scope checks are applied. | Other calculation cases are only covered if they carry this recognized reference shape. M368 replay still uses its SHA-checked frozen plan/survey snapshot; freshness is a separate current-source check. |
| Well-architecture revision references | Architecture revision ID plus well, optional wellbore and revision number. Parsed from the supported casing / calculation-case input fields by `architecture_ref`. | Missing, higher-numbered compatible same-scope, foreign and current states are assessed as above. Higher revisions are counted by scope; ancestry is not inspected. Architecture's own content integrity is separately checked by its verifier. | Only records carrying a parseable architecture reference in those paths are covered. |
| M130 bit-run scenario | Frozen well / wellbore, bit number / rerun, source `drilling_parameters` row IDs, DDR IDs, a row SHA-256 over row/date/depth/drilled/hours values, and saved size / footage / hours. | Re-reads the same bit-run scope. A missing run or changed row, report link, size, footage, hours, or scope is SOURCE CHANGED; a matching snapshot is CURRENT; incomplete identity or read failure is NOT LINKED. | A scope mismatch is reported as SOURCE CHANGED, not as the distinct SOURCE FOREIGN state. This is a method-specific comparison of persisted scenario inputs, not a hash of every DDR field or a replay of cost arithmetic. |
| M133 mud evaluation | Frozen mud-report ID, well, DDR report / wellbore identity, date, sample time, mud type, recorded values and a values SHA-256. | Re-reads the mud row and its daily-report relation. Deleted row → SOURCE MISSING; changed values or moved / foreign scope or report link → SOURCE CHANGED; exact match → CURRENT; absent / unverifiable snapshot or read failure → NOT LINKED. | Foreign scope is surfaced as SOURCE CHANGED in this adapter, not as SOURCE FOREIGN. The check does not infer unrecorded fluid properties or user-entered rheology readings. |
| M314 DDR hydraulics | The direct lineage link pins the selected `drilling_parameters` row by D87 fingerprint. The frozen M314 snapshot also stores every `mud_reports` row ID and D87 fingerprint for the daily report from which mud weight was gathered. | Changed direct-row fingerprint → SOURCE CHANGED (or SOURCE FOREIGN for foreign ownership); deleted report / row → SOURCE MISSING; changed report scope → SOURCE CHANGED / SOURCE FOREIGN; moved mud row → SOURCE CHANGED; added or changed row → SOURCE CHANGED; foreign mud row → SOURCE FOREIGN; complete matching row set → CURRENT. No engineering formula is replayed during freshness assessment. | Legacy cases without the mud-row identity list are NOT LINKED for this source. These checks do not imply that other DDR-derived methods are covered. |
| Structured M70 calculation-source links | For each `CalculationSourceLink`, source table / ID, link-time well / wellbore, link timestamp, and a D87 fingerprint when that table has a content-identity contract. | For a registered model, checks row existence and available well / wellbore scope first. Scope mismatch → SOURCE FOREIGN; changed link-time scope or changed supported fingerprint → SOURCE CHANGED; a row created after its immutable link → SOURCE REPLACED; absent registered row → SOURCE MISSING; matching fingerprint → CURRENT. | A live row with no supported identity contract, a legacy timestamp-only link, or an unregistered table is NOT LINKED. A foreign owner can still be detected for a registered row with scope fields, even when content identity is unsupported. This is provenance identity, not proof that the source was consumed as a live engineering input. |
| Saved trajectory-view drift (separate service) | Named view revision with well / wellbore, optional survey revision or report scope, source SHA-256, and station-snapshot SHA-256. | `core.trajectory_views.drift` recaptures the source and returns MATCH, DIFFERENT, NOT_REPRODUCIBLE, or UNREADABLE. | A presentation snapshot, not a calculation-history entry or `source_freshness` result. |

The severity aggregation is fail-closed for partial evidence: CURRENT is returned only when every source reference the
service recognizes was assessable and matched. If a case has both a CURRENT source and a NOT LINKED source, the
aggregate is NOT LINKED; a known changed, replaced, foreign, or missing finding still outranks an unassessed source.
Per-source details remain available in the Sources tooltip.

## D87 identity map is not universal source coverage

`core.record_identity.HISTORY_IDENTITY_COLUMNS` supports the eleven calculation-history tables for archive/clone
identity. The broader `IDENTITY_COLUMNS` map additionally supports three mutable DDR source tables for new
structured calculation links and method-specific snapshots:

- Engine snapshots: `torque_drag_calculations`, `casing_calculations`, `cement_calculations`,
  `mse_calculations`, `mud_volume_calculations`, `well_control_kill_sheet_calculations`.
- Other history records: `trajectory_calculations`, `calculation_cases`, `directional_plan_revisions`,
  `survey_revisions`, `well_architecture_revisions`.
- Mutable DDR source rows: `drilling_parameters`, `cement_reports`, `mud_reports`.

The fingerprint map defines immutable content identity for a structured link; it does **not** make every direct
reference inside every input payload a freshness dependency. New M314/M317 links can fingerprint their mutable
source rows, while legacy links without fingerprints remain NOT LINKED / not assessed; they are not silently
upgraded from current row content. Other registered tables without an identity contract (for example
`daily_reports`) can still have row existence and available scope assessed, but a present row's content remains
NOT LINKED. For an unregistered table, even existence is not asserted.

## Initial gaps and follow-up status

The following gaps were found in the initial inventory; the first three are addressed by the current follow-up
implementation. Their frozen calculations remain replayable from saved inputs, and source freshness still does not
recalculate them:

- Directional-plan `inputs.tie_in.survey_revision_id` is now parsed and compared against later relevant survey
  revisions, including compatible wellbore scope and the tie-in station SHA.
- Root-level `survey_revision_id` in M318 and M368 cases is now parsed (alongside the prior `survey_source` and
  `extra:survey` forms). M368 `plan_revision_id` is now a separate source reference, pinned by plan key, revision
  and result SHA where captured, and checked only against revisions of that same plan.
- M314 `drilling_parameters` and M317 `cement_reports` now have D87 content-identity contracts for newly created
  structured links. M314 additionally snapshots and checks all mud-report row IDs/fingerprints used to gather mud
  weight. Existing links without a fingerprint and old M314 snapshots without mud-row identities remain NOT LINKED;
  they are not retroactively pinned to the current row contents. M317's architecture revision remains separately
  assessed.
- MSE records a report ID as user-selected lineage context, but its saved numeric inputs are the manually entered,
  self-contained W13 snapshot. That report ID is not treated as the origin of those five consumed values, so this is
  not a claim that the report itself supplies those fields.
- Other direct or typed dependencies outside the recognized reference shapes remain unassessed. The eleven
  calculation-history adapters distinguish readability, comparability and reproducibility; none is source freshness.
  A frozen numeric snapshot alone does not prove that mutable DDR, catalog or user-entered values are unchanged.

## W14 meaning

`core.procedure_program.evaluate_reference` delegates to the canonical source assessment. SOURCE CHANGED,
SOURCE REPLACED, SOURCE FOREIGN, and SOURCE MISSING are blocking STALE findings; W14 does not recalculate or
silently replace the reference. NOT LINKED remains non-blocking, but is returned separately as source freshness and
shown as a readiness warning. Thus W14's reference state CURRENT means no known blocking reference finding; it is
not a claim that every source dependency has been assessed. The Workspace summary likewise says “no known blocking”
rather than “every calculation reference is current.”

## Regression and acceptance evidence

Synthetic regression coverage includes same-well survey / architecture / plan revision additions, including branch-created revisions (reported generically as higher-numbered compatible revisions; ancestry is not distinguished),
missing revision IDs, root-level M318/M368 references, directional-plan tie-in survey changes, current / changed /
missing / replaced / foreign structured links, D87 fingerprints on mutable DDR sources, M314 mud-row addition and
mutation, unsupported and unregistered source types, mixed CURRENT + NOT LINKED aggregation, W14 blocking a foreign
source and warning on unassessed freshness, M130/M133 source changes and scope / link movement, and the Workspace's
2,000-entry cap. The tests use synthetic database records; they are not real-field source acceptance.

**Historical local verification (earlier checkpoint; not evidence for the current working tree):** the focused
source-freshness / M314 / M317 / M318 / M368 / D87 set was recorded as **103 tests**; a broader 15-file set was
recorded as **269 tests** across `test_source_freshness_p2`, `test_procedure_stale_p16`, `test_well_workspace_p2`,
`test_m130_bit_runs`, `test_m133_mud_engineering`, `test_m314_ddr_hydraulics_check`,
`test_m317_cement_job_reconciliation`, `test_m318_td_friction_sensitivity`, `test_m368_survey_plan_deviation`,
`test_m365_d87_identity`, `test_m70_integrity`, `test_m67_calculation_history`, `test_m70_verification_lineage`,
`test_m665_w14_program`, and `test_m672_w14_program_journey`. The historical run reported Matplotlib/PyParsing
deprecations and three retained `MainWindow` instances after GUI tests. A separate historical M112/M75/M694 run was
recorded as **18 tests**. These counts predate the latest bounded-revision and Workspace-coverage edits and are
retained for provenance only; any historical Qt-stub setup is not native rendering or desktop acceptance.

**Current focused local verification (2026-10-13):** **35 passed** across `test_source_freshness_p2` (the Qt-only
history-tab test was deselected), `test_plan_interpolation`, `test_m368_deviation_report`, and
`test_m700_mission_foundations`; **18 passed** in the pure/synthetic M55 selection; **17 passed** in the non-GUI
M112/M75/M694 selection. The Qt-dependent history-tab and workbook-dialog tests could not run because PySide6 cannot
load `libGL.so.1`; the complete local suite and the new native GUI journeys remain unverified. Targeted Python 3.11
`py_compile`, Ruff, and `git diff --check` passed. Canonical M112/M75/M694 generator checks are current: 26 lock
entries, 202 imports, 71 methods and zero findings; no method is owner-approved. The current focused run did not use
no-op Qt shared-library stubs. Exact-SHA CI for the uncommitted follow-up changes has not been verified.

No confidential workbook was opened. No owner or real-field data was used. Local offscreen tests and static checks
are software evidence only—not native Windows desktop acceptance, owner approval, release approval, or field
qualification. Phase Zero remains partial until the explicit coverage gaps above are accepted or addressed.
