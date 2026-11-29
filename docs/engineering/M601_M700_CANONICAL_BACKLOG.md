# M601–M700 canonical backlog

Start SHA `36813e7` (M600 final). Product label: PARTIAL — UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED.
M504–M520 stay RESERVED (never completed). No owner decision P1–P19 is approved; `OWNER_APPROVALS` stays empty.

Columns: ID · origin · missions · source · scope · depends · data · licence · owner gate · safety · status ·
acceptance · evidence. Status values: DONE (stated synthetic scope), PARTIAL, BLOCKED, OPEN, OWNER-PENDING,
PACKAGE-ONLY. The status column is final for M700. The integrated report has the commit SHAs and CI runs.

| ID | Origin | Missions | Source | Scope | Depends | Data | Licence | Owner gate | Safety | Status | Acceptance | Evidence |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| B-01 Live baseline | M601 | M601 | git / gh | SHA, cleanliness, CI of `36813e7` | — | — | — | — | no destructive git | DONE | local = remote; CI green | `m601_live_baseline.md` |
| B-02 Forensic audit M521–M600 | M600 report | M602–M607 | code at `36813e7` | claims vs code; findings F-1 to F-5 | B-01 | — | — | — | — | DONE | every claim checked | `m602_m607_forensic_audit.md` |
| F-1 WITSML redirect credential leak | B-02 | M603 | reproduction | refuse every redirect; explicit TLS context | B-02 | synthetic | own | — | credentials never leave | DONE (fixed, regression, WS-* 4/4) | reproduced → fixed | `test_m603_witsml_transport_security` |
| F-2 Sweep cap coverage | B-02 | M676–M678 | code | state coverage; page through all records; export | B-02 | synthetic | own | — | read-only | DONE | SW-* 5/5 | `test_m675_*`, `M675_M684_*.md` |
| F-3 P10 wording | B-02 | M700 | method catalogue | precise statement of the datum / azimuth scope | — | — | — | P10 | no capability change | DONE (catalogue domain 9) | wording | M700 catalogue |
| F-4 CI addendum | B-02 | M606–M607 | gh | M600 report addendum | — | — | — | — | — | DONE | addendum | M600 report |
| F-5 He 2016 status | B-02 | M609 | register | stays SCREENING | — | — | Elsevier | — | — | DONE | register | M609 register |
| L-01 Literature and rights register | roadmap | M609–M616 | Crossref, author / OA copies | source and rights register §1–§5 | — | — | per source | — | never implement from abstracts | DONE | register | `M609_M616_SOURCE_AND_RIGHTS_REGISTER.md` |
| H-02 Open-ended surge / swab | E8b | M617–M626 | He et al. 2016 Eqs 1–10 (re-derived) | steady laminar HB, concentric, separate method id | L-01 | synthetic | own code | — | M420 unchanged; SCREENING | DONE (stated scope) | benchmark 10/10; OE-* 14/14 | `M617_M626_OPEN_ENDED_SURGE_SWAB.md` |
| H-03 Eccentric HB laminar | E1b | M627–M636 | own numerical method; Krishna 2025 reproduced, NOT adopted | bipolar FV, regularised HB, Richardson | L-01 | synthetic | own code | — | M416 / M538 unchanged; SCREENING | DONE (stated scope) | benchmark 11/11; EC-* 15/15 | `M627_M636_HB_ECCENTRIC_ANNULUS.md` |
| H-04 Pipe rotation | E1b | M637–M646 | research-first | implement only with full equations and data | L-01 | none with rights | paywalled | licence | nothing from snippets | **BLOCKED BY LICENSE OR DATA RIGHTS** | minimum evidence to unblock stated | `M637_M646_PIPE_ROTATION_RESEARCH_AND_BLOCKER.md` |
| S-03 Erge bibliography | E-ERGE | M647–M654 | Crossref | bibliography verified; transcription audit; proposals EP-1..EP-4 | L-01 | — | SPE / Elsevier | licence | M416 coefficients never changed | DONE (Erge **NOT VERIFIED**) | audit tool + test | `M647_M654_ERGE_*.md` |
| S-03a EP-1 citation wording | S-03 | — | — | text only | S-03 | — | — | owner review | numbers unchanged | **OWNER-PENDING** | owner | M647 doc |
| S-03b EP-3 full-text check | S-03 | — | SPE 167950-PA, JPSE 128 | line-by-line eqs. 17–18 | S-03 | — | paywalled | licence / P-gate | — | **OWNER-PENDING** | owner | M647 doc |
| W-02 WITSML hardening | W-01 | M655–M664 | WITSML 1.4.1.1 (PDS error codes) | redirects, TLS, SSRF literals, XML limits, paging / replay, secrets | F-1 | synthetic mock | to check | P17 | pilot only; no real store | DONE (pilot) | `test_m655` 23 + `test_m603` 11 (+ pilot `test_m566` 20, `test_m570` 1); WS-* 10/10 | `M655_M664_WITSML_HARDENING.md` |
| W-02a DNS rebinding | W-02 | — | — | resolve-and-pin defence | W-02 | — | — | — | — | **OPEN** (O-1) | — | M700 catalogue O-1 |
| P-01 W14 v2 program | roadmap | M665–M674 | own schema | revisions, references, workflow, PDF, journey | — | synthetic | own | P16 (signing) | human-only approval; templates unchanged | DONE (stated scope) | 27 + 1 tests; W14-* 11/11 | `M665_M674_W14_PROGRAM_BUILDER.md` |
| E-02 EOWR analyzer review | U5 | M675 | own rules | E-1 / E-2 corrections | E-01 | synthetic | own | — | nothing modified | DONE | E1-*, E2-* 4/4 | `M675_M684_*.md` |
| C-02 Citation v2 audit | U4 | M679 | own schema | C-1 check; assistant writes v1 | C-01 | synthetic | own | P16 | unsigned | DONE | C1-* 1/1 | `M675_M684_*.md` |
| K-01 KA evidence quality | M50 | M680 | own | answer-level descriptive flags | — | synthetic | own | — | no correctness claim | DONE | KA-* 3/3 | `M675_M684_*.md` |
| V-01 Cross-module provenance | M93 | M681 | own | W14 programs in plan / EOWR provenance | P-01 | synthetic | own | — | not a signature | DONE | PV-* 2/2 | `M675_M684_*.md` |
| J-01 End-to-end journey | — | M682–M684 | — | MainWindow: program → EOWR → sweep → export | P-01, E-02, F-2 | synthetic | — | — | — | DONE | `test_m684_cross_module_journey` | — |
| A-01 Desktop audit / UI scale | — | M685–M686 | — | entry points; widths at 1.0× / 1.8× | — | synthetic | — | — | budgets never raised | DONE (U-1, O-8 recorded OPEN) | `test_m685`, `test_m686` | `m686_ui_scale_audit.json` |
| A-02 DB back-compat | — | M687 | — | pre-M665 database opens unchanged | P-01 | synthetic | — | — | no schema bump | DONE | `test_m687_db_backcompat` | — |
| A-03 Test and mutation campaign | — | M688 | — | full suite; mutation | all | — | — | — | no skips added | DONE (see report) | report | integrated report |
| A-04 D88 / BL-M408 ledger | R2 / R3 | M689 | gh | ledger since M601 | — | — | — | D88 | no workflow change | DONE (both stay OPEN / ACTIVE) | ledger | `m689_ci_ledger_since_m601.json` |
| A-05 Security and licences | — | M690 | PyPI advisories | vuln audit; licences; privacy | — | — | — | P3, P13 | no new dependency | DONE | 26 pins, no published advisory | `m690_vuln_audit.txt` |
| A-06 Method review dossier | — | M691 | — | the new-method checklist for M617 / M627 | H-02, H-03 | — | — | — | — | DONE | dossier | `M685_M700_ASSURANCE_REPORT.md` |
| A-07 Cross-engine consistency | — | M692 | — | R-1..R-5 on one case | H-02, H-03 | synthetic | — | — | not validation | DONE (5/5 PASS) | `test_m692` | `m692_cross_engine_consistency.json` |
| A-08 Historical crosswalk | — | M693 | — | M1–M700 → domains / reports | — | — | — | — | — | DONE | crosswalk | `M685_M700_ASSURANCE_REPORT.md` |
| D-01 Deliverables | — | M694–M700 | — | catalogue, registry, assurance, roadmap, backlog, report | all | — | — | — | — | DONE (verdict PARTIAL) | `--check` (registry) | `docs/engineering/*_M700.md` |
