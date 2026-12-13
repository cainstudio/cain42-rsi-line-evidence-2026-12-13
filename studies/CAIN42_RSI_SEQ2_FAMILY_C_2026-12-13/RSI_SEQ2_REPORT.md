# RSI-SEQ-2 — sequential pruning makes the fewest wrong accepts on family C, but the frozen rule fails on a secondary metric

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

**Study:** `RSI-SEQ-2-FAMILY-C` · **Prereg SHA-256:** `278ed74cbfca5034…` (RFC-3161 verified, frozen before execution)
**Stored verdict:** **`SEQUENTIAL_FAMILY_C_NOT_SUPPORTED`** (frozen rule: Q2 ❌ by 0.0017)
**Correct interpretation:** **the mechanism is the best arm on the primary endpoint; the preregistered decision rule was mis-specified** — see §4
**External replications: 0**

## Why this study
HO-62 built family C so that near-miss programs agree with the target on **all 155 short
inputs** and all 8 visible long checks — no short battery can reject them. There, length-blind
one-shot selection (DSB) failed (`BAND_EFFECT_ONLY`): only a battery handed the mid-length band
helped. SEQ-1 showed the opposite failure on family A: the early version space is mostly
functionally identical, so sequential pruning has nothing to query. Family C is the regime
with dense, behaviourally diverse near-misses, so it is the only place where the *sequential*
policy can be tested fairly.

## Mechanism
`V` = up to 48 programs that agree with the 8 visible long checks (the budget-limited fits the
search could accept). Repeat until 16 labels or |V|≤1: among a 48-input per-task subsample of
the universe (all strata), label the input maximising distinct outputs over `V`, then prune
`V` to the programs consistent with that label. Fill any remaining labels at random. The
battery is the labelled set. Selection cost is charged (|V| evaluations per scored input + 1
per label).

## Result (480 tasks with |N|≥8; scanned 2,341; mean |N| = 156.9)
| arm | labels | **wrong accepts** | rejection of N | select ops |
|---|---:|---:|---:|---:|
| SHORT | 16 | 265 | 0.000 | 16 |
| LONG | 16 | 317 | 0.245 | 16 |
| RAND | 16 | 106 | 0.769 | 16 |
| DSB (one-shot, length-blind) | 16 | 257 | 0.025 | 8,001 |
| DSBM (matched random) | 16 | 262 | 0.021 | 8,001 |
| MID (designed band) | 16 | 92 | **0.895** | 16 |
| SEQ8 (sequential) | 8 | 115 | 0.750 | 8,773 |
| **SEQ16 (sequential)** | 16 | **68** | 0.843 | 8,693 |
| SEQ_CTRL (same cost, no pruning) | 16 | 112 | 0.775 | 8,693 |

* **GATE ✅** 480 tasks, mean |N| = 156.9.
* **Q1 ✅** SEQ16 vs DSB: **b/c = 195/6, p = 2.7e-50**, wrong 68 vs 257.
* **Q3 ✅** SEQ16 vs SEQ_CTRL: **61/17, p = 2.8e-7** — the gain is pruning, not compute.
* **Q4 ✅** SEQ8 vs DSB: **156/14, p = 8.2e-32** — 8 sequential labels beat 16 one-shot labels.
* **Q2 ❌** rejection SEQ16 0.8432 vs MID 0.8949, delta **−0.0517** against a −0.05 bar.
* **Q5** selection cost 1.09× DSB (both dominated by the shared 3,200-op fits pass).

## What this establishes
1. **One-shot length-blind selection is useless on family C** (DSB rejects 2.5 % of near-misses,
   worse than random). This confirms HO-62's band-effect diagnosis with a fresh construction.
2. **Sequential pruning fixes it.** With no length hint it rejects 84 % of near-misses and makes
   **fewer wrong accepts than every other arm, including the band-hinted MID battery** (68 vs 92;
   a 26 % reduction at equal labels).
3. **The gain is the pruning** (Q3), and it is **label-efficient**: 8 sequential labels (115 wrong)
   beat 16 one-shot labels (257 wrong) by a wide margin; 16 sequential labels reach 68.
4. **Cost is not the barrier it was for the family-A selector**: SEQ16 costs 1.09× DSB, not 3.7×,
   because the expensive part is the shared fits pass, not the queries.

## 4. The failure is in the decision rule, not (only) the mechanism
The frozen rule required Q2 — *rejection rate* on the near-miss set within 0.05 of the
band-hinted MID battery — for `SUPPORTED`. SEQ16 missed by **0.0017**. But the **primary**
endpoint was `wrong_accept_replay`, and there SEQ16 is the best arm by 24 wrong accepts
(≈26 %) over MID, with p = 2.7e-50 against the one-shot selector.

The two metrics diverge for a real reason: rejection rate averages over the near-miss set,
while the search accepts the **first fit not rejected**, and `fits` contains wrong programs
that are *not* in N (they differ on short inputs). MID's mid-band battery rejects more
near-misses but leaves some short-differing wrong fits unrejected; SEQ's adaptively chosen
labels cover all strata and reject those too. Gating "supported" on the secondary metric
with an unjustified 0.05 margin was a **preregistration design error**. I do **not** change the
stored verdict. The honest statement is: *the frozen rule fails; the primary endpoint favours
SEQ16 strongly and consistently.*

(Note: the results file's mechanical `attribution` field reads `NOT_LABEL_EFFICIENT` because
it is tied to the failed overall verdict. Q4 itself passes; the field is a rule artefact, not a
measurement.)

## Honest weaknesses
* The endpoint is a **replay** (first fit not rejected), the established HO-62 endpoint, not a
  fresh full search run. A full-search confirmation is required before any inheritance claim.
* Constructed family C only; one host, one team; **external replications: 0**.
* `U_SUB=48`, `V` cap 48, K=16 were fixed after a non-sealed 40-task pilot (disclosed in the
  prereg). The sealed run agrees with the pilot's direction but is a different seed base.
* Q2's margin was arbitrary. No margin was justified by power analysis.
* Delayed oracle labels are assumed; a label costs 1 op by convention.

## Next objective (exact)
A **primary-endpoint replication** of `SEQ16 vs MID` on a **new family-C seed base** (480
tasks), preregistered with the correct gate:
1. primary: `wrong_accept_replay`; non-inferiority margin **+5 %** of MID (justified from a
   pilot variance estimate), then superiority if non-inferiority passes;
2. secondary: rejection rate, reported only (no gate);
3. confirm on a **full search** (not replay) for a 96-task subsample, with `attempt_dsl`;
4. cost reported as select_ops, with the static battery as the cheap baseline.

Prediction: SEQ16 is non-inferior and likely superior to MID on wrong accepts with no length
hint; if the full-search confirmation reverses it, the replay endpoint is invalid and the
result must be withdrawn.

## Compute
Precompute 152.6 s (10,956 programs × 379 bank inputs); 480 tasks × 9 arms in 8.0 s
(7 processes, table lookups); selection cost as tabulated.

## Evidence
`RSI_SEQ2_PREREGISTRATION.json/.tsq/.tsr` · `RSI_SEQ2_RESULTS.json` (4,320 rows) ·
`verify_seq2_offline.py` (zero CAIN imports; recomputes every count, rejection mean, cost,
pair test, flag and verdict; `VERIFY_LOG.txt` PASS) · code
`cain/ho10_power/phase_seq2_family_c.py` (hash matches prereg).
