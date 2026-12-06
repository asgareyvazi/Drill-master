# DrillMaster — Product-First Engineering Transformation: delivery report

**Historical delivery record.** This document preserves the PF delivery state, evidence and limitations as recorded at
that time. For the current product state, including subsequent Workspace/source-freshness work, see
`docs/engineering/DRILLMASTER_MASTER_CAPABILITY_STATUS_EN.md` and its Persian counterpart.

**Verdict: PARTIAL** (§H). **Product label: PARTIAL — UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED.**

| | |
|---|---|
| Branch | `arena/72010272-drill-master` |
| Start | `2b5deb9` (M601–M700 tip) |
| Protected refs | `drill-Master`, `main` — untouched; protected stays at `e3fa42a` |
| Owner gates | P1–P19 unapproved; `OWNER_APPROVALS` empty |
| Pins | PySide6 / shiboken6 6.8.1.1; `core.qt_gc` kept |
| Companion documents | `docs/engineering/DRILLMASTER_PRODUCT_CAPABILITY_CATALOGUE_PF.md` (30 product areas × 14 fields; "A-n" below); `docs/engineering/DRILLMASTER_PRODUCT_ROADMAP_PF.md` (six buckets) |

## A. Product improvements (what an engineer can now do in the GUI)

1. **A well context that is always right** (Phase 1; A-1, A-2)
   - A context bar above every tab (21/21, was 10/21) names the selected well, or states that a tab is global.
   - Planning, Equipment and Trajectory no longer show the previous well after a new well is created.
   - Opening Daily Report for a well without sections no longer raises a modal. It shows an inline status and a
     "Create section…" action.
   - The launch probe (`tools/dev/launch_probe.py`) starts the real app and checks every tab: 21 tabs, 630 buttons,
     **0 dead controls**, 0 modals during navigation.
2. **Usable at enlarged font** (U-1, O-8; A-3)
   - W13 text now follows the application font. At 1.8× its width went 1188 → 1685 px: the text grows instead of
     staying small.
   - Calc History at 1.8× fits 1920 px. Its width went 2076 → 1466 px, and the large-font budget was **lowered**
     to match.
3. **WITSML pilot protected against DNS rebinding** (O-1; A-8)
   - The host is resolved once; private-scope, link-local, multicast and reserved answers are refused.
   - Every page is pinned to that address, TLS is verified against the host name, and environment proxies are ignored.
4. **One well workspace** (Phase 2; A-4)
   - **Well Info › Well workspace** shows 9 areas, each OK / ATTENTION / EMPTY with an Open action: sections,
     daily reports, survey, architecture, directional plans, stored calculations, data quality, linked documents,
     operational programs.
   - EMPTY means "not recorded"; it is never shown as zero quality.
5. **Visible source changes, never silent recalculation** (Phase 2; A-5, A-28)
   - Calc History has a **Sources** column: CURRENT / SOURCE CHANGED / SOURCE MISSING / NOT LINKED, with the
     revision used and the newest revision.
   - Re-running stays an explicit action and creates a new linked record.
6. **Defect fixed: `MainWindow.current_well`** (Phase 2; A-2, A-23)
   - It did not follow tree, dashboard or picker selection, so Data Quality, Import Review and Well Plan answered
     "Select a well first" while the context bar named the well.
   - Reproduced by a regression test that fails on the old code; fixed; re-run; pushed.
7. **Wellbore stability, new** (Phase 9; A-17)
   - **Planning › Wellbore Stability** gives a vertical-well Kirsch + Mohr-Coulomb mud-weight window (SCREENING),
     with a single-depth mode and a **depth-profile** mode.
   - Profile input is a pasted or typed table; each row is evaluated independently with no interpolation, and a
     depth plot is drawn.
   - The output names the narrowest window, the depths with no window, and the depths where the planned mud weight
     is outside the window.
   - Results are saved to the well, re-checked in Calc History (MATCH / DIFFERENT per depth) and re-run as a
     linked case.
8. **Stale calculations in operational programs** (Phase 16; A-25)
   - A step's reference cell shows why it blocks: the reason is in the tooltip and the cell is amber.
   - **"Update stale references..."** proposes the newest CURRENT successor (derived from the referenced case, at
     any depth, or a newer case of the same calculator). It replaces only on confirmation, and the change is kept
     only by saving a new revision.
   - When there is no current successor, it says a re-run is needed.
   - Well Info flags any program, **including an Approved one**, that relies on a superseded result.

## B. Integration (UI → service → canonical engine → result → persistence / provenance → views / reports)

| Capability | UI | Service / engine (one canonical) | Persistence and provenance | Replay / freshness |
|---|---|---|---|---|
| Context bar | `ui/well_context_bar.py` | `core/selection_manager.py` | – | – |
| Well workspace | `tabs/well_workspace_panel.py` in Well Info | `core/well_workspace.py` (read-only; uses `source_freshness`, `data_quality_workspace`, `procedure_program`) | reads only | navigates through `MainWindow.open_workspace_target` |
| Sources column | `tabs/calculation_history_tab.py` | `core/source_freshness.py` | reads `survey_revisions`, `well_architecture_revisions` | never recalculates |
| Wellbore stability | `tabs/wellbore_stability_panel.py` (no equations) | `core/wellbore_stability.py` → `EngineeringResult` | `calculation_cases` (method id and version, inputs, results, well) | Calc History re-check and linked re-run |
| Program staleness | `dialogs/procedure_program_dialog.py` | `core/procedure_program.py` (`evaluate_reference`, `suggested_replacement`, `replace_reference`, `program_reference_summary`) | insert-only program revisions | readiness gate blocks submit / approve |

**Not wired, on purpose.** `core/mud_ledger.py`, `core/profile_import_engine.py`, `core/ai_tools.py`,
`core/rag_search.py` and `core/witsml_import.py` cannot be reached from the UI. Each overlaps an existing canonical
path, so wiring it would create a second engine; the roadmap (bucket 2) lists them for retirement. This is a static
reachability finding; the overlap was reviewed only from module docstrings and importers.

## C. Reference projects

The classification of all 50 reference repositories is maintained in
`docs/engineering/OPEN_SOURCE_ADOPTION_REGISTER.md` (table), with attributions in `THIRD_PARTY_NOTICES.md`.

| Classification | Repositories |
|---|---|
| **REUSE ALGORITHM** (attributed) | `jonnymaserati/welleng` (Apache-2.0, at `d29adf9`), anti-collision / minimum-curvature reference; `wjwhitmire/cement-calc` (MIT, at `2a61450`), cement worksheet reference |
| **OWNER REVIEW REQUIRED** (LGPL-3.0, P3: not used) | `pro-well-plan/pwptemp`, `pro-well-plan/torque_drag` |
| **REJECT** | `ejbo2001/3D-directional-drilling-engine` (GPL-3.0); `kcabrera-oil-gas/drilling-optimization`, `poetabdullah/DrillSense`, `imadeddinedjekoune/DrillAR-Sonatrach`, `DrillerDB/drillerdb-mcp`, `api-evangelist/national-oilwell-varco` (licence / content unsuitable); `nmamzada/drilling-report-database` (NOASSERTION) |
| **INSPIRE ONLY** (no code copied) | all others, including `almasovAzad/Wellbore_Stability` and `NajafiIB/wellbore-stability-model-selector` for P9 |

**PF adopted no new third-party code.** The P9 engine is an own implementation of textbook equations (Kirsch 1898;
Jaeger, Cook & Zimmerman 2007 §8; Zoback 2007 §6; Fjær et al. 2008 §4). It is verified against plane elasticity
itself, not against a transcription. Licences were taken from the register, which recorded them from each
repository's source; they were not re-fetched in PF.

## D. Limitations, findings and blocked items

- **Not acceptance**
  - Nothing has Windows-desktop (P17), real-DDR or field acceptance.
  - Every GUI test ran offscreen on Linux with headless stub libraries (`tools/dev/headless_qt_stubs.py`, sandbox
    only).
- **Screening labels**
  - Wellbore stability, hydraulics, surge / swab, T&D and anti-collision stay SCREENING.
  - Cement stays WORKSHEET. Well control stays "TRAINING AID — NOT FOR OPERATIONAL USE".
  - Soft-string is not stiff-string. Centre-line distance is not a separation factor.
- **Blocked:** O-2 XSD validation (licence / dependency); turbulent, rotating and transient surge (source); Erge
  coefficients NOT VERIFIED; M637 data (licence); the tubular dataset (licence); deviated-well stability (source /
  owner); ISCWSA / SF (P19); the temperature model (LGPL). Details are in the roadmap, buckets 4–6.
- **PF-F1.** W14 `evaluate_reference` treats any newer survey or architecture revision **of the well** as STALE.
  `source_freshness` treats only revisions in the same wellbore lineage as SOURCE CHANGED. The W14 check is
  stricter, which is safe, but a sibling-wellbore revision blocks a program. This needs an owner decision (roadmap,
  bucket 2); the behaviour was not changed.
- **Exception-scan finding.** The new profile panel added one unexplained `except ValueError` (tabs 1 > 0; total
  84 > 83).
  - The gate caught it, and the line now has a `# silent-ok:` reason.
  - The ceiling (83 total, 81 core, 0 in tabs) was **not** raised.
- **Sandbox resets.** Two resets happened during this work, both by the sandbox clock on 2026-12-01.
  - Each time HEAD reverted to `4336ea3`, the upstream was lost, and the venv and Qt stubs were wiped.
  - Each time the work was backed up (`/home/user/recovery_20261013/`), fetched and compared, then realigned with
    the guarded `update-ref` + `read-tree`. No work was lost; there was no mixed reset or force operation.
- **Clock.** The sandbox clock reads 2026-12-01, which is what the commit dates show. The session date stated by
  the environment is 2026-10-13.
- **CI finding PF-F2 (fixed).** The full Source gate on `d54a87e` (3.11 job `142548566405`) failed: 6722
  passed, 4 skipped, **1 failed, 1 error**. Both were defects in PF's own Phase 2 / Phase 9 commits that the
  targeted local runs had not covered.
  - `test_source_freshness_p2` used the pytest-qt `qapp` fixture. pytest-qt is in the sandbox venv but not in the
    CI lock. The test now uses the repository's module `QApplication` fixture, and pytest-qt was removed from the
    sandbox venv so local runs match CI.
  - `test_m488` requires every "calculation case service" catalogue entry to have a `history_replay` adapter. The
    P9 entry had been filed there, but P9 re-checks through its own Calc History path. It is now catalogued under
    its own source ("wellbore stability"), with behaviour unchanged.
  - No test, assertion or threshold was changed. The fix was then verified locally with the full suite (§E).
- **D88.** Earlier 3.12-coverage timeouts (`2b5deb9`, `cf91c13`, `3026cc7`) remain historical evidence and were
  not re-labelled. The full Source gate for `d61624e` was green, 3.12 included (46 min). On `d54a87e`, 3.12 **and 3.13** reached the
  1 h limit. D88 is therefore still active and intermittent, and it now affects 3.13 as well (§E). The timeout, workflow, matrix
  and coverage were not changed.

## E. Tests

**Local, PF tests** (Linux offscreen, Python 3.11.2): `tests/test_phase1_well_context.py`,
`test_phase1_launch_probe.py`, `test_phase1_shell_repairs.py`, `test_wellbore_stability_p9.py`,
`test_wellbore_stability_gui_p9.py`, `test_source_freshness_p2.py`, `test_well_workspace_p2.py`,
`test_procedure_stale_p16.py`. Result: **132 passed**, run on tree `2743eb9` plus documentation only.

**Local, gates after Phase 16:** exception scan, m112 dependency audit, m113 constants, m119 adversarial, m192
densities, m473 mutation anchors, m571 integrity sweep, m694 method registry, m75 engine inventory, phase-1 launch
probe, m687 DB back-compat, m675, m684, plus the W14 suites m665 and m672 and the workspace suite: all EXIT 0.

**Other checks:**
- Ruff on the changed files shows no new findings (the tree has 99 pre-existing errors elsewhere).
- Privacy check: 2073 files, 0 findings. Inventories were regenerated with `--write`.

**Oracles** (expected values come from outside the code under test):
- P9: equilibrium, compatibility and boundary conditions of the Kirsch field, plus hand-calculated limits (38, 42,
  53.6873, 39 MPa; 34.323275 MPa per SG at 3500 m).
- Phase 2 and 16: expected ids are records the test itself seeded, chosen by the written rule.

**Exact-SHA CI** (GitHub Actions; a later push cancels runs still in flight):

| Commit | Windows release validation | Source release gate (3.11 / 3.12 / 3.13) |
|---|---|---|
| `67bc551` | `46591967960` **success** | `46591967978` cancelled by a push |
| `9f1f775` | `46596359405` cancelled | `46596359408` cancelled |
| `d61624e` | `46598404135` **success** | `46598404193` **success**, all three jobs (3.12 job `142473306154`, 46 min) |
| `43e0425` | `46610904379` cancelled | `46610904455` cancelled |
| `68bc5a4` | `46611850582` **success** | `46611850569` cancelled |
| `88899bf` | `46616917589` cancelled | `46616917578` cancelled |
| `8709b47` | `46617796372` cancelled | `46617796379` was in progress when this file was written |
| `2743eb9` | `46619647694` in progress | `46619647787` pending |
| `d54a87e` | `46620424903` **success** | `46620424920`: 3.11 **failure** (job `142548566405`; 1 failed, 1 error; PF-F2, §D); 3.13 (job `142548566681`) and 3.12 (job `142548566992`) **TIMEOUT** at the 1 h job limit (D88; not a pass) |
| the PF-F2 fix commit | reported in the chat delivery message (a file cannot name its own commit) | same |

**Historical:**
- M700 tip `2b5deb9`: Windows `46386001520` success; Source `46386001297` 3.11 and 3.13 success, **3.12-coverage
  TIMEOUT** (job `141736357214`).
- `cf91c13`: 3.12 TIMEOUT ×2.
- Full suite at `e8586b5`: 6581 passed, 4 skipped.

**Local full suite** (tree with the PF-F2 fix; 6728 tests collected). Every test file was executed; **0 failed**,
4 skipped (the same 4 as CI).
- A single-process run reached 68 % (4622 passed, 2 skipped) and then stalled while building a MainWindow. The
  process RSS was 3.8 GB of the sandbox's 3.9 GB, so this was a memory limit of the sandbox, not a test failure.
- The rest, from `tests/test_m67_calculation_history.py` on, ran in 4 separate processes: 539 + 513 + 527 + 525
  passed, 2 skipped, 2 errors.
- Both errors were in `tests/test_release_boundary_imports.py`: the sandbox venv lacked `build` (CI installs
  `build==1.6.1`). After installing it, the file passed 3 / 3.
- The two tests that failed in CI on `d54a87e` were also run directly, together with every test that references
  the method catalogue: 362 passed.

**NOT RUN:**
- Real DDR ×2 and MinerU (skipped by design).
- The Windows bundle on a desktop; Windows desktop acceptance (P17).
- Field use.

## F. Git

**Commits after `2b5deb9`**, forward-only and fast-forward pushed. Each was verified with `git ls-remote` equal to
HEAD.

| Commit | Change |
|---|---|
| `67bc551` | Phase 1: U-1, O-8 (budget 2076 → 1466), O-1 |
| `9f1f775` | Phase 1: context bar, no modal on tab open, launch probe |
| `d61624e` | Stale well pickers fixed |
| `43e0425` | Phase 9: wellbore-stability mud-weight window |
| `68bc5a4` | Phase 2: source freshness (Sources column) |
| `88899bf` | Phase 2: Well workspace; `current_well` fix |
| `8709b47` | Phase 9: depth profile |
| `2743eb9` | Phase 16: stale program references; PF catalogue |
| `d54a87e` | this report and the roadmap |
| next commit | PF-F2 fix (test fixture, P9 catalogue source) and report update |

**What was never done:** force-push, amend, history rewrite, merge, PR, branch or tag deletion, dependency upgrade,
or protected-ref change. The final `git status`, porcelain v2, stash, worktree, `rev-parse` and `ls-remote` outputs
are published in the delivery message.

## G. Links

- Branch: https://github.com/asgareyvazi/Drill-master/tree/arena/72010272-drill-master
- Commits: `https://github.com/asgareyvazi/Drill-master/commit/<sha>` for each SHA in §F
- CI runs: `https://github.com/asgareyvazi/Drill-master/actions/runs/<run id>` for each id in §E

### Local-run guide (short)

```bash
git clone https://github.com/asgareyvazi/Drill-master.git && cd Drill-master
git checkout arena/72010272-drill-master
python -m venv .venv
. .venv/bin/activate                 # Windows: .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-lock.txt
python -m app                        # or: python run.py
# tests (developer):
python -m pip install pytest==9.1.1 ruff==0.16.6
QT_QPA_PLATFORM=offscreen DRILLMASTER_ENV=test python -m pytest -q tests/test_procedure_stale_p16.py
```

**To try the PF features:**
1. Select a well in the tree. The context bar names it.
2. Open **Well Info**: the workspace table is at the top. Select a row and press **Open**.
3. Open **Planning › 🪨 Wellbore Stability**. Choose Single depth or Depth profile, paste rows, then **Save** to the
   well.
4. Open **Calc History**: see the Sources column, then Re-check and Re-run.
5. Open **Procedures › Revisioned program (v2)…**: link a case to a step. When a newer case exists, press **Update
   stale references…**.

## H. Verdict

**PARTIAL.** Delivered as integrated GUI capability on synthetic data:
- Phase 1, except O-2;
- Phase 2: workspace and freshness;
- Phase 9: single depth and profile;
- Phase 16: staleness.

Phases 3–8, 10–15 and 17–19 rest on the earlier M1–M700 capability and were **not** extended in PF. Their gaps are
itemised in the roadmap (buckets 2–6). No owner approval, desktop acceptance or field acceptance exists. The latest
commits' CI was still running when this file was written. A CI timeout would never count as a pass.
