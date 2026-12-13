# RSI-HO-57 — cross-family carry-over of self-repair: SUPPORTED, with a length confound in the content control

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

**Study:** `RSI-HO-57-HEADROOM-CARRYOVER` · **Prereg SHA-256:** `373e60f1c0f992d5…` (RFC-3161 verified, frozen before execution)
**Verdict:** **`CARRYOVER_SUPPORTED` · `CONTENT_SPECIFIC` (vs a random B-pool battery only — see confound)** · **External replications: 0**

## Why this study
HO-56 could not answer whether a battery the evaluator harvested on family B helps it on family A: the
empty-start arm made only 2 wrong accepts in 48 tasks, so the test had no headroom. A non-sealed pilot
(`RSI_HO57_PILOT.txt`) showed why: raising the search budget does not create headroom (EMPTY stays at
2/48 from 3.2k to 51.2k ops) because self-repair **saturates within a few tasks**. Headroom lives in
**cold starts**. HO-57 therefore uses 32 independent cold-start streams of 12 tasks, makes the
**wrong-accept count** the primary endpoint, and gates the verdict on headroom.

## Result (32 streams × 12 tasks = 384 family-A tasks per regime; B battery H_B = 64 inputs)
| regime | BASE wrong | EMPTY wrong | **CARRY wrong** | CARRY_RAND wrong | CARRY vs EMPTY (b/c, exact p) | CARRY vs RAND (b/c, p) |
|---|---:|---:|---:|---:|---|---|
| THIN (primary; no probe pool) | 100 | 53 | **22** | 42 | 32 / 1, p = 3.96e-9 | 25 / 5, p = 1.6e-4 |
| FULL (secondary) | 46 | 40 | **20** | 38 | 20 / 0, p = 9.5e-7 | 18 / 0, p = 3.8e-6 |

True solves (THIN): BASE 150 · EMPTY 183 · **CARRY 196** · CARRY_RAND 183. Ops: CARRY / BASE = 1.21×.

* **GATE ✅** EMPTY made 53 wrong accepts (≥ 20).  **P1 ✅** −58.5 % wrong accepts, p = 3.96e-9.
* **P2 ✅** beats a same-size random B-pool battery.  **P3 ✅** true solves +0.034/task (no refusal trade).
* **P4 ✅** 1.21× ops.  **G1 ✅** holds with the full probe pool too (−50 %).
* My preregistered prediction was that **P2 would fail**. It passed.

Carry-over also front-loads learning: CARRY made **0** wrong accepts on the first task of 32 streams
(EMPTY 7), and needed to harvest 217 inputs of its own versus 1,243 for EMPTY.

## Confound found after sealing — the content claim is narrower than P2 suggests
Inspecting H_B after the run: **43 of its 64 inputs have length 2–3**, while the random control drew
from the B probe pool, whose inputs are almost all length ≥ 10 (55/64 at length 20). HO-45/46 already
showed short inputs are decisively better at exposing wrong programs. So P2 shows H_B beats a
*long-input* random battery; it does **not** show that the harvest's selection (being counterexamples)
matters beyond simply carrying short inputs. This was not anticipated in the preregistration and is
disclosed here rather than folded into the verdict. **HO-58 tests it directly** with a length-matched
control and a random-short-input control on fresh seeds.

## Honest scope
Constructed DSL families; delayed ground-truth feedback assumed; first-order repair of one component
(the acceptance battery) carried across families — not a redesign of the improvement process; one
host, one team; **external replications: 0**. Status unchanged.

## Evidence
`RSI_HO57_PILOT.txt` · `RSI_HO57_PREREGISTRATION.json/.tsq/.tsr` · `RSI_HO57_RESULTS.json` (3,264 rows)
· `verify_ho57_offline.py` (zero CAIN imports, recomputes everything; `VERIFY_LOG.txt` PASS)
· code `cain/ho10_power/phase_ho57_headroom_carryover.py` · wall 67.3 s.

## Post-publication update (HO-58, same day)
HO-58 tested the length confound on fresh seeds: **`LENGTH_EXPLAINS`**. The carry-over replicated
(−89 %), but 86 random short inputs did as well or better and a length-matched random battery was
not significantly worse (p = 0.084). The `CONTENT_SPECIFIC` attribution above is therefore **withdrawn
as a claim about learned selection**; it held only against a long-input control. The sealed result
files are unchanged; this note is outside the seal.
