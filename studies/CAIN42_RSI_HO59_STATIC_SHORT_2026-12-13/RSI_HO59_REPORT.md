# RSI-HO-59B — the short-input advantage is length-specific, not battery volume; static short dominates the harvest

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

**Study:** `RSI-HO-59-STATIC-SHORT` · **Prereg SHA-256:** `33c153c074dd4df1…` (RFC-3161 frozen at 2026-12-13T04:24:50Z, before execution)
**Verdict:** **`STATIC_SHORT_DOMINATES`** (H1, H2, H3 all pass; H4 fails; H5 passes)
**External replications: 0**

> **Post-seal audit (2026-12-13, before first commit).** The 86-input `SHORT` battery is
> sampled from the family's complete short list, and `_ctx` puts that same list into every
> task's scoring truth set: **86/86 short-battery inputs are evaluation inputs**. The `LONG`
> battery has 0 such overlap. `STATIC_SHORT_DOMINATES` is therefore confounded with
> test-set overlap and is **withdrawn pending HO-60**, a preregistered re-run with disjoint
> battery/truth samples. See `CAIN42_RSI_HO59_LEAKAGE_AUDIT_2026-12-13/LEAKAGE_AUDIT.md`.
> The raw result file is unchanged.

## Why this study
HO-59A showed a static battery of every short family input dominates online harvesting. But that comparison left two controls open: (i) is the gain **short inputs** specifically, or just **any** extra battery volume? (ii) does the harvest still help when the battery is starved of short inputs? This factorial adds an equal-size **LONG** battery (86 inputs, length ≥ 10) and crosses static batteries with harvesting.

## Frozen design
Family A, 32 cold-start streams × 12 tasks = 384 tasks per arm per regime. THIN = empty per-task probe pool (primary); FULL = full probe pool (secondary). All batteries 86 inputs. Harvest = own counterexamples, cap 40/task, 800 total.

## Result (THIN, primary)
| arm | wrong accepts | true solves | ops / BASE |
|---|---:|---:|---:|
| BASE (no probes) | 78 | 168 | 1.000× |
| ONLINE (harvest only) | 43 | 191 | 1.077× |
| **SHORT (86 static short)** | **3** | **216** | 1.181× |
| SHORT_ONLINE | 3 | 216 | 1.181× |
| LONG (86 static long) | 36 | 194 | 1.117× |
| LONG_ONLINE | 31 | 198 | 1.124× |

Exact one-sided sign tests:
* **H1** `SHORT` vs `BASE`: **b/c = 75/0, p = 2.65e-23**, −96.2 %. ✅
* **H2** `SHORT` vs `ONLINE`: **b/c = 41/1, p = 9.78e-12**. ✅ (static short, *no feedback*, beats up to 800 harvested inputs)
* **H3** `SHORT` vs `LONG`: **b/c = 35/2, p = 5.12e-9** at equal battery size. ✅ (length-specific, not volume)
* **H4** `SHORT_ONLINE` vs `SHORT`: **b/c = 0/0, p = 1.0**. ❌ (no headroom for the harvest to add)
* **H5** `LONG_ONLINE` vs `LONG`: **b/c = 5/0, p = 0.031**. ✅ (harvest helps when starved of short — the effect is not zero, just dominated)

FULL regime agrees: `SHORT` 1 wrong vs `BASE` 45 (44/0, p = 5.7e-14), vs `ONLINE` 36 (35/0, p = 2.9e-11), vs `LONG` 34 (33/0, p = 1.2e-10). `SHORT_ONLINE` = `SHORT` exactly.

Decision rule → **`STATIC_SHORT_DOMINATES`**, as preregistered. True solves: SHORT 216 vs BASE 168 (+0.125/task). The battery improves search, it does not merely refuse.

## What the data actually say
1. **Length, not volume.** At identical battery size (86), short inputs remove 33 more wrong accepts than long inputs (3 vs 36) and reduce wrong accepts 20× relative to BASE. HO-58's `LENGTH_EXPLAINS` conclusion is confirmed with the equal-volume control it lacked.
2. **The dynamic harvest is not useless, but it is second-order.** When the battery has no short inputs, harvesting still helps (5/0). Once short inputs are present, harvesting contributes exactly zero.
3. **The static short battery is the current best-known acceptance mechanism in these families** (3/384 wrong, 216/384 true solves, 1.18× ops). It is a *designed* primitive.

## Honest scope
One family for the factorial (A), one host, one team; 384 tasks per arm in each regime; constructed DSL; delayed ground truth assumed; **external replications: 0**. The finding is about an acceptance battery, not about the synthesizer's core search. No claim that the system discovered the short bias — it did not; a designer chose it.

## Evidence
`RSI_HO59_PREREGISTRATION.json/.tsq/.tsr` (frozen before execution, not rewritten) · `RSI_HO59_RESULTS.json` (4,608 rows) · `verify_ho59_offline.py` (zero CAIN imports; recomputes counts, sign tests, flags, verdict, static battery length constraints; `VERIFY_LOG.txt` PASS) · code `cain/ho10_power/phase_ho59_static_short.py` (hash matches prereg) · wall 80.3 s.

## Next objective
Same as HO-59A: the decisive open question is **discovery**, not another designed battery. HO-60 must (a) generate near-miss wrong programs on family C so the wrong-accept endpoint has headroom there, and (b) test a battery **selected without any length hint** by disagreement among plausible programs against the designed short battery and volume-matched controls. If the discovered battery does not transfer to family C, the short-input prior is family-specific and the self-improvement claim weakens further.
