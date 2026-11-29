# M665–M674 — W14 v2 operational program and procedure builder

Status: **IMPLEMENTED AND QUALIFIED — SYNTHETIC** (workflow and document capability; not an engineering
calculation method, so it is not one of the 70 catalogue methods). Synthetic wells, users and calculation cases only.
"Approved" is a DrillMaster workflow state recorded by a named user. It is **not a signature (P16), not field
acceptance and not a regulatory approval.**

Date (UTC): 2026-11-29. Base: `3a451c8`.

## 1. Audit of the existing W14 (M665)

| Item | Finding | Action |
|---|---|---|
| `tabs/w14_Procedure_Widget.py` (1800 lines) | Legacy procedures (`operational_procedures`, steps, checklist, approvals, PJSM) are freely editable rows. **Status is a free combo** ("Draft / Under Review / Approved / Superseded"): any user may pick "Approved", and the list showed ✅ for it. "Prepared / Checked / Approved by" are typed names. | Kept (never deleted). The list now shows `📝 … \| Approved (typed)` and the combo tooltip says *"Legacy typed status … NOT a workflow approval"*. A new button opens W14 v2. |
| `core/default_procedure_templates.py` | 6 built-in templates hash-pinned since M43 (`test_default_procedure_templates`). They contain generic numbers (7" liner, 300–500 psi, 1500/3000 psi hanger and ball-seat pressures, 8/10 stands/hr, 20 turns, 10 klb, 200–300 psi BOP low test, a kill-weight formula constant, …). None is well-specific and none comes from a DrillMaster calculation. | **Not edited.** Classified *LEGACY TEMPLATE — NEEDS ENGINEERING REVIEW* by an overlay; register in `docs/mission-reports/m601-m700-evidence/m666_legacy_template_review.txt` (19 number flags in 5 of 6 templates; Primary Cementing has none but is still generic). |
| Well package (`core/well_package.py`) | Lists legacy procedures with "none (procedures have no approval workflow in DrillMaster)" | Legacy row unchanged (it is still true for legacy procedures; the string is also an old mutation anchor). **W14 v2 program heads are added** with their workflow approval, revision and content hash (M673). |

## 2. Versioned schema and immutable revisions (M667)

* Schema `w14.program/1` (`core/procedure_program.py`): title, type, objective. Structured steps carry uid, phase,
  activity, parallel/reminder, caution, responsible, hold point, calculation references and legacy flags. There is
  also a checklist (with legacy flags), HSE notes and the source template (name, template SHA-256, classification).
  `normalise()` validates the structure, refuses an unknown schema, and keeps missing optional text empty (never
  invented).
* Content hash: SHA-256 of the canonical JSON (`sort_keys`, compact separators, UTF-8).
* Table `procedure_program_revisions`:
  * insert-only, with no schema-version bump (created like other new tables);
  * the storage guard `trg_procedure_program_immutable_v1` freezes every column except the nullable FK
    `SET NULL` columns;
  * no-replace, no-duplicate-key and delete-only-with-the-well guards;
  * authorization policy `write=NOBODY, delete=DELETE_WELL, insert=EDIT|APPROVE`;
  * indexes on `well_id` and `program_key`.
* Every content change **and** every workflow action is a new row. `revision` counts rows and `content_revision`
  counts content changes. Optimistic `expected_revision` gives a CONFLICT instead of a lost update. A no-op revision
  is refused.

## 3. Calculation references with stale and screening warnings (M668)

A step may reference stored **calculation cases of the same well** (`reference_for_case` records the case id,
method, version and the SHA-256 of its results). `evaluate_reference` reports one of these states:

| State | Rule | Blocks submit/approve |
|---|---|---|
| CURRENT | none of the below | no |
| STALE | a case was derived from it (clone/recalculation), a newer case of the same calculator exists for the well, or it used a survey/architecture revision that is no longer the latest | **yes** |
| MISSING | the case id does not exist (missing stays missing) | **yes** |
| ALTERED | the stored results no longer match the hash taken at reference time | **yes** |
| FOREIGN_WELL | the case belongs to another well | **yes** |
| NOT_WELL_SPECIFIC | a global W13 case without a well | **yes** |

The catalogue label of the method (SCREENING / WORKSHEET / TRAINING AID / PLANNING AID / REFERENCE-ONLY) is shown
as a warning, *"… is a SCREENING result – not a design approval"*, in the dialog and in the PDF. It never blocks and
is never hidden.

## 4. Workflow — approval by human action only (M669–M670)

```
Draft --submit--> In Review --review--> Reviewed --approve--> Approved
In Review / Reviewed --request_changes (comment required)--> Changes Requested --revise--> Draft
Approved --revise--> Draft (the Approved row stays as history; approved_revision() reports superseded_by)
```

* Every action needs a **named, active user**. `None`, a boolean, an unknown or a deactivated user is refused.
  There is no system, batch or automatic approval path.
* `approve` needs `can_approve_reports` **and** the typed phrase `APPROVE r<revision> <first 12 hex of the content
  SHA-256>`. The phrase names the exact revision and content being approved, so a stale screen or other content
  cannot be approved by accident.
* Four eyes: the user who wrote the current content may not review, request changes on or approve it. The reviewer
  may not also approve.
* `submit` and `approve` re-check readiness:
  * valid structure and at least one step;
  * every legacy number on the steps and the checklist resolved with a note;
  * every reference CURRENT.
  A reference that goes stale between review and approval blocks the approval (tested).

## 5. PDF export (M671)

`render_html` / `export_pdf` (Qt `QTextDocument` → `QPdfWriter`, A4) output:

* the status banner, which is either *"NOT APPROVED"* or *"Approved (DrillMaster workflow)"* together with the
  not-a-signature note;
* program key, revision, content revision, schema and content SHA-256;
* the last action, actor and time (UTC);
* blocking problems and warnings;
* the step table with hold points, reference states and labels, and legacy numbers with their resolutions;
* the checklist, HSE notes and the workflow history up to that revision.

## 6. UI (M672) and journey (M674)

`dialogs/procedure_program_dialog.py` is opened from W14 "Revisioned program (v2)…" and stays bound to the selected
well. It provides:

* a program list and history;
* "new from blank" or "new from a legacy template";
* a structured step table (edit, add, remove, reorder, hold point);
* "Resolve legacy numbers…" with a required note;
* "Link case to step" (cases of this well only);
* Save revision (it becomes "Save as new draft revision" after approval);
* Submit, Mark reviewed, Request changes (with comment), Approve… (typed phrase) and Export PDF;
* a live blocking/warning panel and the not-a-signature note.

The buttons follow `TRANSITIONS`; the service re-checks every rule.

`tests/test_m672_w14_program_journey.py` (real MainWindow, data-layer authorization enforced, Linux offscreen):

1. Create from the 7" liner template; submit is refused while legacy numbers are unresolved.
2. Resolve the numbers, link a case (CURRENT), set a responsible and a hold point, then save and submit.
3. The author's review is refused; a second user reviews.
4. A third user's approval is refused with a wrong phrase and accepted with the typed phrase.
5. Export the PDF.
6. Edit after approval: this creates a new Draft content revision, and the approved row is marked superseded.

## 7. Verification

* `tests/test_m665_w14_program.py`: 27 tests covering the legacy register, unchanged templates, schema validation,
  canonical hash, the full workflow and four eyes, the typed phrase, request changes, named/active users, conflicts,
  storage immutability (raw UPDATE/DELETE/REPLACE), the policy, the reference states (including survey-stale),
  stale blocking at approval, HTML/PDF, and the well-package rows.
* `tests/test_m672_w14_program_journey.py`: 1 MainWindow journey.
* Registry/persistence regression set (24 files: authorization, migration acceptance, storage guards, indexes,
  backup/restore, history coverage, identity, procedure templates): pass. Well-package tests (6 files): pass.
* Mutation: 11 W14 mutants, all KILLED (`tools/quality/mutation_m601_m700.py`, family `W14-*`).

## 8. Limits / not done

* References cover stored **calculation cases** only. Survey/architecture revisions are checked through the cases
  that used them, not referenced directly.
* "Newer case of the same calculator" is a conservative staleness rule. It can flag a case whose replacement is
  unrelated; the user then re-links the intended case.
* No electronic signature, no identity proofing beyond the DrillMaster login, no field acceptance, and no
  regulatory approval (P16/P17).
* PDF text extraction is not verified (no PDF parser in the environment). The test checks the PDF header and size,
  and checks the content through the same HTML.
* Legacy procedures keep their typed status; they are not migrated into W14 v2 automatically (owner decision if
  wanted).
