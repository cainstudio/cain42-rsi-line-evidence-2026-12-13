# RSI-PGI-2 — the evaluator can induce the short-input rule from its own harvest (length only)

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

**Study:** `RSI-PGI-2-ROBUST-INDUCTION` · **Prereg SHA-256:** `3b7afb7c886e454f…` (RFC-3161 verified, frozen before execution, fresh drand seeds)
**Verdict:** **`LENGTH_PRIOR_INDUCED_AND_REDISCOVERS_DESIGN`** (GATE ✅ H1 ✅ H2 ✅ H3 ✅ H4 ✅ R ✅) — as predicted
**External replications: 0 · Model calls: 0**

## Question
PGI-1 (`119e72a84`) failed: a generator fitted to the full harvest (lengths × values) tied an
uninformed generator, because the harvest's value histogram contained huge integers. Its exploratory
decomposition suggested the **length** profile carries the signal. PGI-2 tests that confirmatorily,
with **4 independent harvests** so the harvest-to-harvest variance that sank PGI-1 is measured.

## Design
4 harvests (96 fresh family-B tasks each). From each harvest, use only its **length** distribution
(values uniform −10..10). Apply to unseen families A and C (768 task-units), THIN, protected-set
scoring (overlap 0). Primary: 8-input batteries.

Harvest composition varied as intended: 78–97 % short; two harvests carried values up to ±1 M.

## Result (P_wrong, pooled)
| arm | 8 inputs (primary) | 16 inputs |
|---|---:|---:|
| EMPTY | 107 | 107 |
| **LEN** (harvest lengths) | **56** | 41 |
| LEN_RANDPOOL (random-pool lengths) | 78 | 72 |
| CLIPPED (harvest lengths, values \|v\|≤10) | 57 | **29** |
| UNIFORM (len 1–60) | 76 | 43 |
| DESIGNED (target short inputs) | 40 | 30 |

* **H1 ✅** LEN vs UNIFORM 28/8, p = 6.0e-4. **H2 ✅** vs LEN_RANDPOOL 33/11, p = 6.3e-4.
  **H3 ✅** CLIPPED vs UNIFORM 30/11, p = 2.2e-3 (all Holm-significant).
* **R ✅** LEN < UNIFORM in **4/4** harvests (18/20, 13/24, 13/16, 12/16) — individually only one is
  significant; robustness is directional.
* **H4 ✅ (by margin only):** LEN 56 ≤ DESIGNED 40 + 16.75. **The designed battery is still better.**
  "Rediscovers design" means *within the preregistered 25 % margin*, not equal.
* At 16 inputs (reported, predicted): LEN ≈ UNIFORM (41 vs 43) — the prior matters for very small
  batteries; CLIPPED (29) matches DESIGNED (30) there.

## What this establishes
Using only statistics of its own harvested counterexamples, and no information about the target
family, the evaluator builds a battery generator that transfers to two unseen families and beats
uninformed and wrongly-informed generators at small battery sizes. What it learns is the designer's
rule ("probe with short inputs"); it does not exceed the designer. Together with PGI-1 the lesson is
that **the induced statistic must be robust**: length transfers, raw values do not.

## Scope
Hypothesis came from PGI-1's exploratory arm and is confirmed here on fresh seeds; no PGI-2 pilot.
Constructed DSL families; oracle labels on probes; one host, one team; first-order (a component prior),
not improvement of the improvement process; no external replication. Status unchanged.

## Evidence
`RSI_PGI2_PREREGISTRATION.json/.tsq/.tsr` · `RSI_PGI2_RESULTS.json` (4 harvests, every battery, 9,216
rows) · `verify_pgi2_offline.py` (zero CAIN imports; generator support, disjointness, Holm, per-harvest
R, verdict; `VERIFY_LOG.txt` PASS) · code `cain/prior_induction/pgi2.py` · wall 204.3 s.
