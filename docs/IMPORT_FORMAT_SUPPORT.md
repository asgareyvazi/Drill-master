# Import format support and rollout contract

## Product promise

DrillMaster accepts files into an import workflow; it does **not** claim that every arbitrary vendor workbook/PDF can be mapped without review. A suffix being selectable is not proof that its contents are understood. A file may be imported only when its canonical values pass validation and the operator confirms proposals that are heuristic or low-confidence. Unknown/unmapped content must remain visible in the review evidence; it must not be silently discarded or fabricated.

## Current paths

The authoritative suffix/engine matrix is `core/import_capabilities.py`; routing is `core/import_router.py` and parity is tested by `tests/test_import_capabilities.py`.

- `.xlsx` / `.xlsm`: openpyxl-based workbook IR, deterministic known-template extraction, or conservative generic extraction. Macros are not run.
- `.csv`: converted in a private temporary directory and sent through the same spreadsheet extraction path; the original CSV remains the provenance identity.
- `.pdf`: optional MinerU/document parser, then the built-in PDF-native fallback where available. Scanned-page/OCR capability is reported; it is not assumed.
- `.docx`, `.pptx`, images: optional document parser; if unavailable, the file receives an actionable per-file failure rather than being saved as an empty report.
- `.xls`: convert to `.xlsx` first. `.las`, WITSML files, and unknown suffixes are not currently end-to-end file import paths.

Excel generic extraction is intentionally conservative. Canonical header aliases can identify supported table structures; ambiguous proposals require review. Selected, versioned report profiles now also supply company-specific aliases to generic Excel/CSV extraction, including the existing canonical table signatures. Profile use is recorded alongside source-cell provenance. A profile expands label vocabulary; it does not add a new database entity/table or prove that an unsupported layout is safe.

## Unknown-format/template behavior

1. Keep the original source unchanged and fingerprinted.
2. Extract into the shared raw-document IR where a parser exists. Preserve source file, sheet/page, row/cell/table, original value, and extraction method wherever available.
3. Apply only canonical aliases, selected saved profile aliases, or deterministic template rules. Never infer the well/date/units from a filename alone as authoritative data.
4. Validate required identity, dates, types, engineering bounds, and ownership before persistence.
5. Show candidates, conflicts, unmapped content, and provenance in preview. No persistence occurs before explicit confirmation; a failed file is isolated from other batch files.
6. If a layout cannot map to the supported canonical schema, stop with a useful diagnostic and retain the evidence for profile/mapping work. Do not silently drop the source rows.

## Vendor onboarding and acceptance

For each new company/report family, retain a permissioned, anonymized test set spanning the layout variations (at least one valid report plus changed sheet/header names, missing/extra columns, multi-row headers, and a malformed/ambiguous case). Add the original files only under the repository's approved fixture/privacy policy; otherwise use redacted, synthetic fixtures with the same structure and record the external test owner/location separately.

A format/profile is considered operational only after tests demonstrate:

- well identity and report date are correct or explicitly blocked for review;
- every mapped field/table row has a source location and original value;
- no unsupported populated columns/rows disappear without an unmapped-content diagnostic;
- ambiguous dates, units, and competing mappings are not guessed;
- retry/duplicate handling is idempotent and batch failures do not prevent independent files from being processed;
- failed validation/persistence leaves no partial report;
- operator acceptance has been recorded for that vendor profile.

Coverage percentages should be reported per company, report family, and parser route—not as one global "supports Excel/PDF" number. OCR-backed PDFs should have a separate accuracy/review metric from text PDFs.

## Immediate implementation note

Profile aliases are now passed from the import pipeline into the generic Excel extractor. The focused regression verifies a company-specific survey header profile against both `.xlsx` and `.csv`, and verifies profile identity/mapping evidence. Real vendor acceptance still requires actual permissioned sample files; this repository currently has no representative AZNS-040/vendor fixture corpus, so broad real-world coverage cannot be certified from synthetic tests alone.
