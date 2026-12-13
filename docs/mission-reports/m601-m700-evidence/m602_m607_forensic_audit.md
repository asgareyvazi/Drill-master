# M602–M607 — forensic audit of M521–M600, test-quality review, catalogue reconciliation, final-SHA CI

Audited tree: `36813e7a99b4a2b423cbed2904dcaac3956dbfcf` (the M600 tip). Method: read the code, trace from the UI entry
point through the services to persistence / replay, and reproduce suspected defects before classifying them. Commit
messages were not taken as evidence.

## M602 — commit reconstruction (`1ab35e1` → `36813e7`)

| Commit | Parent | Code changed (lines in diff) | Missions |
|---|---|---|---|
| `43ee98f` | `1ab35e1` | `core/hydraulics_hb_annulus_exact.py` 324, `history_replay` 2, `hydraulics_hb_slot` 8 (record text only), `method_catalogue` 10, `engineering_service_dialog` 11, `w13_Engineering_Calculator` 12; tests m538 / m540 / m541; benchmark m538; mutation tool | M521–M545 |
| `f1c23ea` | `43ee98f` | `citation_passage` 44, `citation_record_v2` 138, `eowr_consistency` 363, `report_engine` 6, `report_provenance` 8, `documents_tab` 56; tests m546 / m550 / m551 / m555 | M546–M555 |
| `0f5a817` | `f1c23ea` | `drilloff_diagnostics` 173, `drilloff_robust` 3; test m556; benchmark m559 | M556–M560 |
| `be4ad93` | `0f5a817` | `eowr_consistency` 2 (silent-ok marker) | M555 fix |
| `61211ca` | `be4ad93` | `tools/quality/m561_ci_ledger.py` 163; test m561; ledger evidence | M561–M565 |
| `dbe7626` | `61211ca` | `witsml_pilot` 415, `witsml_import_dialog` 149, `survey_revision_panel` 22, `tools/witsml/mock_store` 160, `integrity_sweep` 90, `calculation_history_tab` 26; tests m566 / m570 / m571 | M566–M575 |
| `8585a0c` | `dbe7626` | tests m473 / m488 (lists only); documents | M576–M581 |
| `36813e7` | `8585a0c` | documents and evidence only | M596–M600 |

`61211ca`, `dbe7626` and `8585a0c` are the re-commits of the four local commits lost in the M581 sandbox reset
(recorded in the M600 report). Their content was checked file by file against the surviving working tree at the time.

### Crosswalk (mission → requirement → implementation → UI → persistence → replay → test → mutation/benchmark → state)

| Mission | Requirement | Implementation | UI entry point | Persistence | Replay | Tests | Mutation / benchmark | State after audit |
|---|---|---|---|---|---|---|---|---|
| M536–M540 | exact laminar HB concentric annulus | `hydraulics_hb_annulus_exact` (`m538.hb_annulus_exact` v1) | W13 hydraulics › "HB Annulus exact (laminar)" | `calculation_cases` with inputs SHA-256 | `history_replay.SERVICE_MODULES` | m538 (18), m540 journey | EX/HB/HR/W13/ESD 20; benchmark 14/14 | confirmed |
| M541–M545 | Erge record names both papers | `hydraulics_hb_slot` record text | – | – | – | m541 | 2 | confirmed (coefficients still NOT VERIFIED) |
| M546–M550 | citation v2 (content hash, passage identity) | `citation_record_v2`, `citation_passage` | Documents › "Save as v2" | file (`.citations.json` v2) | reader verifies on open | m546 (11), m550 journey | CR2/CP/DT 11 | confirmed |
| M551–M555 | non-destructive EOWR consistency | `eowr_consistency` (8 rules) | Report Center EOWR (HTML / Excel / manifest) | none (report only) | – | m551 (11), m555 journey | EC/RE/RP 12 | confirmed; independent rule review is M675 |
| M556–M560 | drill-off diagnostics | `drilloff_diagnostics` via `drilloff_robust.summary_lines` | W13 bit › "Drill-off robust (L1) line…" (summary) | not stored (by design) | M475 replay unchanged | m556 (10) | DD 8; benchmark m559 14/14 | confirmed (the "shown in W13" claim holds through the summary path) |
| M561–M565 | CI reliability ledger | `tools/quality/m561_ci_ledger.py` | developer tool | evidence JSON | – | m561 (3) | – | confirmed |
| M566–M570 | WITSML read-only trajectory pilot | `witsml_pilot`, `witsml_import_dialog`, mock store | Survey revision panel › "WITSML import…" | survey revision (with `source_ref` + SHA-256) | revision replay | m566 (12 functions / 20 cases), m570 journey | WP 15 | **defect F-1 found and fixed (below)** |
| M571–M575 | per-well integrity sweep | `integrity_sweep` | History tab › "Re-check all records of this well" | none (read-only) | uses `recalculate_entry` | m571 (7) | IS 6 | confirmed; documentation gap F-2 |
| M576–M600 | governance, catalogue, roadmap, report | documents | – | – | – | m473 / m488 lists | – | wording gaps F-3, F-4 |

## M603 — implementation findings

| # | Finding | Evidence | Action |
|---|---|---|---|
| **F-1** | **WITSML credential leak through a redirect (M566 defect).** `http_transport` used `urllib.request.urlopen`. For a POST, urllib's default `HTTPRedirectHandler` follows 301 / 302 / 303 as a GET to any `Location` and copies the request headers, including `Authorization: Basic …`. A store, or anything answering at its address, could therefore send the credentials to another host, port or an `http://` downgrade. 307 / 308 were already refused (urllib raises for a POST). | Reproduced with two loopback servers: for 301 / 302 / 303 the other-origin server received `GET /steal` with `Authorization: Basic c3luOnB3` (synthetic `syn:pw`). | **Fixed**: `witsml_pilot.build_opener()` (a redirect handler that never follows, plus an explicit `ssl.create_default_context()`). Every 3xx is a non-retried TRANSPORT error that names the redirect, and the credentials never leave. Regression `tests/test_m603_witsml_transport_security.py` covers 5 redirect codes, same-origin / upgrade / downgrade, fetch with no retry, the opener's TLS settings and an untrusted self-signed HTTPS server. Mutants WS-* 4/4 KILLED. |
| F-2 | The integrity sweep loads records **newest first**, so a capped sweep (default 500) leaves the **oldest** records unchecked. The report says TRUNCATED with checked / total, but the M571 document did not say which records are skipped. | `calculation_history.load_history` docstring "newest first"; `integrity_sweep.sweep` slices with `limit`. | Documented now; the export (M678) states it. Semantics unchanged. |
| F-3 | M520 / M600 wording "P10: no datum / CRS conversion exists" is imprecise. `survey.azimuth_transform` (declination / grid convergence) and `survey.datum_transform` (vertical datum shift) **are implemented**, but only with **explicit user-declared values, a stated source and a new revision**. There is no inference and no geodetic CRS / projection transform. | `core/method_catalogue.py` entries; `core/survey_revisions.azimuth_correction`, `transform_revision`. | The M700 catalogue states the precise scope. P10 is unchanged (no inference, no automatic conversion, no CRS). |
| F-4 | The M600 report could not contain the CI result of its own commit. | – | Addendum in the M600 report (M606 / M607, below). |

Other items checked and **found consistent**:

- Isolation: the integrity sweep refuses a record of another well before replay.
- Truncation: COUNT and LOAD use the same filters, so TRUNCATED is computed consistently.
- WITSML pilot: the password callable is only read inside the request; no `logging` call receives the password.
- Citation v2: the document hash is computed from library bytes (`hashlib` over the file), and symlinks are refused.
- No dead UI control was found among the M521–M600 additions: each button reaches its service in a MainWindow
  journey (m540, m550, m555, m570) or a widget test (m571).

## M604 — test-quality review (M521–M600 test files)

| File | Tests / asserts | Independent oracle? | Notes |
|---|---|---|---|
| m538 | 18 / 38 | yes: Lamb's Newtonian annulus (closed form) and the M416 slot method for κ ≥ 0.3 | dimensional and limit cases covered |
| m546 | 11 / 36 | yes: hashes recomputed from the bytes written in the test | tamper, symlink, v1 compatibility |
| m551 | 11 / 26 | yes: hand-built synthetic DDR rows with known inconsistencies | midnight wrap, multiple wellbores and sidetrack are reviewed in M675 |
| m556 | 10 / 29 | yes: constructed L1 ties with a known null vector | – |
| m561 | 3 / 6 | positive control (`45384695412`) | thin, but the ledger is a reporting tool |
| m566 | 12 / 24 (20 cases) | synthetic store with declared stations | redirects were **not** covered → F-1 |
| m571 | 7 / 30 | database dump equality (read-only); a tampered value | – |

A pattern scan (`or True`, `assert True`, `if hasattr`, bare `except: pass`, very loose `approx`) found no
tautological assertion in these files. The gap found is a **missing case** (redirects), not a weak assertion. It is
closed by the new test file and its mutants.

## M605 — catalogue reconciliation (two different inventories)

* **Capability catalogue M600: 55 product domains.** These are user-facing areas such as "Calculation history replay"
  or "WITSML pilot".
* **Method catalogue (`core.method_catalogue.catalogue()`): 68 method entries.** These are computational methods by
  registry: engine 10, calculator contract 23 (+1 legacy version), calculator without contract 4 (NOT SUPPORTED
  entries), calculation case service 14, specialist registry 4, survey revisions 3, plan designer 3, well
  architecture 2, trajectory compare 1, cost 1, operational analysis 1, operational time 1.
* The two counts are not comparable and are kept separate. One domain may hold many methods; for example, W13
  calculator classifications (domain 34) map to the 24 calculator-contract rows.
* Methods with no UI path: `thermal.wellbore_temperature` and `wellpath.iscwsa_error_model` (OWNER REVIEW REQUIRED)
  and `tnd.stiff_string` (NOT IMPLEMENTED). This is correct and intended, because they are registry placeholders. The
  4 `w13.unsupported.*` rows are labelled NOT SUPPORTED in the W13 UI. No IMPLEMENTED method lacks a UI module
  reference.
* `OWNER_APPROVALS` is empty, and 68 of 68 rows are NOT APPROVED.

## M606 — exact-SHA CI classification (API values; attempt numbers from `run_attempt`)

| SHA | Workflow | Run | Attempt | Conclusion | Jobs |
|---|---|---|---|---|---|
| **`36813e7` (M600 tip)** | Source release gate | `46233143718` | 1 | **success** | 3.11 success (54m30s), 3.12-coverage success (52m51s), 3.13 success (45m29s) |
| **`36813e7`** | Windows release validation | `46233143731` | 1 | **success** | windows-release success (30m06s) |
| `8585a0c` | Source release gate | `46228490850` | 1 | cancelled | 3.11 success (57m50s), **3.12 TIMEOUT** (60 min), 3.13 success (59m46s) |
| `8585a0c` | Windows | `46228490830` | 1 | success | 36m23s |
| `be4ad93` | Source release gate | `46145318720` | 1 | cancelled | 3.11 success (42m04s), 3.12 success (59m00s), **3.13 TIMEOUT** (60 min) |
| `be4ad93` | Windows | `46145318773` | 1 | success | 33m23s |

- **The M600 tip `36813e7` is green on every required job.**
- The timeouts at `be4ad93` and `8585a0c` remain historical facts and are not rewritten.
- **D88 stays an active risk.** Three legs ran above 57 min within 24 h; one recurrence would turn a tip red again.

## M607 — corrections applied

1. An M606 addendum was added at the end of `M521_M600_INTEGRATED_ENGINEERING_DELIVERY_REPORT.md`. The original text is
   kept unchanged.
2. `docs/engineering/M566_M570_WITSML_READ_ONLY_PILOT.md` records F-1 and its fix.
3. `docs/engineering/M571_M575_INTEGRITY_SWEEP.md` records F-2 (newest first; the oldest records are skipped when
   capped).
4. F-3 is corrected in the M700 catalogue. The M600 catalogue stays the M600 record.
