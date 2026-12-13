# RSI-PGI-1 — a generator induced from the harvest does not beat an uninformed generator

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

**Study:** `RSI-PGI-1-PRIOR-INDUCTION` · **Prereg SHA-256:** `4bf2d83f7eb73864…` (RFC-3161 verified, frozen before execution, fresh drand seeds)
**Verdict:** **`PRIOR_NOT_INDUCED`** (GATE ✅ G1 ✅ G2 ✅ G3 ❌ G4 ❌) — my preregistered prediction (all pass) was wrong
**External replications: 0 · Model calls: 0**

## Question
HO-51 found the evaluator's harvested counterexamples are mostly short; HO-58 and LFS-1 found that
input length, not the specific items, is what helps. So the remaining *process* question is whether the
evaluator can turn its own harvest into a **battery generator** (a prior over inputs) and apply it to
families it has never seen: induce the designer's rule rather than being handed it.

## Design
Harvest on 96 fresh family-B tasks (HO-55 ONLINE). Fit only the harvest's empirical **length** and
**value** distributions; apply that generator, with no target information, to **unseen** families A and C
(192 tasks each, THIN: the battery is only the arm's inputs). Score on a **protected set** per task
(40 inputs of length 4–9 + 20 long, over the target's own alphabet/pool), disjoint from every battery and
every visible check (measured overlap: 0). Primary: 16-input batteries, pooled over 384 tasks.

## Result (P_wrong = accepted and fails a protected input)
| arm (16 inputs) | A | C | **pooled** |
|---|---:|---:|---:|
| EMPTY | 23 | 30 | 53 |
| GEN_LEARNED (harvest lengths × harvest values) | 8 | 11 | **19** |
| GEN_RANDPOOL (same fit on random B pool inputs) | 18 | 17 | 35 |
| GEN_UNIFORM (len 1–60, values −10..10) | 10 | 8 | **18** |
| DESIGNED_SHORT (16 target short inputs) | 3 | 9 | 12 |
| GEN_LEN_ONLY (harvest lengths, uniform values) | 7 | 10 | 17 |
| GEN_VAL_ONLY (uniform lengths, harvest values) | 11 | 21 | 32 |

* **G1 ✅** LEARNED vs EMPTY 35/1, p = 5.4e-10. **G2 ✅** vs RANDPOOL 27/11, p = 0.0069 (Holm-significant).
* **G3 ❌** vs UNIFORM 7/8, p = 0.70 — **no better than an uninformed generator.**
* **G4 ❌** 19 > designed 12 + 5 margin; the designed battery is better (9/2, p = 0.033).
* Secondary, 8 inputs (reported, not gated): LEARNED 29 beats UNIFORM 41 (16/4, p = 0.0059), but
  LEN_ONLY reaches **18** and DESIGNED 20. Ops: all generator arms ≤ ~1.4× EMPTY.

## Why it failed — the statistic, not the idea
The sealed harvest was **76 % short** (47/62) and its values range to **±990,188** (from the large-integer
probe lists that also produce counterexamples). A plain value histogram mixes those huge values into
short inputs, and short inputs with huge values are poor probes: the value-only arm (32) is nearly as
bad as the random-pool arm. The pilot harvest happened to be 100 % short with values in −2..2, which is
why the pilot showed a large gap (2 vs 18). That gap was a property of one clean harvest, not of the
method. **Lesson:** a naive empirical generator is brittle to harvest composition; at 8 inputs the
length statistic alone (LEN_ONLY 18) carried what the full generator lost. The defensible reading is
that the harvest's **length** profile is informative and its **value** profile is noise, and that I did
not establish this confirmatorily — LEN_ONLY was an exploratory decomposition arm.

## Next objective
A preregistered **robust-statistic** induction: fit length only (or a value distribution weighted by
input length / magnitude-clipped), across ≥ 4 independent harvests so harvest-to-harvest variance is
measured, with UNIFORM and DESIGNED_SHORT as the bars to beat at 8 and 16 inputs.

## Scope
Constructed DSL families; oracle labels on probes; one host, one team; no external replication. This
tests a component (the battery prior), not the improvement process as a whole. Status unchanged.

## Evidence
`RSI_PGI1_PREREGISTRATION.json/.tsq/.tsr` (includes pilot disclosure) · `RSI_PGI1_RESULTS.json`
(harvest, every battery, 5,376 rows) · `verify_pgi1_offline.py` (zero CAIN imports; checks generator
support, disjointness, Holm and verdict; `VERIFY_LOG.txt` PASS) · code `cain/prior_induction/pgi1.py` · wall 96.5 s.
