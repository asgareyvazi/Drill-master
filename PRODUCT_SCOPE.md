# DrillMaster — Product Scope

DrillMaster is a standalone Windows desktop application for drilling operations records, local report analysis, and deterministic engineering calculations.

It is a completely independent product. It must not share code, internal packages, or implementation structure with Prog-Proc or DrillAI.

## Product Type

- Desktop application for Windows
- Python + PySide6
- Single-user local workflow
- Local SQLite database
- Offline-first operation
- Manual and imported drilling data
- Deterministic engineering calculations routed through canonical core engines

## In Scope

- Daily Drilling Report (DDR) entry and management
- IADC-based operation, time, NPT, and cost coding
- User-defined custom operation/time/NPT/cost codes
- Manual data entry
- Excel and CSV import for each well’s drilling reports
- Imported-report review, normalization, validation, and analysis
- Operations charts and real-time drilling charts
- Engineering calculations:
  - Hydraulics
  - Torque & drag
  - Casing
  - Well control
  - Well trajectory
  - Rheology
- Engineering formulas must live in core/engineering only, unless an existing legacy canonical engine is explicitly documented as a temporary migration exception
- English user interface
- Dual unit system:
  - Field units
  - SI units
  - Automatic conversion
- Internal chatbot over DrillMaster’s own data:
  - Search reports
  - Summarize reports
  - Compare wells
  - Answer questions such as when an event happened, how much NPT a well had, and when/where a kick occurred
  - Call deterministic engineering functions when calculations are needed

## Chatbot Rules

The internal chatbot is a data assistant for this application only.

It must follow these rules:

1. The LLM must not invent numbers.
2. The LLM must not calculate engineering or operational totals by itself.
3. Numeric answers must come from stored data, deterministic queries, or core engineering functions.
4. Every answer based on reports must cite the source report and date.
5. Missing or incomplete data must be stated clearly.
6. The provider must remain replaceable:
   - cloud API provider
   - local model provider such as Ollama
7. Provider choice is not finalized in this PR.

## Out of Scope

The following are outside DrillMaster’s scope:

- Drilling Program generation
- Procedure generation
- General drilling industry assistant over external documents
- Web architecture
- PostgreSQL
- Docker
- Cloud-first architecture
- Multi-tenant architecture
- Unapproved side tools such as WITSML, money, perf, privacy, or similar modules unless explicitly approved later

## Product Boundary With Other Products

### Prog-Proc

Prog-Proc owns:

- Drilling Program generation
- Procedure generation
- Procedure templates
- Operational step-by-step procedure authoring
- Program/procedure revision workflows

DrillMaster must not implement those features.

### DrillAI

DrillAI owns:

- General drilling industry AI assistant behavior
- External document assistant behavior
- Cross-document industry knowledge assistant behavior outside DrillMaster’s own local application data

DrillMaster’s chatbot is limited to DrillMaster’s own local data and deterministic application functions.

## Engineering Formula Rule

All engineering formulas must be centralized.

Target rule:

- Formulas live in core/engineering
- UI contains no formulas
- Import/export contains no formulas
- Reports contain no formulas
- Chatbot contains no formulas
- Duplicate formula implementations are not allowed

Existing canonical legacy engines outside core/engineering must be treated as migration exceptions only when they are already guarded by tests. Do not add new formulas outside core/engineering.

## Change Policy

- One small PR per mission
- No code deletion without owner approval
- Out-of-scope modules should be frozen first, not removed
- Deletions happen only in separate approved PRs
- Python version and dependencies must not change without owner approval
- Database schema changes require an explicit migration and owner approval
