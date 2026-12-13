# RSI-SEQ-3 — the replay endpoint is exact, but SEQ-2's margin over the band-hinted battery does not replicate

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

**Study:** `RSI-SEQ-3-REPLAY-VALIDATION` · **Prereg SHA-256:** `74c97669d3bcfc5b…` (RFC-3161 verified, frozen before execution)
**Verdict:** **`REPLAY_VALIDATED`** (V1 ✅ V2 ✅) · **SEQ-2 margin: `NOT REPLICATED`** · **External replications: 0**

## Why this study
SEQ-2's primary endpoint was a **replay**: the first version-space fit not rejected by the
battery, not a real search. If that proxy diverged from `attempt_dsl`, SEQ-2's numbers would
be an endpoint artefact. This study re-runs five arms on **96 fresh family-C tasks** and
computes both endpoints on every task:

* **REPLAY** — first budget-limited fit not rejected;
* **SEARCH** — the program `attempt_dsl` actually accepts, with the same catalog, the same
  shuffled atom/reducer order (`ho62b|order|<key>`), the same 3,200-op budget, the same
  train/test splits, and the same labelled battery through `UnionBatteryEvaluator`.

## Result (96 tasks, |N| ≥ 8, seed base 72,000,000+)
| arm | replay wrong | **search wrong** | search ops | select ops | total |
|---|---:|---:|---:|---:|---:|
| SHORT | 56 | 56 | 461 | 16 | 477 |
| MID | 16 | 16 | 1,343 | 16 | 1,359 |
| RAND | 22 | 22 | 1,279 | 16 | 1,295 |
| DSB (one-shot) | 57 | 57 | 481 | 7,803 | 8,284 |
| **SEQ16 (sequential)** | **15** | **15** | 1,286 | 8,627 | **9,913** |

* **V1 ✅** exact accepted-program agreement (including `None`): **1.000** over 480 task-arm pairs.
* **V2 ✅** wrong-status agreement: **1.000**.
* **V3** SEQ16 15 vs MID 16 — point estimate in SEQ-2's direction, but **b/c = 7/6, p = 0.50**. Not significant.
* **V4 ✅** SEQ16 vs DSB: **42/0, p = 2.3e-13** — the decisive contrast replicates strongly.
* **Verdict `REPLAY_VALIDATED`**: the SEQ-2 endpoint is exactly the real search on this family.

## What this corrects
1. **The replay is not an artefact.** SEQ-2's endpoint equals `attempt_dsl` on 100 % of 480
   task-arm pairs. The method is sound.
2. **SEQ-2's 26 % advantage over the band-hinted MID battery does not replicate.** On fresh
   tasks it is 15 vs 16 (6 %, p = 0.50). The 68-vs-92 gap was task-set variation. The
   surviving claim is **parity**: a length-blind sequential battery matches the best designed
   band prior — it does not beat it.
3. **The robust, replicated result is against one-shot length-blind selection**: 15 vs 57
   (b/c 42/0, p = 2.3e-13). Sequential pruning recovers almost all of what one-shot DSB lost
   on the short-insufficient family.
4. **It is not compute-competitive with the designed prior.** SEQ16 costs **9,913** total ops
   vs MID **1,359** (7.3×), because SEQ performs a fits pass and many battery checks that
   force the search to explore further; vs DSB it is only 1.20×. The honest value proposition
   is: *when the discriminating band is unknown and must be discovered from labels*, not when
   a designer can hand over the band.

## Honest weaknesses
* 96 tasks: this study has limited power for a ~6 % difference (the 95 % CI on the 15-vs-16
  difference easily includes 0). It refutes a 26 % effect; it does not resolve a small one.
* Constructed family C only; one host, one team; **external replications: 0**.
* Both endpoints share the same table and construction; the agreement validates the replay
  model, not the underlying synthetic family.
* Selection cost is charged but a label is still modelled as 1 op; in a deployment where labels
  dominate, the cost ranking would change again.

## Next objective (exact)
The efficacy question is now bounded: sequential pruning ≈ designed band, ≫ one-shot. The
binding limitation is **cost** (7.3× MID, 9.9k ops/task). The next study must make sequential
pruning **lazy**: maintain `V` incrementally during the search's own traversal (do not re-run
a separate fits pass), stop as soon as the surviving set is behaviourally constant or a budget
cap is hit, and keep the label count fixed at 16. Preregister: total ops ≤ 2× MID with
wrong-accept non-inferiority (within +2 tasks per 96), on a third fresh family-C seed base.
If that passes, sequential pruning becomes the first adaptive evaluator that is both
length-blind and compute-competitive with the designed prior.

## Compute
Precompute 92.8 s; 96 tasks × 5 arms in 10.5 s; per-arm real search + selection ops as above.

## Evidence
`RSI_SEQ3_PREREGISTRATION.json/.tsq/.tsr` · `RSI_SEQ3_RESULTS.json` (480 rows) ·
`verify_seq3_offline.py` (zero CAIN imports; recomputes both endpoints, agreement, pairs,
flags and verdict; `VERIFY_LOG.txt` PASS) · code
`cain/ho10_power/phase_seq3_replay_validation.py` (hash matches prereg).
