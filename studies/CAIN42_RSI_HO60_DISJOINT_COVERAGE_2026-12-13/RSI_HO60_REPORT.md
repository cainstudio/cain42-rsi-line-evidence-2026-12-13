# RSI-HO-60B — disjoint-battery re-test: the short-input advantage survives, but it is not a coverage effect

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

**Numbering note:** frozen `study_id` is `RSI-HO-60-DISJOINT-COVERAGE`; cited here as
HO-60B. A concurrent, distinct study uses HO-60A for *discovery*. See
`EVOLUTION_HO60_COORDINATION.md`. References to "HO-60" below mean this study.

**Study:** `RSI-HO-60-DISJOINT-COVERAGE` · **Prereg SHA-256:** `3d0bc95853808989…` (RFC-3161 frozen before execution)
**Verdict:** **`PARTIAL`** — H1 ✅ (short battery beats long/empty under disjointness), H2 ❌ (a mixed battery is *not* the best on mixed truth), H3 ✅ (deployment-matched sampling is competitive), H4 ✅ (zero overlap)
**External replications: 0**

## Why this study
The adversarial audit (`CAIN42_RSI_HO59_LEAKAGE_AUDIT_2026-12-13`) found that HO-58/59's short batteries were **subsets of the truth set used to score wrong accepts** (HO-59A 155/155; HO-59B 86/86). That overlap can manufacture the reported advantage. This study removes the overlap by construction: the battery and the truth set are independent draws from the same distribution, and every task's truth set is generated with all battery inputs excluded. The invariant is measured: **maximum battery ∩ truth = 0**.

## Frozen design
Family A; 32 cold-start streams × 12 tasks = **384 tasks per arm per regime**; 5 arms; 3 regimes; 5,760 runs; wall 158.2 s.
* Truth: 155 inputs, drawn from the regime distribution.
* Batteries: fixed 86 inputs. `SHORT86` = length 1–4; `LONG86` = length 40–80; `MIXED86` = 43 short + 43 long; `DEPLOY86` = fresh draw from the regime's own distribution; `EMPTY` = none.
* Same value alphabet for short and long (length is the only manipulated dimension).

## Results (wrong accepts / true solves; exact one-sided sign tests)

| regime | EMPTY | **SHORT86** | LONG86 | MIXED86 | DEPLOY86 |
|---|---:|---:|---:|---:|---:|
| SHORT_TRUTH | 85 / 173 | **1 / 226** | 51 / 190 | 5 / 224 | 1 / 225 |
| MIXED_TRUTH | 87 / 171 | **0 / 227** | 51 / 188 | 8 / 221 | 3 / 225 |
| LONG_TRUTH (ceiling) | 38 / 220 | 2 / 226 | 4 / 237 | 0 / 229 | 2 / 238 |

* **H1 ✅** SHORT_TRUTH: `SHORT86` vs `LONG86` **b/c = 50/0, p = 8.9e-16**; vs `EMPTY` **84/0, p = 5.2e-26**. At equal battery size, short inputs remove 98 % of the wrong accepts that long inputs leave behind.
* **H2 ❌** MIXED_TRUTH: `MIXED86` beats `LONG86` (43/0, p = 1.1e-13) and `EMPTY` (79/0, p = 1.7e-24), **but is worse than short-only** (8 vs 0 wrong; the reverse test `SHORT86` vs `MIXED86` is b/c = 8/0). The non-inferiority clause (`MIXED86 ≤ SHORT86 + 5`) fails.
* **H3 ✅** `DEPLOY86` is within 5 wrong accepts of the best fixed arm in both primary regimes (1 vs 1; 3 vs 0).
* **H4 ✅** battery/truth overlap is exactly 0 for all 1,152 task-regime cells.

## What the data actually say

1. **The short advantage is not an artifact of test-set overlap.** With the battery and truth independent, a static 86-input short battery cuts wrong accepts from 85 to 1 (SHORT truth) and from 87 to 0 (MIXED truth), while a long battery of the same size leaves 51. The audit correctly identified that the *reported effect sizes* were inflated (the old battery was a subset of the test set), but the *direction and significance* survive.
2. **The governing variable is not distribution coverage.** A battery that covers both halves (`MIXED86`) is decisively worse on mixed truth than a short-only battery (8 vs 0). If coverage were the whole story, the mixed battery would win. The short region is intrinsically more informative for this DSL, not merely the region the test happened to occupy.
3. **The reverse regime is a ceiling, not a refutation.** On long-only truth, `EMPTY` makes 38 wrong accepts and every battery reduces them to ≤4; the base evaluator's built-in hidden check already covers long failures. This design cannot show a long battery winning, so the claim "short is universally superior" is **not** established. The defensible claim is: short is at least as good in every regime tested and decisively better whenever the truth contains short inputs.
4. **Deployment-matched sampling is a safe adaptive rule, not the best rule.** `DEPLOY86` tracks the best arm within 5 wrong accepts in both primaries, but short-only is better on mixed truth. A practical system should default to short coverage and add deployment samples if it can afford the budget.

## Correction to the previous generation
* HO-59A `DESIGN_SUFFICES` and HO-59B `STATIC_SHORT_DOMINATES` are **withdrawn as stated**: their short batteries overlapped the truth set 100 %, so the 95 → 5 and 78 → 3 reductions were partly guaranteed.
* The corrected result is narrower and still positive: **a static short battery is a strong acceptance mechanism even under disjoint evaluation**, with a large, significant advantage over a size-matched long battery.
* The **online-vs-static** comparison is still untested under disjointness: `ONLINE` harvests inputs from the truth set, so it has the same overlap problem. HO-61 must score learning and design on held-out inputs that neither arm could have harvested.

## Honest scope
Family A only; constructed DSL; 384 tasks per arm per regime on one host, one team; the long-truth regime is a ceiling; the short space is length 1–4 over the family alphabet; no online arm in this study; **external replications: 0**. Status unchanged.

## Evidence
`RSI_HO60_PREREGISTRATION.json/.tsq/.tsr` (frozen before execution) · `RSI_HO60_RESULTS.json` (5,760 rows) · `verify_ho60_offline.py` (zero CAIN imports; re-derives every battery and truth set from the pure generators, recomputes the zero-overlap invariant, all counts, sign tests, flags and verdict; `VERIFY_LOG.txt` PASS) · code `cain/ho10_power/phase_ho60_disjoint_coverage.py` (hash matches prereg) · wall 158.2 s.

## Next objective — HO-61
**Disjoint online-vs-static.** Process a stream of tasks; at each task, score every arm only on truth inputs that are neither in the fixed battery nor in any input the arm has harvested so far (a per-task held-out truth set). Compare `EMPTY`, `ONLINE` (harvest from past failures), `SHORT86`, and `SHORT_ONLINE`. This is the first fair test of whether self-repair adds anything beyond a designed short battery. Then replicate the surviving mechanism on family B and the structurally different family C; a mechanism that does not transfer is a family-specific artifact.
