# Reproduction

## Requirements
- Python 3.10+ (the verifiers use only the standard library).
- No network access is required to verify the bundled files.

## 1. Verify this package

```bash
python3 verify_package.py
```

Checks every file hash in `BUNDLE_MANIFEST.json`, the study count, and that no study claims an
external replication. Expected: `PACKAGE VERIFIED`.

## 2. Verify a study

```bash
cd studies/RSI-SEQ-3-REPLAY-VALIDATION/
python3 verify_seq3_offline.py
```

Each verifier recomputes the study's counts, paired tests, flags and verdict from the study's raw
rows and prints `... VERIFIED` on success.

## 3. Verify the full raw evidence (canonical repository)

The results files here omit `raw_rows`. Each `BUNDLE.json` and `RESULTS_SLIM.json` records the
SHA-256 and byte size of the canonical raw results. To check a raw file:

```bash
sha256sum /path/to/canonical/RSI_*_RESULTS.json
```

and compare with `raw_results_sha256` in the study's `BUNDLE.json`.

## 4. Report an independent result

Open an issue at the repository URL with: study ID, seeds, exact commands, raw output and the
verifier output. A result is counted as an external replication only after an unaffiliated person
has re-run it and the maintainers have verified the report. Stars, downloads and invitations do
not count.
