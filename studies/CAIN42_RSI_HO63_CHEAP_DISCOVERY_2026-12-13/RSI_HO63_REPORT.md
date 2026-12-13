# RSI-HO-63 — disagreement selection made cheap, and what it is actually worth

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

**Study:** `RSI-HO-63-CHEAP-DISCOVERY` · **Prereg SHA-256:** `e7818c8e8bd613be…` (RFC-3161 verified, frozen before execution)
**Verdict:** **`CHEAP_DISCOVERY_SUPPORTED`** (C1 ✅ C2 ✅ C3 ✅) — with two results that bound it: **C0 ❌** (HO-61's own headline did not replicate) and **C5 ✅** (selection is beaten on compute by simply buying more labels)
**External replications: 0**

## Why this study
HO-61 (6d3755c74) found that a disagreement-selected 16-input battery (DSB) beats a 16-input designed short battery under disjoint truth. It left two questions open:
1. **Cost.** DSB cost 3.74× the short battery's total ops, mostly a separate full version-space pass.
2. **The label axis.** HO-61 compared batteries at equal *label* volume (16). It never asked whether selecting 16 labels beats just buying 64 or 128 labels without selection.

**New mechanism (DSB_CHEAP).** The search accepts the *first* candidate in its own RNG order that passes every check, so only the *early* fits can be wrongly accepted. DSB_CHEAP walks the same traversal, stops after 8 fits or 1,600 ops, scores only 48 random universe inputs, and takes the top 16 by disagreement. Here that meant **2.3 early fits on average** against the full 13.1.

## Design
This is the HO-61 construction: family A, disjoint mixed truth (155 inputs), and a universe of 64 short + 64 long inputs that excludes the truth. 40 cold-start streams × 12 tasks = **480 tasks** per arm, THIN budget 3,200, fresh drand-beacon seeds.

`CHEAP_CTRL` is charged DSB_CHEAP's exact selection cost and gets the same per-task short/long composition; only the ranking is removed. DSB_CHEAP's parameters (8, 1,600, 48) were chosen on a **non-sealed pilot** with separate seeds (`HO63_PILOT_NOT_SEALED.json`, 12-cell grid, hash recorded in the preregistration). It was the cell closest to the full selector under the ≤2× cost gate.

## Result (480 tasks per arm)
| arm | labels | wrong | true | total ops/task | × SHORT16 |
|---|---:|---:|---:|---:|---:|
| BASE | 0 | 103 | 210 | 1,702 | 0.90 |
| SHORT16 (designed) | 16 | 39 | 250 | 1,896 | 1.00 |
| RAND16 | 16 | 47 | 244 | 1,882 | 0.99 |
| DSB_FULL (HO-61) | 16 | 31 | 260 | 6,787 | 3.58 |
| **DSB_CHEAP** | 16 | **29** | 257 | **3,439** | **1.81** |
| CHEAP_CTRL (same cost, no ranking) | 16 | 45 | 244 | 3,424 | 1.81 |
| SHORT64 | 64 | 14 | 266 | 2,042 | 1.08 |
| ALLU128 | 128 | **12** | **267** | 2,159 | 1.14 |

Exact one-sided sign tests on discordant tasks:
* **C1 ✅** DSB_CHEAP 29 wrong vs DSB_FULL 31 (margin ≤ +3), at **1.81×** cost (gate ≤ 2×). Selection cost falls by **49 %**: 3,439 vs 6,787 ops per task.
* **C2 ✅** DSB_CHEAP vs CHEAP_CTRL **20/4, p = 7.7e-4**. At equal cost and composition, the ranking is what helps.
* **C3 ✅** DSB_CHEAP vs SHORT16 **18/8, p = 0.038**.
* DSB_CHEAP vs RAND16 23/5, p = 4.6e-4; vs BASE 74/0, p = 5.3e-23.
* **C0 ❌ (HO-61 did not replicate):** DSB_FULL vs SHORT16 **16/8, p = 0.076**. HO-61's direction holds on fresh seeds (31 vs 39), but its headline is not significant at α = 0.05 here.
* **C4 ❌** 16 selected labels do **not** match 64 designed labels: SHORT64 beats DSB_CHEAP 16/1, p = 1.4e-4.
* **C5 ✅ (predicted from the pilot):** ALLU128 beats DSB_CHEAP 17/0, p = 7.6e-6, and costs **less compute** (2,159 vs 3,439 ops/task).

## What this establishes
1. **Disagreement among the first few fits carries the signal.** About two early fits plus 48 scored inputs recover all of the full selector's gain at half its cost. That matches the mechanism: the programs at risk of a wrong accept are the ones the search meets first.
2. **The gain is the ranking, not the extra compute** (C2, p = 7.7e-4 against a cost- and composition-matched control). This independently confirms HO-61's post-hoc compute ablation, now on fresh seeds and preregistered.
3. **Selection is a label-saving mechanism, not a compute-saving one.** On this evaluator, checking extra labelled inputs is almost free, because battery checks run only on the ~13 visible-fit candidates. The honest optimum is to label as many inputs as you can afford. Disagreement selection only matters when **oracle labels are the scarce resource**: at 16 labels it beats the designed 16, but 64 designed labels beat it. Any claim for DSB must be priced in labels.
4. **HO-61's headline is weaker than reported.** On fresh seeds DSB_FULL vs the designed 16-battery is p = 0.076. The adaptive advantage is real against random and against a matched control. Against the designed short prior it is marginal at 16 probes.

## Not shown / limits
* One constructed family (A), one task generator, one host, one team. Delayed oracle labels are assumed (a label is counted as 1 op, a disclosed modelling choice).
* The label cost is modelled, not measured; in a real deployment a label could cost far more than a search op, and that is what would make C3 matter.
* DSB_CHEAP's parameters came from a 120-task pilot; the sealed result could be partly favourable selection of parameters (the sealed C1 margin was 2 wrong *better*, not worse).
* No recursive claim: this is a better evaluator component, not an improvement of the improvement process.
* **External replications: 0.** Status unchanged.

## Evidence
`RSI_HO63_PREREGISTRATION.json/.tsq/.tsr` · `RSI_HO63_RESULTS.json` (3,840 rows) · `HO63_PILOT_NOT_SEALED.json` · `verify_ho63_offline.py` (zero CAIN imports; recomputes every count, sign test, cost ratio, flag and verdict, checks CHEAP_CTRL's charged cost and composition and the disjointness invariant; `VERIFY_LOG.txt` PASS; 4/4 tamper mutations rejected) · code `cain/ho10_power/phase_ho63_cheap_discovery.py` (hash in the preregistration) · wall 65.7 s.

## Next objective
The binding resource is labels, so the right question is a **label-budget curve**. At label budgets 8 / 16 / 32 / 64, compare disagreement selection against designed short and random, on family A and on HO-62's short-insufficient family C. Preregister the crossover label budget at which selection stops beating the designed prior. Give the designed prior a fair adaptive competitor too: sequential labelling, where the evaluator labels one input, prunes the version space, and labels again. Sequential pruning, not one-shot top-k, is the textbook way to save labels, and nothing in this line has tested it yet.
