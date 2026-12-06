# Phase Zero — source freshness and lineage coverage audit

**Audit date:** 2026-10-13 (UTC)

**Branch:** `arena/72010272-drill-master`

**Baseline inspected:** `b08f03bf6294ae52f45df72235e134aa7c44d6ec`

**Implementation commits:** `ee64a80` (structured lineage) and `0b09ac6` (coverage boundaries and UI reporting)

**Product boundary:** PARTIAL — UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED

## Determination

`core.source_freshness` is the read-only assessment path called by Calculation History, the Well Workspace, and W14
calculation-reference evaluation. It does not replay a calculation, mutate its saved result, or repoint a program
reference. A recognized source whose identity cannot be assessed stays NOT LINKED; the service only sees the source
paths described below, so an unparsed direct reference can remain outside its assessment. Reproducibility, record
integrity, provenance links, and current-source freshness are separate properties.

The audit reviewed all eleven calculation-history adapters in `core.calculation_history.COVERAGE`, the revision
reference parsers, M130/M133 DDR snapshots, structured M70 case links, and the D87 `record_identity` table. The
existence of a revision ID, a history adapter, or a D87 fingerprint contract does not by itself mean that every
calculation input is freshness-checked.

## What the canonical freshness service assesses

| Path | Identity and ownership evidence | States and checks | Explicit limit |
|---|---|---|---|
| Survey revision references | Survey revision ID plus the referenced revision's well, optional wellbore, revision number and parent chain. Parsed from `survey_source.revision_id` or `extra:survey.revision_id` on torque/drag and calculation-case entries, and from `survey_revision_id` on a well-architecture revision. | Missing revision → SOURCE MISSING. A newer relevant revision in the same well / compatible wellbore scope → SOURCE CHANGED; the message distinguishes a continuation from another branch. Otherwise CURRENT. | Only the listed adapters and input shapes are parsed. A typed station list, absent ID, or unparsed ID is NOT LINKED, not proof of a current source. |
| Well-architecture revision references | Architecture revision ID plus well, optional wellbore, revision number and parent chain. Parsed from the supported casing / calculation-case input fields by `architecture_ref`. | Missing, newer same-scope, branch, and current states are assessed as above. Architecture's own content integrity is separately checked by its verifier. | Only records carrying a parseable architecture reference in those paths are covered. |
| M130 bit-run scenario | Frozen well / wellbore, bit number / rerun, source `drilling_parameters` row IDs, DDR IDs, a row SHA-256 over row/date/depth/drilled/hours values, and saved size / footage / hours. | Re-reads the same bit-run scope. A missing run or changed row, report link, size, footage, hours, or scope is SOURCE CHANGED; a matching snapshot is CURRENT; incomplete identity or read failure is NOT LINKED. | A scope mismatch is reported as SOURCE CHANGED, not as the distinct SOURCE FOREIGN state. This is a method-specific comparison of persisted scenario inputs, not a hash of every DDR field or a replay of cost arithmetic. |
| M133 mud evaluation | Frozen mud-report ID, well, DDR report / wellbore identity, date, sample time, mud type, recorded values and a values SHA-256. | Re-reads the mud row and its daily-report relation. Deleted row → SOURCE MISSING; changed values or moved / foreign scope or report link → SOURCE CHANGED; exact match → CURRENT; absent / unverifiable snapshot or read failure → NOT LINKED. | Foreign scope is surfaced as SOURCE CHANGED in this adapter, not as SOURCE FOREIGN. The check does not infer unrecorded fluid properties or user-entered rheology readings. |
| Structured M70 calculation-source links | For each `CalculationSourceLink`, source table / ID, link-time well / wellbore, link timestamp, and a D87 fingerprint when that table has a content-identity contract. | For a registered model, checks row existence and available well / wellbore scope first. Scope mismatch → SOURCE FOREIGN; changed link-time scope or changed supported fingerprint → SOURCE CHANGED; a row created after its immutable link → SOURCE REPLACED; absent registered row → SOURCE MISSING; matching fingerprint → CURRENT. | A live row with no supported identity contract, a legacy timestamp-only link, or an unregistered table is NOT LINKED. A foreign owner can still be detected for a registered row with scope fields, even when content identity is unsupported. This is provenance identity, not proof that the source was consumed as a live engineering input. |
| Saved trajectory-view drift (separate service) | Named view revision with well / wellbore, optional survey revision or report scope, source SHA-256, and station-snapshot SHA-256. | `core.trajectory_views.drift` recaptures the source and returns MATCH, DIFFERENT, NOT_REPRODUCIBLE, or UNREADABLE. | A presentation snapshot, not a calculation-history entry or `source_freshness` result. |

The severity aggregation is fail-closed for partial evidence: CURRENT is returned only when every source reference the
service recognizes was assessable and matched. If a case has both a CURRENT source and a NOT LINKED source, the
aggregate is NOT LINKED; a known changed, replaced, foreign, or missing finding still outranks an unassessed source.
Per-source details remain available in the Sources tooltip.

## D87 identity map is not universal source coverage

`core.record_identity.IDENTITY_COLUMNS` supports these eleven tables for fingerprints on structured links:

- Engine snapshots: `torque_drag_calculations`, `casing_calculations`, `cement_calculations`,
  `mse_calculations`, `mud_volume_calculations`, `well_control_kill_sheet_calculations`.
- Other records: `trajectory_calculations`, `calculation_cases`, `directional_plan_revisions`, `survey_revisions`,
  `well_architecture_revisions`.

The fingerprint map defines immutable content identity for a structured link; it does **not** make every direct
reference inside every input payload a freshness dependency. For registered source rows outside that map (for
example `daily_reports`, `drilling_parameters`, and `cement_reports`), the structured-link assessor can report a
known missing row or a detectable scope mismatch, but a present row's content remains NOT LINKED / not assessed.
For an unregistered table, even existence is not asserted.

## Known unassessed direct-reference paths

These are explicit boundaries found during the inventory, not claims that their frozen calculations cannot be
reproduced:

- `source_refs()` does not parse a directional plan's `inputs.tie_in.survey_revision_id`. `directional_plans` checks
the pinned survey's well / wellbore, integrity, station hash and tie-in at save time, but the canonical freshness
service does not compare a later survey revision against that saved plan.
- Some calculation cases store root-level `survey_revision_id` fields (including M318 T&D sensitivity and M368
survey-plan deviation). The current `survey_ref()` parser recognizes `survey_source` / `extra:survey`, not these root
fields. M368 also stores `plan_revision_id`, which is not a freshness dependency parsed by this service. Their
replay paths verify frozen snapshots; that is not a current-source comparison.
- M314 DDR hydraulics cases link to `drilling_parameters`, and M317 cement reconciliation cases link to
`cement_reports`. Those registered rows have no D87 content fingerprint contract. The link assessor can check
available ownership and row existence, but a present row's value changes are NOT LINKED. M317's separate
`architecture_revision_id` input is recognized by the architecture-reference parser.
- MSE records a report ID as user-selected lineage context, but its saved numeric inputs are the manually entered,
self-contained W13 snapshot, with no source-table fingerprint. That report ID is not treated as the origin of those
five consumed values.
- The eleven calculation-history adapters distinguish readability, comparability and reproducibility; those
statuses alone do not establish source freshness. In particular, a stored numeric snapshot is not proof that a
mutable DDR, catalog, or user-entered value is unchanged.

## W14 meaning

`core.procedure_program.evaluate_reference` delegates to the canonical source assessment. SOURCE CHANGED,
SOURCE REPLACED, SOURCE FOREIGN, and SOURCE MISSING are blocking STALE findings; W14 does not recalculate or
silently replace the reference. NOT LINKED remains non-blocking, but is returned separately as source freshness and
shown as a readiness warning. Thus W14's reference state CURRENT means no known blocking reference finding; it is
not a claim that every source dependency has been assessed. The Workspace summary likewise says “no known blocking”
rather than “every calculation reference is current.”

## Regression and acceptance evidence

Synthetic regression coverage includes same-well survey / architecture revision changes and branches, missing
revision IDs, current / changed / missing / replaced / foreign structured links, unsupported and unregistered
source types, ownership checks for unsupported live rows, mixed CURRENT + NOT LINKED aggregation, W14 blocking a
foreign source and warning on unassessed freshness, M130/M133 source changes and scope / link movement, and the
Workspace's 2,000-entry cap and new lineage-state counts. The tests use synthetic database records; they are not
real-field source acceptance.

**Local verification (offscreen Qt test environment):** `test_source_freshness_p2`, `test_procedure_stale_p16`,
`test_m130_bit_runs`, `test_m133_mud_engineering`, `test_m70_integrity`, `test_well_workspace_p2`,
`test_m665_w14_program`, and `test_m672_w14_program_journey` ran with 148 passed, 14 warnings in 146.62 seconds.
The warnings were Matplotlib/PyParsing deprecations; D74 also logged three retained `MainWindow` instances after GUI
tests (diagnostic not suppressed). After the final message-text edit, the four ownership / aggregation / Workspace /
W14 edge tests passed again. Targeted Ruff, the M700 registry check, and `git diff --check` passed. This was not an
exact-SHA CI run.

No confidential workbook was opened. No owner or real-field data was used. Local offscreen tests and static checks
are software evidence only—not native Windows desktop acceptance, owner approval, release approval, or field
qualification. Phase Zero remains partial until the explicit coverage gaps above are accepted or addressed.
