# CAIN-42 — RSI Line Evidence Archive (December 2026)

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

This repository is an **evidence archive**, not a claim of general intelligence. It contains the
reports, preregistrations, offline verifiers and verification logs of a contiguous line of
recursive-self-improvement experiments run by FIRME AI CORPORATION on the CAIN-42 system, plus a
machine-readable index of **109 study directories**. Failed, partial and
negative results are preserved alongside the positive ones.

## What this is

- A frozen snapshot of **18 studies**, each with its preregistration, report,
  zero-dependency verifier, verification log, Merkle manifest and
  the **full raw results file**, so every bundled verifier runs in place.
- An exact **code snapshot** (`cain/`) with `CODE_PROVENANCE.json`, so the experiments themselves can be re-run, not only verified.
- Independently checkable: every bundled file has a SHA-256 in `BUNDLE_MANIFEST.json`; the package
  itself carries a Merkle manifest and a detached Ed25519 signature.
- Chronological and honest: verdicts are stored exactly as the frozen decision rules computed them,
  including verdicts that contradict the authors' predictions.

## What this is not

- **Not an external replication.** Every verifier is same-team. Verified external replications: **0**.
- **Not a scientific review.** A Merkle seal proves the integrity of recorded evidence at sealing
  time; it does not prove the scientific claim.
- **Not AGI, and not proof of general intelligence.** All results are on constructed DSL families
  with delayed ground-truth feedback, on one host, by one team.

## Canonical locations

| Surface | URL |
|---|---|
| This archive (GitHub) | https://github.com/cainstudio/cain42-rsi-line-evidence-2026-12-13 |
| Dataset mirror (Hugging Face) | https://huggingface.co/datasets/vicentenoriega/cain42-rsi-line-evidence-2026-12-13 |
| Machine-readable index | [`MASTER_EVIDENCE_INDEX.json`](MASTER_EVIDENCE_INDEX.json) |
| Study table (CSV) | [`STUDIES.csv`](STUDIES.csv) |
| Bundle hashes | [`BUNDLE_MANIFEST.json`](BUNDLE_MANIFEST.json) |

## Curated studies

| Study | Frozen verdict | Source commit | Prereg SHA matches | Offline verifier |
|---|---|---|---:|---|
| `RSI-HO-57-HEADROOM-CARRYOVER` | CARRYOVER_SUPPORTED | `9be6c4395` | yes | PASS |
| `RSI-HO-58-LENGTH-FALSIFICATION` | LENGTH_EXPLAINS | `119e72a84` | yes | PASS |
| `RSI-HO-59-LEARNING-VS-DESIGN` | DESIGN_SUFFICES | `af44a09ef` | yes | PASS |
| `RSI-HO-59-STATIC-SHORT` | STATIC_SHORT_DOMINATES | `af44a09ef` | yes | PASS |
| `RSI-HO-60-DISJOINT-COVERAGE` | PARTIAL | `af44a09ef` | yes | PASS |
| `RSI-HO-61-DISJOINT-DISCOVERY` | DISCOVERY_SUPPORTED | `acc51acce` | yes | PASS |
| `RSI-HO-62-NEARMISS-BATTERY` | BAND_EFFECT_ONLY | `dfdd8507d` | yes | PASS |
| `RSI-HO-63-CHEAP-DISCOVERY` | CHEAP_DISCOVERY_SUPPORTED | `1effa4bb0` | yes | PASS |
| `RSI-HO-65-INDEPENDENT-SEQ` | BAND_DISCOVERY_SUPPORTED | `e11f52517` | yes | PASS |
| `cain42.rsi_lfs1.results.v1` | BENEFIT_GENERALIZES | `c9dd4733c` | yes | PASS |
| `RSI-LFS-2-WITHIN-FAMILY` | PROTECTED_SELF_REPAIR_SUPPORTED | `e9386aa4a` | yes | PASS |
| `RSI-LFS-3-WEAK-VISIBILITY` | SELECTION_ADDS_VALUE | `f49c313f0` | yes | PASS |
| `RSI-SEQ-2-FAMILY-C` | SEQUENTIAL_FAMILY_C_NOT_SUPPORTED | `be9c41bc3` | yes | PASS |
| `RSI-SEQ-3-REPLAY-VALIDATION` | REPLAY_VALIDATED | `be9c41bc3` | yes | PASS |
| `RSI-PGI-1-PRIOR-INDUCTION` | PRIOR_NOT_INDUCED | `119e72a84` | yes | PASS |
| `RSI-PGI-2-ROBUST-INDUCTION` | LENGTH_PRIOR_INDUCED_AND_REDISCOVERS_DESIGN | `8a439288f` | yes | PASS |
| `RSI-PGI-3-BAND-INDUCTION` | BAND_INDUCED_FROM_EXPERIENCE | `593754449` | yes | PASS |
| `RSI-PGI-4-LONG-BAND` | LONG_BAND_INDUCED | `uncommitt` | no | NONE |

Two study IDs appear in more than one directory (`HO-59A/B`, `HO-62`); the frozen `study_id` is
authoritative and is shown above. A study that was still uncommitted at packaging time is labelled
`uncommitted`; its bundled files are hashed at snapshot time.

## What the line actually found

### 1. Self-repair was real, then shown to be input coverage
- **HO-57** found that a battery harvested on family B reduced family-A wrong accepts from 53 to 22
  (b/c 32/1, p = 3.96e-9) and beat a same-size random long battery.
- **HO-58** removed the length confound on fresh seeds: the carry-over effect replicated strongly
  (55 → 6, b/c 49/0, p = 1.8e-15), but against a **length-matched** random battery it was 13/6
  (p = 0.084) and against a random **short** battery the harvest was numerically worse (1/5).
  Verdict: `LENGTH_EXPLAINS`. HO-57's `CONTENT_SPECIFIC` label was withdrawn as a claim about
  learned selection.
- **HO-59A/B** showed a static short-input battery dominates the online harvest in the standard
  regime (pooled wrong accepts 95 → 5, b/c 69/0, p = 1.7e-21), and that learning on top of the
  design adds exactly nothing. The self-repair line was closed.
- **LFS-2** confirmed under protected scoring that the effect is not a scoring artefact
  (P_wrong 25 → 3, b/c 22/0, p = 2.4e-7) while a volume-matched random **short** battery matches the
  harvest (5 vs 3, p = 0.25). The metric's self-grading bias was measured and is small
  (old-metric reduction 86.8% vs protected 88.0%).

### 2. Leakage audits and protected scoring
- **HO-60B** re-tested the short-battery advantage with battery ∩ truth measured at **0**:
  SHORT86 1 wrong vs EMPTY 85 on short truth (84/0, p = 5.2e-26). The advantage survives
  disjointness, but a mixed battery was not best on mixed truth (`PARTIAL`).
- **LFS-1** re-scored the HO-58 arms on a protected set; the benefit generalizes
  (`BENEFIT_GENERALIZES`, ratio 0.98).
- **LFS-3** built a regime that favours selection (weak visible checks, empty base battery):
  the harvest beat a static short battery 6 vs 15 (12/3, p = 0.0176) but a length-matched random
  control was 12, and the causal contrast was **not significant** (8/2, p = 0.055). Attribution:
  suggestive, not confirmed.

### 3. Adaptive battery selection
- **HO-61** reported that a disagreement-selected battery beat a designed short battery
  (26 vs 45 over 480 tasks, p = 4.4e-4) and a compute-matched control (p = 2.1e-6), at **3.7×**
  compute. **HO-63** then found that this headline did **not replicate** on fresh seeds
  (16/8, p = 0.076), that 64 designed labels beat 16 selected labels at lower cost, and that
  selection is a **label-saving** mechanism, not a compute-saving one.
- **HO-62** built a family where short inputs provably cannot reject the near-miss set and found
  `BAND_EFFECT_ONLY`: length-blind one-shot selection failed; only a battery given the mid band helped.
- **HO-65** implemented sequential version-space pruning independently and reported
  `BAND_DISCOVERY_SUPPORTED` — a length-blind selector that discovers the band.
- **SEQ-2** (this archive) found sequential pruning made the fewest wrong accepts on family C
  (68 vs MID 92, DSB 257) but its frozen rule failed on a secondary metric by 0.0017, so the stored
  verdict is `SEQUENTIAL_FAMILY_C_NOT_SUPPORTED`.
- **SEQ-3** validated the replay endpoint against a real search (agreement **1.000**) and found that
  SEQ-2's 26% margin over the band-hinted battery **did not replicate** (15 vs 16, p = 0.50), while
  the advantage over one-shot selection did (42/0, p = 2.3e-13). A dated erratum was added to SEQ-2.

### 4. Can the system induce its own prior?
- **PGI-1** failed: a generator fitted to the full harvest tied an uninformed generator
  (pooled P_wrong 19 vs 18), `PRIOR_NOT_INDUCED`.
- **PGI-2** isolated the signal: only the harvest's **length** profile transfers
  (8-input P_wrong 56 vs EMPTY 107), `LENGTH_PRIOR_INDUCED_AND_REDISCOVERS_DESIGN`.
- **PGI-3** found the induced prior lands on the mid band on family C
  (0.880 vs MID 0.896, RAND 0.773, imported family-A prior 0.276).
- **PGI-4** built a family whose correct band is long and reported `LONG_BAND_INDUCED`,
  showing band discovery is not a mid-band artefact.

## Corrections preserved in this archive

1. HO-57's `CONTENT_SPECIFIC` claim was withdrawn by HO-58.
2. HO-61's headline did not replicate in HO-63.
3. The self-repair line (HO-53..HO-55) was superseded by HO-59A/B and LFS-2.
4. SEQ-2's 26% margin did not replicate in SEQ-3; an erratum is included in the source package.
5. No study in this archive claims an external replication; the count is 0 everywhere.

## Reproduce

```bash
python3 verify_package.py                 # file hashes, counts, no external claims
cd studies/<STUDY>/ && python3 verify_*_offline.py   # per-study recomputation
```

Each study verifier recomputes that study's statistics from its raw rows and prints `VERIFIED` or
`FAILED`. The raw rows themselves are not copied into this archive; their SHA-256 is recorded so the
canonical repository copy can be checked. See [`REPRODUCTION.md`](REPRODUCTION.md).

## Verification model

| Level | Meaning | Count here |
|---|---|---|
| Merkle-sealed | internal RFC-6962-style manifest | 18 bundled |
| Offline verifier | same-team, recomputes from raw rows | 18 bundled |
| Preregistered | RFC-3161 timestamp before execution | see per-study |
| Independent re-execution | unaffiliated third party | **0** |
| External scientific review | unaffiliated peer review | **0** |

## License and use

Research evidence is published for inspection, criticism and replication. See `LICENSE`. If you
re-run a study and obtain a different result, please open an issue with your seeds, commands and
raw output; that is the only path by which the external-replication count can change.
