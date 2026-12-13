# RSI-HO-58 — length falsification: the cross-family "content" advantage is short-input exposure

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

**Study:** `RSI-HO-58-LENGTH-FALSIFICATION` · **Prereg SHA-256:** `6357b37df25d9041…` (see `RSI_HO58_RESULTS.json`; RFC-3161 token frozen before execution)
**Verdict:** **`LENGTH_EXPLAINS`** — replication ✅, selection ❌, short-input control ❌ (short control is *better*)
**External replications: 0**

## Why this study

HO-57 reported that a battery harvested on family B cut family-A cold-start wrong accepts by 58 % and beat a same-size random B-pool battery. Inspecting the sealed battery afterwards showed **43/64 harvested inputs were length 2–3** while the random control was almost all length 20, and HO-45/46 had already shown short inputs are decisive. HO-57's "content" claim was therefore confounded with input length. HO-58 separates the explanations on **fresh seeds**, with two controls the original study lacked:

* `CARRY_LEN` — 86 random B truth-distribution inputs drawn to reproduce H_B's length multiset (never selected as counterexamples);
* `CARRY_SHORT` — 86 random B inputs of length 1–3.

## Frozen result (32 cold-start streams × 12 family-A tasks = 384 tasks per arm)

| arm | wrong accepts (THIN) | true solves | wrong (FULL) | true (FULL) |
|---|---:|---:|---:|---:|
| BASE | 92 | 160 | 42 | 187 |
| EMPTY | 55 | 184 | 36 | 191 |
| **CARRY** (H_B, 86) | **6** | 209 | **6** | 209 |
| CARRY_LEN | 13 | 203 | 11 | 204 |
| **CARRY_SHORT** (86) | **2** | 212 | **1** | 212 |
| CARRY_ALLSHORT (155) | 2 | 212 | 1 | 212 |

Exact one-sided sign tests on discordant tasks (THIN, primary):

* `CARRY` vs `EMPTY`: **b/c = 49/0, p = 1.8e-15**, −89.1 % wrong accepts. **R ✅** (replication at much larger effect than HO-57's −58 %).
* `CARRY` vs `CARRY_LEN`: **b/c = 13/6, p = 0.0835**. **F1 ❌**
* `CARRY` vs `CARRY_SHORT`: **b/c = 1/5, p = 0.984**. **F2 ❌** — the short control is *directionally better*.
* FULL-regime F1: b/c = 11/6, p = 0.166. **G_FULL_F1 ❌**
* Ops: `CARRY`/`BASE` = 1.214× (THIN), 1.118× (FULL).

Decision rule → **`LENGTH_EXPLAINS`**. My preregistered prediction (R replicates; F1 and F2 fail; `CARRY_ALLSHORT` likely beats `CARRY`) was correct on all counts.

## What the data actually say

1. **The transfer effect is real and large** in the cold-start wrong-accept regime, and it replicates on fresh seeds (EMPTY 55/384 wrong here vs 53/384 in HO-57).
2. **The harvest's selection is not the cause.** A length-matched random battery is statistically indistinguishable from the harvested one (p = 0.084, and the harvested one is only 7 wrong accepts ahead out of 384 tasks). A random short battery matches or beats it.
3. **H_B was 78/86 short this run** (lengths 1×4, 2×15, 3×59, plus 8 long inputs), even more short-dominated than HO-57's 43/64. The "content-specific" reading of HO-57 is therefore not merely unproven — the mechanism it named is essentially *a short-input battery plus a few long inputs*.
4. **The 8 long harvested inputs appear to hurt.** `CARRY` (6 wrong) is worse than both 86-input `CARRY_SHORT` (2) and 155-input `CARRY_ALLSHORT` (2). Adding more short inputs beyond 86 shows no further gain at this budget (saturation), while keeping the long ones costs a little.

**Practical consequence:** the cross-family harvest can be replaced by a locally enumerable short-input battery at zero transfer cost. The harvest in this study consumed 96 family-B tasks × 51,200 ops ≈ 4.9 M ops; the short battery is a fixed enumeration over the family's alphabet. This is a *simplification* of the mechanism, not a new capability.

## Confound check (post-seal, disclosed)

The control pool did not contain enough length-1/2 inputs, so the code's documented "nearest length if none" fallback fired for **12/86** `CARRY_LEN` items. Every substitution is **upward-only** (lengths 1→2, 2→3, 3→10), i.e. it makes the length-matched control *longer* and therefore *weaker*, since short inputs are the stronger distribution. The bias cannot manufacture F1; if anything it gives `CARRY_LEN` an unfair disadvantage, and F1 still failed. The verifier checks the upward-only property and the substitution bound rather than claiming an exact multiset match.

## Honest scope

Constructed DSL families; delayed ground-truth feedback assumed; first-order repair of one component (the acceptance battery) across families; 384 tasks per arm on one host, one team; **external replications: 0**. This study does not test whether the evaluator can *discover* the short-input primitive, only that a designed short battery explains a previously claimed transfer. Status unchanged.

## Evidence

`RSI_HO58_PREREGISTRATION.json/.tsq/.tsr` (frozen 2026-12-13T04:11:23Z, not rewritten during execution) · `RSI_HO58_RESULTS.json` (4,608 A rows + 96 B rows) · `verify_ho58_offline.py` (zero CAIN imports; independently recomputes statistics, stream order, start volumes, and the length-matching invariant; `VERIFY_LOG.txt` PASS) · code `cain/ho10_power/phase_ho58_length_falsification.py` (hash matches prereg) · executed runner `RUN_HO58_EXECUTED.py` · wall 131.9 s. `PROVENANCE.md` records a post-seal correction: an unexecuted alternate runner was present in the first seal and is retained explicitly.

## Next objective

The carry-over line is closed: **selection does not transfer; short inputs do.** The next bottleneck is not transfer but **headroom and generality of the wrong-accept metric**. Family C produced 0/24 accepted-but-wrong at these budgets, so the metric cannot test structurally different families. HO-59 should (a) build a near-miss candidate generator that produces accepted-but-wrong programs at a controlled prevalence, and (b) use it to test whether the short-input primitive — and the evaluator repair it drives — survives a structurally different operation/reducer vocabulary. No promotion until that test exists.
