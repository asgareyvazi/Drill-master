# Test fixtures

This directory contains **synthetic** DDR fixtures used by automated tests.
They are not real customer/operator data and must not be presented as real.

## Synthetic fixtures (committed)
- `merged_cell_ddr.xlsx`, `multi_header_ddr.xlsx`, `normal_ddr.xlsx`, `unit_variant_ddr.xlsx`
  - small synthetic workbooks for DDR import/parsing tests.
- `synthetic_ddr_golden_a.xlsx`
  - synthetic golden DDR workbook used by `tests/test_golden_ddr.py`.

## Real DDR samples (not committed)
- `tests/fixtures/real_samples/` is intentionally absent unless an owner provides
  authorized real DDR files locally for opt-in acceptance.
- Real customer/operator DDRs must **never** be committed to Git.
- Opt-in real acceptance tests (skipped by default):
  - `DRILLMASTER_TEST_DDR_XLSX=/path/to/real.xlsx pytest tests/test_ddr_acceptance.py -k xlsx`
  - `DRILLMASTER_TEST_DDR_PDF=/path/to/real.pdf pytest tests/test_ddr_acceptance.py -k pdf`
- If real samples are used locally, keep them out of Git and follow the privacy
  policy in `tools/privacy/policy.json` and `.gitignore` DDR rules.
