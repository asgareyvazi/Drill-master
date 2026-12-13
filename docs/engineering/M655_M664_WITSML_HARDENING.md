# M655–M664 — WITSML pilot hardening (read-only, SYNTHETIC, loopback mock only)

Status: **IMPLEMENTED — PARTIALLY QUALIFIED (pilot)**. The pilot was tested against the SYNTHETIC adversarial mock
store `tools/witsml/mock_store.py` over real loopback HTTP. **No real WITSML store, well or credential was
contacted or used.** This work does not field-accept the pilot and makes no claim of interoperability with any vendor
store. The label stays `PARTIAL — UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED`.

Date (UTC): 2026-11-29. Base: `2947164`.

## 1. Threat review (M655–M657)

| Area | Before M655 | Evidence | Result |
|---|---|---|---|
| Redirects (cross-host, cross-port, HTTPS→HTTP) | **every 3xx refused** (`_RefuseRedirect`), so credentials never follow a redirect (F-1 fix in M601) | `test_m603` (redirect leak, same-origin and upgrade redirects also refused, no retry) | unchanged; no redirects at all is the strictest policy |
| TLS | `ssl.create_default_context()` (verifies the certificate and the host name); HTTPS required except for loopback | `test_m603` untrusted certificate refused | unchanged |
| Timeouts / retries | timeout ≤ 120 s, retries 0–5, only TIMEOUT/TRANSPORT retried, 401/403 not retried | `test_m566` | unchanged |
| Credentials | the password is held by a callable and never stored; credentials in the URL are refused; `source_ref` = host, uids and SHA only | `test_m566` (repr, logs, full SQLite dump), `test_m570` (dialog clears the field) | extended: every M655 refusal, the dialog status and summary, the preview and a full DB dump are checked against a canary password |
| SSRF | none | — | **M659**: refuse IP literals that are link-local (169.254.0.0/16 incl. cloud metadata, fe80::/10), unspecified, multicast or reserved |
| XML entities | byte pattern `<!DOCTYPE` / `<!ENTITY` | — | **defect M658-a** (below) |
| XML depth | unbounded | — | **defect M658-c** (below) |
| Namespace | the root and the elements read must be in the 1.4.1.1 namespace | — | **defect M658-b** (below) |
| Station integrity | MD/angles numeric; inc 0–180 and azimuth normalisation enforced only at save time by `survey_revisions` | — | **M662**: refused (or warned) already in the preview |
| Paging | result 2/1002 → re-query from `mdMn`; no-progress page refused; ≤ 50 pages; mixed units, wrong well and aziRef change between pages refused | `test_m566` | unchanged; the preview is built only after the last page. A failure in the middle of a read writes nothing (new test) |
| Replay | the same payload could be imported repeatedly | — | **defect M661** (below) |

## 2. Defects reproduced and fixed (M658–M662)

Each defect was reproduced on the pre-M655 code and has a regression test. The OLD/NEW comparison is in
`docs/mission-reports/m601-m700-evidence/m663_witsml_adversarial.txt`.

| ID | Defect (old behaviour) | Fix | Regression test |
|---|---|---|---|
| M658-a | A **UTF-16** SOAP response with `<!DOCTYPE e [<!ENTITY evil "77.0">]>` passed the byte-pattern check (UTF-16 bytes do not match `rb"<!DOCTYPE"`). The internal entity **rewrote the first station's inclination from 0 to 77°** and the preview was accepted (single page). | `_prescan`: an expat pass before the tree is built; the DOCTYPE and entity handlers refuse in any encoding | `test_adversarial_store_responses_are_refused…[utf16_entity]` (single page and paged) |
| M658-b | A `trajectoryStation` in a foreign namespace was **silently skipped**, giving a partial trajectory (22 of 25 stations accepted) | every element whose local name is in `DATA_ELEMENTS` must be in the 1.4.1.1 namespace; otherwise SCHEMA refusal | `…[foreign_station]`, `test_data_element_without_namespace_is_refused` |
| M658-c | 5000-level element nesting was accepted (resource exhaustion; a 50 000-level nest was also parsed) | `MAX_XML_DEPTH = 64` checked in the expat pass | `…[deep_nesting]` (5000 and 70); 40 is still accepted |
| M662 | An inclination of 200° reached the preview (refused only later, at save time) | negative MD or inclination outside 0–180 → INTEGRITY refusal in the preview; azimuth outside 0–360 → preview warning (normalised by the survey import, as before) | `…[bad_incl]`, `test_azimuth_outside_0_360_is_a_preview_warning` |
| M661 | Importing the same payload 3× created 3 revisions (`initial`, `initial`, `replace`) | `import_preview` refuses (REPLAY) when a `witsml` revision of the same well already ends with the same payload SHA-256 in its `source_ref`; nothing is written. A changed payload is still imported | `test_a_replayed_import_is_refused_and_a_changed_payload_is_not`, UI journey |
| M659 | No SSRF policy | IP-literal policy (CONFIG refusal) | `test_ssrf_ip_literals_are_refused`, `test_ordinary_store_urls_still_pass` |

New error categories: `INTEGRITY` and `REPLAY`.

## 3. Decisions and limits

* **Private addresses stay allowed** (10/8, 172.16/12, 192.168/16, fc00::/7). On-premises WITSML stores normally
  run on private networks; refusing them would make the pilot unusable. Only link-local, unspecified, multicast
  and reserved IP literals are refused.
* **Host names are not resolved by the pilot.** A name that resolves to a metadata or link-local address is **not**
  detected, so there is **no DNS-rebinding defence**. The minimum to close this gap is to resolve once, pin the
  address for the connection, and apply the same policy. That needs an owner decision on whether to keep the default
  `urllib` opener. Recorded as an open item; not claimed.
* Replay detection is per well and keyed on the exact payload bytes. The same stations with different paging
  produce a different SHA and are treated as a new payload (by design: the bytes are the provenance).
* Redirects stay refused; this is stricter than same-origin following.
* The pilot is read-only (`WMLS_GetFromStore` only) and is not real-time.

## 4. Adversarial mock store (M663)

New `MockStore` faults: `utf16_entity`, `foreign_station`, `deep_nesting=<n>`, `bad_incl=<index>` and
`error_on_page=<n>` (WITSML −999 in the middle of a paged read). All data are SYNTHETIC.

## 5. UI journey (M664)

`test_m655::test_ui_journey_adversarial_then_good_then_replay` drives `WitsmlImportDialog` (Linux offscreen Qt):

1. The adversarial store gives "Not previewed: SCHEMA …"; the table is empty, Import is disabled and no password
   appears in the dialog.
2. The good store gives a 25-row preview; after review and the declared references, one revision is imported.
3. The same payload is fetched again: "Not imported: REPLAY …" and still one revision.
4. The password field is cleared on close.

The MainWindow route stays covered by `test_m570`. This is not Windows desktop acceptance.

## 6. Verification

* WITSML tests: `test_m655` (23) + `test_m566` (20) + `test_m603` (11) + `test_m570` (1) = 55 passed.
* Mutation (`tools/quality/mutation_m601_m700.py`), 6 new mutants, all KILLED: `WS-prescan-off`,
  `WS-depth-unbounded`, `WS-namespace-skipped`, `WS-integrity-off`, `WS-replay-allowed`, `WS-ssrf-literals`.
* Exception scan unchanged (83 total / 81 core): `_loopback` now reuses `_ip_literal`, so no handler was added.

## 7. Not done / not claimed

* No real store was contacted; the pilot has no interoperability or field acceptance.
* No DNS-rebinding or resolved-address SSRF defence (see §3).
* No XSD validation against the Energistics schema (the schema files' licence was not reviewed). The checks are
  structural.
* WITSML 2.x / ETP are not implemented.
