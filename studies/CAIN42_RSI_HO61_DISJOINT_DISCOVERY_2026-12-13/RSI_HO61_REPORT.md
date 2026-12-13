# RSI-HO-61 — disagreement-selected probes beat the designed short battery under disjoint truth

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

**Study:** `RSI-HO-61-DISJOINT-DISCOVERY` · **Prereg SHA-256:** `4857f73208870569…` (RFC-3161 verified, frozen before execution)
**Verdict:** **`DISCOVERY_SUPPORTED`** — E1–E5 all pass; disjointness verified (0 overlap)
**External replications: 0**

## Why this study

HO-58/59/59A showed that a **designed** static short battery dominates online harvesting. Both lines drew the battery from `FAM["A"]["short"]()`, and the harness also puts that same list into the truth set used to score wrong accepts. A concurrent study, `RSI-HO-60-DISJOINT-COVERAGE` (frozen 04:38Z, run 04:41Z, unsealed at the time of writing), audited this overlap. Its result is decisive and is the premise here:

* disjoint `SHORT86` **1/384** wrong vs `EMPTY` **85/384** (b/c 84/0, p=5.2e-26), true 226 vs 173;
* disjoint `MIXED86` 5/384 vs `LONG86` 51/384;
* verdict `PARTIAL` only because mixed was 8 wrong vs short 0 in the mixed-truth regime (H2's ≤+5 tolerance).

So the short-input advantage is **not** an artifact of truth-set overlap; it gets stronger when the overlap is removed. HO-61 then asks the question both reports named: can a selector with **no length hint** find a battery at least as good as the designed one, under the same disjoint construction?

## Mechanism (no length information)

1. Enumerate every catalog program that fits the task's visible splits within the search budget → the task's version space `V` (mean |V| = 14.2 here). The enumeration uses the **same RNG order as the search**, so `V` is the set of programs the search could actually have accepted.
2. Draw a length-balanced universe `U`: 64 short (len 1–4) + 64 long (len 40–80), excluding the truth set `T` (155 mixed inputs).
3. Score each `x ∈ U` by the number of distinct outputs `V` produces on it (disagreement); take the top 16, tie-broken randomly, and label them with the true function.
4. Run the frozen search with that battery.

Controls: `SHORT`/`LONG` (16 from `U`), `RAND` (8+8 from `U`), `DSBM` (random with DSB's per-task short/long composition), `BASE` (no battery).

## Frozen result (family A, 40 cold-start streams × 12 tasks = 480 tasks, THIN, budget 3,200)

| arm | wrong accepts | true solves | search ops | select ops | total ops |
|---|---:|---:|---:|---:|---:|
| BASE | 114 | 209 | 1591 | 0 | 1591 |
| SHORT (designed) | 45 | 252 | 1840 | 16 | 1840 |
| **DSB (discovered)** | **26** | **266** | 3417 | 3467 | **6884** |
| DSBM (composition-matched) | 51 | 248 | 1799 | 16 | 1815 |
| RAND (balanced) | 57 | 248 | 1770 | 16 | 1786 |
| LONG | 92 | 221 | 1662 | 16 | 1678 |

Exact one-sided sign tests on discordant tasks:

* `DSB` vs `BASE`: **b/c 88/0, p = 3.2e-27**, −77.2 % wrong accepts. **E2 ✅**
* `DSB` vs `RAND`: **b/c 34/3, p = 6.2e-8**. **E4 ✅**
* `DSB` vs `DSBM`: **b/c 27/2, p = 8.1e-7**. **E3 ✅**
* `DSB` vs `SHORT`: **b/c 25/6, p = 4.4e-4** — the discovered battery is *better* than the designed one. **E5 ✅**
* `SHORT` vs `BASE`: b/c 69/0, p=1.7e-21. **E1 ✅**
* Disjointness: battery∩truth = 0 and universe∩truth = 0 on every row. **DISJOINT ✅**

DSB selected **58.3 %** short inputs — it is not "short in disguise"; it is a task-adaptive mixture. Tasks with a one-element version space carry no disagreement signal and degrade to random selection; 14.2 fits on average means most tasks have a real choice.

## The compute confound, tested

DSB spends 3.7× the total ops of `SHORT`. The pre-registered `DSBM` control does not pay that cost, so E3 alone could have been an extra-compute artifact. A **post-hoc, exploratory** ablation removes exactly that:

`DSBM_FITS` pays the identical selection cost (full `collect_fits`, full universe scoring), has the identical per-task short/long composition, and differs only in **discarding the disagreement ranking** for a random draw.

| arm | wrong | true | mean total ops |
|---|---:|---:|---:|
| DSB | **26** | **266** | 6884 |
| DSBM_FITS (same cost, random ranking) | 54 | 247 | 6817 |

Paired: **b/c 33/5, p = 2.1e-6**. The gain is the **disagreement ranking itself**, not the version-space pass and not composition. This control is exploratory (not in the frozen prereg) and is labelled as such in `HO61_COMPUTE_CONTROL.json`; it is nevertheless included in the package seal.

## What this does and does not show

**Shown:** a task-adaptive selector with no length hint finds a 16-input battery that produces the fewest wrong accepts and the most true solves of any arm here, beats the best designed static battery by 19 wrong accepts (p=4.4e-4), and beats a compute- and composition-matched random control by 28 (p=2.1e-6). This is a genuine capability gain with a specified causal mechanism.

**Not shown / limits:**
* **Not a free lunch.** DSB costs 3.74× the total ops of the static short battery (6884 vs 1840). Its true-solves-per-op is *lower* (0.080 vs 0.285 per 1,000 ops). It is a **capability-for-compute trade**, not dominance. The static short battery remains the best cheap mechanism; DSB is the best adaptive one.
* **Not a rediscovery of shortness.** DSB picks 58 % short; its advantage comes from task-specific ambiguity, not from re-deriving the length prior.
* **One family.** Family A only; the disjoint construction is the concurrent audit's. Transfer to family C under disjoint truth is untested.
* Constructed DSL, 480 tasks, one host, one team; delayed ground truth assumed; **external replications: 0**. Status unchanged.

## Honest accounting

Selection compute is charged: `select_ops` = `collect_fits` ops + `|U|×|V|` disagreement evaluations + labels. For DSB that is 3467 ops/task, recorded per row and added to search ops. The 3.7× cost is stated in the primary table, not hidden. No claim of efficiency.

## Evidence

`RSI_HO61_PREREGISTRATION.json/.tsq/.tsr` (frozen before execution) · `RSI_HO61_RESULTS.json` (2,880 rows) · `HO61_COMPUTE_CONTROL.json` (exploratory, 480 rows) · `verify_ho61_offline.py` (zero CAIN imports; recomputes every statistic, the disjointness invariant, battery sizes/compositions, and the compute-control pairing; `VERIFY_LOG.txt` PASS) · code `cain/ho10_power/phase_ho61_disjoint_discovery.py` (hash matches prereg) · wall 63.5 s + 33.9 s control.

## Next objective

The discovery mechanism works but is compute-heavy. HO-62 should attack the cost, not add arms: (a) collect `V` from the search's own traversal during the real search instead of a separate 3,200-op pass, and (b) make `k` adaptive to |V| (zero probes when |V|=1). Target: match DSB's wrong accepts within 2 at ≤2× the static battery's total ops. Then test the same disjoint construction on family C. Only if cost-competitive should this become the inherited acceptance mechanism.
