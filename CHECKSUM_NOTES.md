# Checksum notes

Checked 16 December 2026 at commit `0739a47`, as part of an internal check of every checksum list in the public CAIN-42 repositories.

Some checksum lists here name files that are not in this repository, or whose contents differ from the listed checksum. The lists and the files have been left exactly as they were. This note only records the differences.

| | Entries |
|---|---:|
| Entries in all checksum lists | 1,443 |
| Present here, but different from the listed checksum | 2 |
| Not in this repository; identical copy in another public CAIN-42 repository | 18 |
| Not in any public CAIN-42 repository | 0 |

## Files that differ from the listed checksum

Each of these files has only one version in this repository's public history. The difference was therefore already there when the file was first published here.

| List | File | Listed | Published | What was found |
|---|---|---|---|---|
| `studies/CAIN42_RSI_HO57_HEADROOM_CARRYOVER_2026-12-13/MERKLE_MANIFEST.json` | `studies/CAIN42_RSI_HO57_HEADROOM_CARRYOVER_2026-12-13/RSI_HO57_REPORT.md` | `4140fa799477` | `5e3bd7682ff5` | The listed version is public in [`cain42-agi-rsi-superorganism-evidence-2026-12-14`](https://github.com/cainstudio/cain42-agi-rsi-superorganism-evidence-2026-12-14/blob/main/vault/CAIN42_RSI_HO57_HEADROOM_CARRYOVER_2026-12-13/RSI_HO57_REPORT.md). |
| `studies/CAIN42_RSI_HO57_HEADROOM_CARRYOVER_2026-12-13/SHA256SUMS.txt` | `studies/CAIN42_RSI_HO57_HEADROOM_CARRYOVER_2026-12-13/RSI_HO57_REPORT.md` | `4140fa799477` | `5e3bd7682ff5` | The listed version is public in [`cain42-agi-rsi-superorganism-evidence-2026-12-14`](https://github.com/cainstudio/cain42-agi-rsi-superorganism-evidence-2026-12-14/blob/main/vault/CAIN42_RSI_HO57_HEADROOM_CARRYOVER_2026-12-13/RSI_HO57_REPORT.md). |

The HO-57 report gained a dated correction that withdraws one of its claims. The correction itself says it is outside the seal.

## Listed files that are not here

| List | Copy in another public repository | No public copy |
|---|---:|---:|
| `studies/CAIN42_RSI_HO57_HEADROOM_CARRYOVER_2026-12-13/MERKLE_MANIFEST.json` | 1 | 0 |
| `studies/CAIN42_RSI_HO57_HEADROOM_CARRYOVER_2026-12-13/SHA256SUMS.txt` | 1 | 0 |
| `studies/CAIN42_RSI_HO58_LENGTH_FALSIFICATION_2026-12-13/MERKLE_MANIFEST.json` | 3 | 0 |
| `studies/CAIN42_RSI_HO58_LENGTH_FALSIFICATION_2026-12-13/SHA256SUMS.txt` | 3 | 0 |
| `studies/CAIN42_RSI_HO61_DISJOINT_DISCOVERY_2026-12-13/MERKLE_MANIFEST.json` | 2 | 0 |
| `studies/CAIN42_RSI_HO61_DISJOINT_DISCOVERY_2026-12-13/SHA256SUMS.txt` | 2 | 0 |
| `studies/CAIN42_RSI_LFS2_WITHIN_FAMILY_2026-12-13/MERKLE_MANIFEST.json` | 1 | 0 |
| `studies/CAIN42_RSI_LFS2_WITHIN_FAMILY_2026-12-13/SHA256SUMS.txt` | 1 | 0 |
| `studies/CAIN42_RSI_PGI4R_THRESHOLD_LONG_BAND_2026-12-13/MERKLE_MANIFEST.json` | 1 | 0 |
| `studies/CAIN42_RSI_PGI4R_THRESHOLD_LONG_BAND_2026-12-13/SHA256SUMS.txt` | 1 | 0 |
| `studies/CAIN42_RSI_SEQ2_FAMILY_C_2026-12-13/MERKLE_MANIFEST.json` | 1 | 0 |
| `studies/CAIN42_RSI_SEQ2_FAMILY_C_2026-12-13/SHA256SUMS.txt` | 1 | 0 |

Every entry, with its full checksum and the location of any public copy, is in [`CHECKSUM_GAPS.csv`](CHECKSUM_GAPS.csv).

## Limits of this check

It compares checksums only. It does not test whether any result is correct, and archives such as `.zip` files were not opened. The private archive was searched by file name, so a renamed copy could have been missed. It was run by the project itself and is not an external review.
