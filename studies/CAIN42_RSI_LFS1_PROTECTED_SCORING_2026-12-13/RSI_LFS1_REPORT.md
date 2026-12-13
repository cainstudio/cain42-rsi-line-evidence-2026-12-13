# RSI-LFS-1 — the HO battery results are not inflated by scoring leakage

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

**Study:** `RSI-LFS-1-PROTECTED-SCORING` · **Prereg SHA-256:** `28d7f5c7901be853…` (RFC-3161 verified, frozen before execution, fresh drand seeds)
**Verdict:** **`BENEFIT_GENERALIZES`** (GATE ✅ H1 ✅ H2 ✅ H3 ✅, ratio 0.98) — as predicted · **External replications: 0** · **Model calls: 0**

## Why
The HO line (HO-53…58) scores every arm on a "truth" set that contains all 155 family-A short inputs
(43 % of the set), while the arms under test carry short inputs or truth-drawn counterexamples into
the evaluator's battery. A battery that holds part of its own scoring set could look better than it
generalizes. LFS-1 re-runs the HO-58 arms (frozen functions reused, nothing re-implemented) on fresh
seeds and scores every accepted program on a **protected set P** of 130 inputs per task — lengths 4–9
(a region no battery or truth set enumerates) plus fresh long inputs — excluded by construction from
every battery and every truth input.

## Result (32 cold-start streams × 12 family-A tasks, THIN primary; fresh H_B = 56 inputs)
| arm | wrong on HO truth | wrong on protected P |
|---|---:|---:|
| BASE | 84 | 70 |
| EMPTY | 49 | 39 |
| CARRY (harvested H_B) | 13 | 4 |
| CARRY_LEN (random, same lengths) | 8 | 3 |
| CARRY_SHORT (random short) | 3 | 3 |
| CARRY_ALLSHORT (all 155 B short) | 3 | 3 |

* **H1 ✅** CARRY_SHORT vs EMPTY on P: 36/0 discordant, p = 1.5e-11. **H2 ✅** CARRY vs EMPTY on P: 36/1, p = 2.8e-10.
* **H3 ✅** relative reduction of CARRY_SHORT: 92.3 % on P vs 93.9 % on truth (ratio 0.98).
* **H4 (descriptive)** CARRY vs CARRY_SHORT on P: 3/4 discordant, p(two-sided) = 1.0 — no selection advantage.
* FULL regime agrees (P: EMPTY 19, CARRY 1, CARRY_SHORT 0).
* **Strictness check:** 0 accepted programs pass HO truth but fail P; 78 fail HO truth but pass P.
  Wrong accepts measured on "truth minus this arm's battery" are identical to truth counts in every
  arm — an accepted program passes every battery input by construction, so overlap cannot hide a failure.

## What this means
1. The leakage concern is **refuted for this metric**: the HO wrong-accept endpoint can only count
   failures off the battery, and the HO truth set is stricter than a leakage-free mid-length set.
   HO-53…58 numbers are not inflated by scoring overlap.
2. The short-input benefit is a **real generalizing improvement** of the evaluator, not an artefact —
   but on this fresh salt, as in HO-58, the harvested battery shows **no advantage** over random
   short or length-matched inputs (H4). The HO-58 reading ("what carries is input length") stands.
3. So the battery gain is a designer prior that generalizes, not learned selection. The open RSI
   question is whether any learned selection can beat that prior where short inputs are *not*
   discriminative.

## Disclosures
* The verifier is record-level: it recomputes all counts, tests, flags and the verdict from 4,608
  exported A rows but cannot regenerate P without the engine; P membership is generated under RNG tag
  `lfs1|P` by `cain/lfs1/run.py` (hash in the prereg).
* Ops: mean evaluator ops per task 1,716 (BASE) to 2,113 (ALLSHORT); P scoring is evaluation cost,
  not system cost. Wall 184.6 s, one host, one team. Constructed DSL families; delayed ground truth
  assumed. External replications: 0.

## Next objective
A family where the discriminative inputs are **not** short (e.g. the defect only manifests above
length 10 or on a value pattern), so the length prior fails by construction — then test whether a
harvest, or an induced input predicate, beats random short/long batteries. That is the first test in
this line that can show learned selection rather than rediscovery of a designed prior.

## Evidence
`RSI_LFS1_PREREGISTRATION.json/.tsq/.tsr` · `RSI_LFS1_RESULTS.json` · `verify_lfs1_offline.py`
(zero CAIN imports; `VERIFY_LOG.txt` ALL PASS) · code `cain/lfs1/run.py`.
