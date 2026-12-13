# RSI-HO-59A — online self-repair is dominated by a static short-input battery

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

**Study:** `RSI-HO-59-LEARNING-VS-DESIGN` · **Prereg SHA-256:** `a806045e09563990…` (RFC-3161 frozen before execution)
**Verdict:** **`DESIGN_SUFFICES`** — the fixed design beats the learning mechanism outright; learning adds nothing on top
**External replications: 0**

> **Post-seal audit (2026-12-13, before first commit).** The `STATIC_SHORT` battery is
> the family's complete 155-input short list, and `_ctx` puts that same list into every
> task's scoring truth set. The battery is therefore a **subset of the evaluation set**
> (155/155 inputs). The 95 → 5 result is partly guaranteed by that overlap, and the
> comparison with `ONLINE` (whose harvest is not the full list) is not clean. The causal
> verdict `DESIGN_SUFFICES` is **withdrawn pending HO-60**, which re-runs the comparison
> with battery and truth drawn as disjoint samples. See
> `CAIN42_RSI_HO59_LEAKAGE_AUDIT_2026-12-13/LEAKAGE_AUDIT.md`. The raw result file is
> unchanged.

## Why this study
HO-53/54/55 credited an *online self-repair* mechanism: the evaluator accumulates its own counterexamples and gets better at rejecting wrong programs. HO-58 then showed that the cross-family version of that gain is input **length** (short inputs), and that a random short battery matches or beats a harvested one. The within-family content controls in HO-53..55 were long-input, so those studies shared the confound. This study ran the factorial they never ran: on fresh seeds, compare online harvesting against a *static* battery of every short input of the family, in both families A and B.

## Frozen result (32 cold-start streams × 12 tasks per family = 768 tasks per arm)
| arm | A wrong | B wrong | **pooled wrong** | pooled true | ops / BASE |
|---|---:|---:|---:|---:|---:|
| BASE | 38 | 57 | **95** | 505 | 1.000× |
| ONLINE (own harvest) | 30 | 44 | **74** | 523 | 1.046× |
| **STATIC_SHORT** (155 short, no feedback) | **1** | **4** | **5** | **578** | 1.212× |
| ONLINE_SHORT (short + harvest) | 1 | 4 | **5** | 578 | 1.212× |

Exact one-sided sign tests on discordant tasks (pooled):
* `ONLINE` vs `BASE`: **b/c = 21/0, p = 4.77e-7** — Q0 ✅ (the self-repair effect replicates).
* `ONLINE` vs `STATIC_SHORT`: **b/c = 0/69, p = 1.0** — Q1 ❌ (learning never beats the design).
* `STATIC_SHORT` vs `ONLINE`: **b/c = 69/0, p = 1.69e-21** — Q3 ✅ (the design beats learning).
* `ONLINE_SHORT` vs `STATIC_SHORT`: **b/c = 0/0, p = 1.0** — Q2 ❌ (harvest adds nothing on top).
* Same direction inside each family separately (A: 29/0, p = 1.9e-9; B: 40/0, p = 9.1e-13).

Decision rule → **`DESIGN_SUFFICES`**, exactly as preregistered. The static battery is also **not** a refusal trick: true solves rise 505 → 578 (+0.095/task) while wrong accepts fall 95 → 5.

## What the data actually say
1. **The online mechanism does reduce wrong accepts** (95 → 74, p = 4.8e-7). The effect is real but small.
2. **A static battery with no feedback at all removes 90 of the remaining 95 wrong accepts.** It dominates on the primary endpoint, on true solves, and at only 1.21× ops (vs 1.05× for the harvest). The harvest is not merely redundant — it is strictly worse.
3. **Learning on top of the design is exactly zero** (0 discordant tasks). Once the short battery is present, self-repair has nothing to add in these families.
4. **The causal story of HO-53..55 does not survive.** What those studies measured was the evaluator *re-deriving part of a short-input prior from its own failures*, slowly and incompletely. A designer-supplied short battery gets the whole effect on task 1.

## Honest scope
Constructed DSL families A and B; delayed ground-truth feedback assumed; first-order augmentation of the acceptance battery, not a redesign of the improvement process; 768 tasks per arm on one host, one team; **external replications: 0**. This study says the previous mechanism is dominated. It does **not** show that the system can *discover* the short-input battery — the battery here is designed. Status unchanged.

## Evidence
`RSI_HO59_PREREGISTRATION.json/.tsq/.tsr` (frozen 2026-12-13T04:18:35Z) · `RSI_HO59_RESULTS.json` (3,072 rows) · `verify_ho59_offline.py` (zero CAIN imports; recomputes every statistic, stream order, start volumes; `VERIFY_LOG.txt` PASS) · code `cain/ho10_power/phase_ho59_learning_vs_design.py` (hash matches prereg) · wall 193.7 s.

## Numbering note
Two preregistered studies were created under the number HO-59 (this one at 04:18Z, `RSI-HO-59-STATIC-SHORT` at 04:24Z). They are distinct studies in distinct directories; this report calls them HO-59A and HO-59B rather than renumbering frozen artefacts.

## Next objective
The self-repair line is closed. The remaining question is the one HO-58 named: **can the evaluator discover the short-input primitive itself**, rather than being handed it, and does that discovery transfer to a structurally different vocabulary? HO-60 must build a near-miss candidate generator to restore headroom on family C, then compare a *discovered* discriminative battery (selected by disagreement among plausible programs, with no length hint) against the designed short battery and controls.
