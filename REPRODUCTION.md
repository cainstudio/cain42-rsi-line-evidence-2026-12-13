# Reproduction and verification

## Requirements
- Python 3.10+.
- The study verifiers use **only the standard library**; no network access is required.
- Re-running experiments (not just verifying them) needs the imports used by the code snapshot
  (`cain/`), e.g. numpy for the HO-65 selector. Not every study was re-executed during packaging.

## 1. Verify this package

```bash
python3 verify_package.py
```

Checks every file hash in `BUNDLE_MANIFEST.json`, the study count, and that no study claims an
external replication. Expected: `PACKAGE VERIFIED`.

## 2. Run every study verifier

```bash
python3 run_all_verifiers.py
```

Expected: every study `PASS`, then `18 passed, 0 failed`. Each verifier
recomputes the study's counts, paired tests, flags and verdict from its raw rows.

## 3. Verify one study manually

```bash
cd studies/CAIN42_RSI_HO57_HEADROOM_CARRYOVER_2026-12-13
python3 verify_ho57_offline.py
```

Expected: a final `... VERIFIED` / `... PASS` line. Each study directory also has `BUNDLE.json`
(file hashes) and `VERIFY_LOG.txt` (the author's run).

## 4. Check the raw data and code identity

Raw results are included in each study directory. Check one against its recorded hash:

```bash
sha256sum studies/CAIN42_RSI_HO57_HEADROOM_CARRYOVER_2026-12-13/*RESULTS.json
python3 -c "import json;b=json.load(open('studies/CAIN42_RSI_HO57_HEADROOM_CARRYOVER_2026-12-13/BUNDLE.json'));print(b['raw_results_sha256'])"
```

`CODE_PROVENANCE.json` lists every included code file's SHA-256 and checks each preregistration's `code_hashes` against the snapshot. Expected: `all_prereg_code_present_and_matching: true`.

## 5. Re-run an experiment (only with the code snapshot)

The `cain/` tree is the exact snapshot at packaging time. Study scripts read their own paths and
precomputed banks; see each report's *Compute* section for wall times and memory. Re-running is a
**reproduction attempt**, not an external replication until an unaffiliated person does it and the
result is verified by the maintainers.

## 6. Report an independent result

Open an issue at https://github.com/cainstudio/cain42-rsi-line-evidence-2026-12-13 with: study ID, seeds, exact commands, raw output and verifier output.
A result is counted as an external replication only after an unaffiliated person re-runs it and the
maintainers verify the report. **Stars, downloads, invitations, internal verification and
cryptographic seals do not count.**
