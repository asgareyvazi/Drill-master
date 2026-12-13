# DrillMaster — Agent Guidelines

These instructions apply to all automated coding agents working on DrillMaster.

## Repository

Repository:
https://github.com/asgareyvazi/Drill-master

Primary working branch for this mission:
arena/72010272-drill-master

## Product Identity

DrillMaster is a standalone Windows desktop application for drilling operations records, local report analysis, and deterministic engineering calculations.

It is not Prog-Proc.
It is not DrillAI.
It must not share code or internal packages with Prog-Proc or DrillAI.

## Stack

- Python
- PySide6
- SQLite
- SQLAlchemy
- pytest
- Windows desktop target
- Offline-first local data model

Do not change Python version constraints or dependencies without explicit owner approval.

## Architecture Rules

1. Engineering formulas live only in canonical core engineering modules.
2. UI layers must not implement engineering formulas.
3. Import layers must not implement engineering formulas.
4. Export/report layers must not implement engineering formulas.
5. Chatbot layers must not implement engineering formulas.
6. Duplicate formula implementations are not allowed.
7. Existing canonical legacy engines outside core/engineering must be treated as temporary migration exceptions only if they are already covered by guard tests.
8. New formula work must go into core/engineering.
9. UI should call core functionality through stable facades/bridges.
10. Engineering outputs must preserve warnings, missing-input semantics, and scope labels.

## Scope Rules

In scope:

- DDR entry and management
- IADC-based operation/time/NPT/cost coding
- Custom operation/time/NPT/cost codes
- Manual drilling data entry
- Excel/CSV report import
- Report analysis
- Operations charts
- Real-time charts
- Engineering calculations
- English UI
- Field/SI unit conversion
- Internal chatbot over DrillMaster’s own local data

Out of scope:

- Drilling Program generation
- Procedure generation
- General drilling AI assistant over external documents
- Web architecture
- PostgreSQL
- Docker
- Unapproved side tools

## Chatbot Rules

The internal chatbot must:

1. Use DrillMaster’s own local data only.
2. Cite source report and date for report-based answers.
3. Never invent numbers.
4. Never calculate engineering values by itself.
5. Call deterministic core functions for calculations.
6. State missing or incomplete data clearly.
7. Keep provider selection replaceable.

## PR Rules

Before making changes, state:

- Affected files
- Database impact
- Dependency impact
- Runtime risk
- Acceptance tests

During implementation:

- Keep PRs small.
- Do not delete existing code without explicit owner approval.
- Freeze out-of-scope code before deletion.
- Do not refactor unrelated code.
- Do not change formatting in unrelated files.
- Do not change packaging unless the mission explicitly asks for it.
- Do not change dependency files unless the mission explicitly asks for it.
- Do not change database schema unless the mission explicitly asks for it.

## License Rules

Allowed for copied code, with copyright and license preserved:

- MIT
- BSD
- Apache

Allowed only as separately installed packages:

- LGPL

Never copy code from:

- GPL
- CC BY-NC
- no-license repositories
- unclear-license repositories

## Testing Rules

For every PR:

1. Add or update tests for the changed behavior.
2. Run the targeted test first.
3. Run the broader relevant test set.
4. Report exact commands and results.
5. If a test cannot be run, explain why.

Recommended commands for this PR:

    python -m pytest tests/test_functions_validation.py -q
    python -m pytest tests -q

## Database Rules

This PR must not change the database.

For any future database work:

- migrations must be additive where possible
- migrations must be idempotent
- migration failure must fail startup safely
- no silent default values should be invented for missing imported drilling data

## Current Mission

For this mission only:

- Add PRODUCT_SCOPE.md
- Add AGENTS.md
- Verify/fix validate_mud_data mud_type behavior
- Add regression tests for validation helpers
- Do not touch unrelated files
