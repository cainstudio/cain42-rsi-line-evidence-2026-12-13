# RSI-PGI-3: the evaluator's own counterexamples find the band that length-blind disagreement selection missed

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

- **Study:** `RSI-PGI-3-BAND-INDUCTION`
- **Preregistration SHA-256:** `7593e02b87acf995…`. It was frozen at 2026-12-13T12:07:46Z, before execution, and RFC-3161 verified.
- **Verdict:** **`BAND_INDUCED_FROM_EXPERIENCE`**. GATE ✅ · H1 ✅ · H2 ✅ · H3 ✅ · H4 ✅ · H5 ✅.
- **External replications:** 0. **Model calls:** 0.

## Question

HO-62 (dfdd8507d) built a family where short inputs provably cannot reject the near-miss set N. Length-blind disagreement selection spent 15.8 of its 16 probes on short inputs and rejected 1.85% of N. A random battery of mid-length inputs rejected 88.5%. HO-62's next objective named the missing capability as **region discovery**. Option (c) was to learn the band from labelled experience on training tasks.

PGI-2 (8a439288f) showed that the length profile of the evaluator's own harvest induces the short-input rule on family A, where short inputs suffice. PGI-3 asks two things:

- Does the **same induction rule**, applied to this family's own experience, induce the right band instead?
- Does **importing** family A's induced prior fail here?

## Design (frozen; HO-62 construction imported unchanged, code hash bound)

**Harvest.** The harvest uses 120 training tasks from a beacon-derived seed base that is disjoint from the test base.

- The organism accepts candidates with its inherited default battery, SHORT16 (the rule induced on family A).
- Delayed truth labels expose wrong accepts.
- The truth inputs on which the accepted program differs from the target are harvested. Only their **lengths** are kept.

**Generator.** For each probe, sample a length from the prior. Then take the not-yet-used input in U with the nearest length, breaking ties uniformly.

**Arms on 480 fresh test tasks (K = 16 probes each).**

| Arm | Battery |
|---|---|
| SHORT, RAND, MID, LONG | Fixed band. MID receives a band hint and is a reference, not a mechanism. |
| LEN | Own harvest, all 120 training tasks. |
| LEN16 | Own harvest, first 16 training tasks only. |
| TRUTHRAND | Control. Same tasks and same count, but inputs drawn uniformly from T, so it carries the label composition without the counterexample signal. |
| IMPORT | The pooled PGI-2 family-A harvest lengths (sealed). |

**Endpoint.** Rejection rate of N, compared with exact paired sign tests. Holm correction is applied over H1, H3 and H4.

## Result (480 test tasks; mean |N| = 168.7)

**Harvest:**
- 61 wrong accepts in 120 training tasks.
- 987 counterexample inputs: **85.2% mid**, 14.6% long, 0.2% short.
- The TRUTHRAND control was 41.7% mid.

| Arm | Mean rejection of N | Battery short / mid / long | Replay wrong accepts |
|---|---:|---:|---:|
| SHORT | 0.000 | 16 / 0 / 0 | 264 |
| IMPORT (family-A prior) | 0.276 | 14.1 / 0.9 / 1.0 | 224 |
| LONG | 0.249 | 0 / 0 / 16 | 310 |
| RAND | 0.773 | 5.2 / 5.4 / 5.4 | 115 |
| TRUTHRAND | 0.798 | 4.7 / 6.7 / 4.6 | 104 |
| **LEN (own harvest)** | **0.880** | 0.1 / 13.4 / 2.5 | 101 |
| LEN16 | 0.876 | 0.0 / 13.0 / 3.0 | 96 |
| MID (band hint) | 0.896 | 0 / 16 / 0 | 93 |

**Hypothesis tests:**
- **H1** LEN beats RAND: **307 / 30**, Holm-adjusted p = 5.3e-59.
- **H3** LEN beats IMPORT: **447 / 2**, p = 2.1e-130.
- **H4** LEN beats TRUTHRAND: **277 / 44**, p = 9.2e-43.
- **H2** LEN ≥ MID − 0.05: 0.880 ≥ 0.846, ✅.
- **H5** LEN16 ≥ MID − 0.05: 0.876, ✅.

**MID still wins head to head:** LEN vs MID is 108 / 162. LEN is non-inferior by the preregistered margin; it does **not** equal MID. Its 2.5 long probes per battery cost about 1.6 points.

## What this establishes

1. **Band discovery from labelled experience works on this family.** No length hint is given to the generator. The prior comes only from where the evaluator's own wrong accepts were wrong. It recovers 98% of the band-known battery's rejection rate and beats every uninformed or misinformed generator.
2. **The rule transfers between families; the prior does not.** Run on family A, the same induction yields the short rule (PGI-2). Run here, it yields mid. Importing family A's induced prior collapses to 0.276, below even LONG on replay wrong accepts. Priors must be re-induced per family; inheriting them across families is harmful.
3. **The signal is in the counterexamples, not in the label set.** TRUTHRAND sees the same tasks and the same number of labelled inputs and reaches only 0.798.
4. **It is label-efficient.** Sixteen training tasks (183 counterexample inputs from 16 wrong accepts at most) reach 0.876.
5. **Compared with HO-62's length-blind disagreement selection** (0.0185 at about 500× selection cost), this generator costs 16 selection operations per battery after a one-time harvest. The harvest itself costs 120 × 3,200 search operations plus delayed truth labels on the training tasks. That cost is real and is stated here, not hidden.

## What this does not show

- **It is not first-order capability growth and not RSI.** It shows that one fixed induction rule adapts its output to each family's evidence. That is level-2 adaptation, measured on two families.
- **It does not show band discovery when the correct band is not mid.** A falsification attempt was **blocked**. I tried to build a variant of this family where near-misses agree on every short *and* mid input, so the right band is long. Family C admits almost no such near-misses: 3 of 3,000 tasks had |N| ≥ 8 with full mid agreement, and 1 of 1,500 with agreement on the task's own 80 mid inputs and 4 long checks. That test needs a different program class.
- **It relies on delayed truth labels on training tasks.** Without them there is no harvest.
- **The construction is HO-62's**, not the natural family-C generator. Its weaknesses (enriched |N| ≥ 8 population, fixed banks, replay as a model) carry over.
- **Pilot disclosure.** A pilot on non-sealed seeds (60 training / 120 test tasks) passed all hypotheses; it is published in `PGI3_PILOT_NOT_SEALED.json`. Arms, thresholds and the decision rule were written before the pilot and not changed after it.
- One host, one team, 0 external replications.

## Compute

- Confirmatory run (training harvest, 480 test tasks, 8 arms): 42.5 s wall, on top of the precomputed behaviour table.
- Pilot: 10.2 s.
- Feasibility scans for the long-band falsification: about 3 minutes.
- Model calls: 0.

## Next objective

Build a second constructed family whose error band is **long** or **mixed**, for example a program class with explicit length-threshold atoms. Then rerun the frozen PGI-3 rule on it.

The test is falsifiable. If the rule truly discovers bands, the induced prior must move to long and beat MID there. If it stays mid, the PGI-3 result is a property of family C rather than of the rule.

## Evidence

- `RSI_PGI3_PREREGISTRATION.json` / `.tsq` / `.tsr`
- `RSI_PGI3_RESULTS.json` (3,840 rows, harvest records, priors)
- `verify_pgi3_offline.py`: zero CAIN imports. It recomputes every mean, sign test, Holm adjustment, flag and the verdict from raw rows, and re-derives the priors from the harvest. `VERIFY_LOG.txt` reports PASS.
- `PGI3_TAMPER.json`: 8 of 8 mutations rejected.
- `PGI3_PILOT_NOT_SEALED.json`
- Code: `cain/prior_induction/pgi3.py` (hash matches the preregistration).
