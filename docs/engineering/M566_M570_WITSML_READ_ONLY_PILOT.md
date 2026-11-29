# M566–M570 — WITSML read-only pilot (trajectory)

Label: **PILOT — read-only WITSML 1.4.1.1 trajectory import with review; not real-time, not a certified WITSML
client, not field-accepted.**

## M566 — standards audit

| Item | Finding | Source class |
|---|---|---|
| Version chosen | WITSML 1.4.1.1 Store API (SOAP, `WMLS_GetFromStore`), the version still most commonly offered by stores; data namespace `http://www.witsml.org/schemas/1series` | Energistics certification result pages (public PDFs, e.g. server results listing "Return code +2", `maxReturnNodes`, trajectory tests); primary specification text **not read here** |
| WITSML 2.x / ETP | Not implemented. ETP is a WebSocket streaming protocol, so a real-time claim would need it | design decision |
| Result codes | 1 success; 2 partial success (growing-object data nodes not returned); 1001 / 1002 the same with warnings; < 0 error | secondary: the PDS WITSMLstudio `ErrorCodes.cs` enumeration (public GitHub); equinor witsml-explorer `WitsmlClient.cs` (public GitHub, Apache-2.0) |
| Paging a trajectory | Re-query with `mdMn` from the last station received; the boundary station can repeat, so the client deduplicates it | secondary (as above) plus a conservative reading |
| Licence | No Energistics schema files, WSDL or third-party code are included. Messages are built from the element names only, and the Energistics licence terms were **not reviewed here** | — |
| Store availability | No real store and no credentials were available. Every test uses the SYNTHETIC loopback mock store | — |

Not verified against a primary specification: the exact `mdMn` inclusivity and the `OptionsIn` keywords a given
store accepts. The pilot sends `returnElements=requested` only. Stores differ, and a real-store trial is an owner
step.

## M567 — adapter design (`core/witsml_pilot.py`, `M567 WITSML 1.4.1.1 read-only trajectory pilot v1`)

The pipeline is: UI dialog → `witsml_pilot.fetch` (transport, retry, paging, parsing, validation) → `PilotPreview`
(nothing written) → reviewed `import_preview` → `survey_revisions.save_revision`. The last step creates an
immutable revision with `source_type="witsml"` and a `source_ref` made of the host, the three uids and the payload
SHA-256.

| Safety requirement | Implementation |
|---|---|
| Read-only | only `WMLS_GetFromStore`; no Add/Update/Delete anywhere (test) |
| Auth | HTTP Basic over HTTPS; the password comes from a callable at request time; 401/403 → AUTH, not retried |
| No secrets | password never in the preview, revision, `source_ref`, note, logs or errors (tests scan the revision, the preview, the log capture and an `iterdump` of the database); cleared when the dialog closes; credentials in the URL refused |
| Transport | `https://` only; `http://` only for loopback (mock); user-declared timeout ≤ 120 s |
| Timeout / retry | timeout, connection error and 5xx are retried ≤ `max_retries` (0–5) with a stated backoff; nothing else is retried |
| Pagination | codes 2/1002 re-query from the deepest MD; no progress → PAGINATION error; ≤ 50 pages |
| Dedup | same MD and angles kept once (counted, warned); same MD with other angles refused |
| Schema | DOCTYPE/ENTITY refused before parsing; ≤ 8 MiB; namespace, `version="1.4.1.1"` and one trajectory required; `md`, `incl`, `azi` with `uom` per station |
| Units | MD `m` / `ft`, one per trajectory, converted exactly by the survey service; angles `dega` or `rad` (exact); others refused |
| Wrong well | returned uids must equal the request; a preview is bound to its DrillMaster well; the dialog stays bound when the selection changes |
| References | WITSML `aziRef` must equal the declared reference; no conversion, no inference; the depth datum is declared by the user (P10) |

## M568 — synthetic mock server

`tools/witsml/mock_store.py` serves SYNTHETIC stations: a vertical section to 300 m, then a 3°/30 m build on
azimuth 45°. It binds to loopback only and checks Basic auth. Pages carry code 2 and the boundary station is
re-sent. Faults: 503 bursts, delay, wrong uid, DOCTYPE, stalled paging, mixed units, WITSML error code, azimuth
reference text and data version. It runs standalone for demos (`--port`).

## M569 — preview / import UI

Trajectory tab → Survey revisions → **Import from WITSML (read-only pilot)…** opens `dialogs/witsml_import_dialog.py`
with the store, user, password (masked, never saved), uids, timeout, retries, declared azimuth reference and depth
datum. **Preview (read only)** fills the station table and the summary: label, host, WITSML names, unit, pages,
retries and payload SHA-256. **Import** stays disabled until the review box is ticked, a reference is declared and
a datum entered.

## M570 — evidence

- `tests/test_m566_witsml_pilot.py`: 20 tests over real HTTP to the mock and injected transports.
- `tests/test_m570_witsml_mainwindow_journey.py`: real MainWindow; preview, review, import, and the well switch
  while the dialog is open.
- Mutants WP-*: 15/15 killed.

Limitations: no real store was tested; trajectory objects only (no logs, mud logs or reports); no ETP or real-time;
no certificate pinning beyond the platform's default HTTPS verification; no proxy configuration.


## M603 correction — redirects (credential leak fixed)

The M566 transport used urllib's default opener. That opener follows HTTP 301 / 302 / 303 after a POST as a GET to
any `Location`, copying the `Authorization` header. Reproduced against two loopback servers: the other origin
received the Basic credentials.

Since M603, `witsml_pilot.build_opener()` never follows a redirect: every 3xx is a non-retried TRANSPORT error. It also
uses an explicit verifying TLS context (`ssl.create_default_context()`: chain and host name). The evidence is
`tests/test_m603_witsml_transport_security.py` and mutants WS-* (`tools/quality/mutation_m601_m700.py`). The store URL
must be the final endpoint.
