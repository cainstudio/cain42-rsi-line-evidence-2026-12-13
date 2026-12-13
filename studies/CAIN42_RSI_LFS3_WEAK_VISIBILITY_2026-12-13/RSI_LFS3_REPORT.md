# RSI-LFS-3 — in a selection-favouring regime, harvested counterexamples beat a static short battery — but the causal contrast is only marginal

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

**Study:** `RSI-LFS-3-WEAK-VISIBILITY` · **Prereg SHA-256:** `e16266e5e9a19cec…` (RFC-3161 verified, frozen before execution)
**Verdict:** **`SELECTION_ADDS_VALUE`** (GATE ✅ H1 ✅ H2 ✅ H3 ✅ H4 ✅) · **attribution `SUGGESTIVE_NOT_CONFIRMED`**
**External replications: 0**

## Why this study
LFS-2 showed that in the standard regime a short battery leaves only 2.6 % of tasks on
which any selector could win. HO-59/HO-51 showed the passive harvest mostly rediscovers
short inputs. The open question was whether a regime exists in which selection can matter
at all. LFS-3 builds the most favourable such regime deliberately:

* visible long checks truncated to **one train + one test input** (adv removed);
* **BASE battery empty** (cold evaluator: nothing but two visible checks);
* scoring on LFS-2's **protected set P** (40 inputs of length 4–9 + 20 long, disjoint
  from pool, truth, every battery and both visible checks);
* **STATIC_SHORT** = all 155 length-1–3 inputs; **ONLINE** = only its own harvested
  counterexamples; **RAND_LONG** = the same number of random long inputs.

If selection has value anywhere in these families, it had to show here.

## Frozen result (192 fresh family-B tasks, budget 51,200)
| arm | battery | **P_wrong** | P_true | ops / BASE |
|---|---:|---:|---:|---:|
| BASE | 0 | 76 | 0.599 | 1.000× |
| STATIC_SHORT | 155 short | 15 | 0.906 | 1.81× |
| **ONLINE** | 123 harvested | **6** | **0.953** | 1.92× |
| RAND_LONG | 123 random long | 29 | 0.839 | 1.68× |

* **GATE ✅** BASE 76 P_wrong.  **H1 ✅** STATIC vs BASE **61/0, p = 4.3e-19**, −80 %.
* **H2 ✅** ONLINE vs STATIC **12/3, p = 0.0176**, −60 % — with **fewer** battery items (123 vs 155).
* **H3 ✅** ONLINE vs RAND_LONG **26/3, p = 7.6e-6**.  **H4 ✅** 1.92× ops.
* Holm across the three tests: thresholds 0.0167 / 0.025 / 0.05, all pass.
* ONLINE is also not a refusal trick: P_true rises 0.599 → 0.953.

## The falsification I ran immediately (post hoc, exploratory)
ONLINE's battery is not only different in *content*; it also has a different **length mix**
(it contains long counterexamples). HO-58 showed that this exact confound can manufacture a
fake content effect. I therefore built a **length-matched random control**: for every
harvested item, a random truth input of the same length (nearest length only if exhausted;
6 fallbacks), volume-matched to ONLINE at every position.

| contrast | P_wrong | b/c | one-sided p |
|---|---:|---|---:|
| ONLINE vs LEN_MATCHED | 6 vs **12** | 8/2 | **0.055** |
| LEN_MATCHED vs STATIC_SHORT | 12 vs 15 | 7/4 | 0.274 |
| LEN_MATCHED vs RAND_LONG | 12 vs 29 | 24/7 | 0.0017 |

**Reading.** The length mix alone does **not** reproduce ONLINE's gain (LEN_MATCHED ≈
STATIC_SHORT, p = 0.27); the harvest is doing something the matched random battery is not.
But the decisive contrast — ONLINE vs LEN_MATCHED — is **not significant at 0.05**
(p = 0.055, 10 discordant tasks). So:

* the preregistered verdict `SELECTION_ADDS_VALUE` stands as computed;
* the causal attribution "the harvest's **selection** carries information beyond length" is
  **suggestive, not confirmed**. With 10 discordant tasks the study had ~40 % power to
  detect the observed 80/20 split.

This is the first result in the line that points the other way from HO-58/HO-59, but it is
not strong enough to overturn them, and it is confined to a regime we deliberately weakened.

## What this does and does not change
* It does **not** reopen the closed standard-regime claim: there, coverage suffices and the
  harvest is dominated (HO-59A/B, LFS-2).
* It establishes that the *standard* families are not the whole story: when visible checks
  are weak, a 123-item learned battery can beat a 155-item static short battery.
* It identifies the **boundary condition** the previous studies could not reach: the harvest
  only has room to matter when the error population is not short-detectable.
* It says nothing yet about whether the result transfers to a structurally different family,
  a different budget, or a second seed set.

## Honest weaknesses
* One family, one seed set, one host, one team; **external replications: 0**.
* The confirmatory contrast (H2) is marginal (p = 0.018) and the causal contrast is
  p = 0.055. Underpowered for the attribution; no correction was applied to the exploratory
  test (none is claimed).
* The regime is deliberately non-standard (one train + one test visible check, empty base
  battery). It is a diagnostic regime, not the production regime.
* Delayed ground-truth feedback is assumed for repair.
* Only length and volume were controlled. Input *value distribution*, not just length, may
  still differ between the harvest and the random truth draws.

## Next objective (exact)
A **preregistered, powered replication of the causal contrast** `ONLINE vs LEN_MATCHED` in
the same weak-visibility regime, with **576 fresh tasks** (three independent seed blocks,
same weak regime, same length-matched control). Primary endpoint: P_wrong, one-sided exact
sign test on discordant tasks; target ≥20 discordant pairs for ~80 % power at the observed
effect size. Secondary: a value-matched control (random truth inputs matched on length *and*
value multiset) to separate "hard inputs" from "distributionally unusual inputs". If ONLINE
still beats both controls, selection is confirmed; if not, LFS-3's attribution is withdrawn.

## Compute
Wall 245.3 s confirmatory (192 × 4 runs) + 192 × 2 runs for the exploratory length control (same budget; wall not recorded separately).
`ops` counts candidate checks plus every union-battery probe.

## Evidence
`RSI_LFS3_PREREGISTRATION.json/.tsq/.tsr` · `RSI_LFS3_RESULTS.json` (768 rows) ·
`RSI_LFS3_EXPLORATORY_LENGTH_CONTROL.json` (192 rows, labelled post hoc) ·
`verify_lfs3_offline.py` (zero CAIN imports; recomputes every statistic, token, order,
volume match, flags and verdict; `VERIFY_LOG.txt` PASS) · code
`cain/ho10_power/phase_lfs3_weak_visibility.py` (hash matches prereg).
