# RSI-LFS-2 — online self-repair survives protected scoring, but a random short battery matches it

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

**Study:** `RSI-LFS-2-WITHIN-FAMILY` · **Prereg SHA-256:** `d6a51b4908547d6b…` (RFC-3161 verified, frozen before execution)
**Verdict:** **`PROTECTED_SELF_REPAIR_SUPPORTED`** (GATE ✅ L1 ✅ L2 ✅ L3 ✅ L4 ✅) · **`CONTENT_NOT_ESTABLISHED`**
**External replications: 0**

## Why this study
HO-53/54/55 credited an online self-repair mechanism, but every one of them scored an
accepted program on a `truth` set that contains (a) the probe pool the battery starts from
and (b) all 155 short inputs the harvest preferentially draws from. A battery item that is
also a scoring item is passed by construction, so the old metric was partly self-graded.
The size of that bias had never been measured. LFS-2 (i) removes the overlap by
construction, (ii) measures how much the old metric differed, and (iii) adds the
volume-matched **short** control that HO-54's long-input RANDACC lacked.

Independently and concurrently, `RSI-LFS-1` did the same protected-scoring test on
**family A, cross-family carry-over**; `RSI-HO-59A/B` compared a static short battery with
the harvest on A and B. LFS-2 is a distinct test: **family B, within-family repair, one
paired stream, protected set P, and a volume-matched random-short control**.

## Design (frozen before execution)
Family B (HO-53 generator: depth 5, diff/cummax/reverse/rle/prefix_sum, 6 reducers),
budget 51,200, **192 fresh beacon-seeded tasks** in one fixed order. Per task, the
**protected set P** = 40 inputs of length 4–9 + 20 of length 10–90, generated under a
separate RNG tag and rejected if they appear in the pool, the truth set, or the visible
train/adv/test checks. P is shared by all arms and is in **no** battery by construction.

| arm | battery |
|---|---|
| BASE | `pool(task)` |
| ONLINE | `pool(task)` + self-harvested counterexamples (starts empty) |
| RANDACC | `pool(task)` + volume-matched random long probe inputs |
| RANDACC_SHORT *(exploratory, post-hoc)* | `pool(task)` + volume-matched random distinct family-B **short** inputs |

Primary endpoint: **P_wrong** = accepted and fails a P input. Secondary: T_wrong, the old
truth-based metric, reported only.

## Result (192 tasks; P has 60 held-out inputs per task)
| arm | P_wrong | T_wrong (old metric) | P_true | ops / BASE |
|---|---:|---:|---:|---:|
| BASE | 25 | 38 | 0.844 | 1.000× |
| **ONLINE** | **3** | 5 | **0.953** | 1.200× |
| RANDACC (long) | 21 | 33 | 0.865 | 1.040× |
| RANDACC_SHORT *(exploratory)* | **5** | — | 0.943 | — |

* **GATE ✅** BASE 25 P_wrong (bar 20).  **L1 ✅** ONLINE vs BASE **b/c = 22/0, p = 2.4e-7**, −88 %.
* **L2 ✅** ONLINE vs RANDACC **b/c = 20/2, p = 6.1e-5**.  **L3 ✅** P_true +0.109/task (no refusal trade).
* **L4 ✅** 1.20× ops.
* **Exploratory:** ONLINE vs RANDACC_SHORT **b/c = 2/0, p = 0.25** — not significant; the
  random short battery is never worse on any task and matches ONLINE on 190/192.

## What this establishes — and what it does not
1. **The self-repair effect is not a scoring artifact.** Removing the truth/battery overlap
   leaves the effect essentially intact: the old metric's reduction was 86.8 %, the
   protected metric's is 88.0 %. The self-grading worry was real in principle but small here.
2. **The "learned content" claim still fails.** A volume-matched battery of *random* short
   inputs does as well as 53 harvested counterexamples (5 vs 3 wrong accepts, p = 0.25), and
   a long-input battery of the same volume does almost nothing (21 vs 25). What carries the
   effect is **short-input coverage**, not which counterexamples the evaluator selected.
   This independently reproduces HO-58 (family A, cross-family) and HO-59 (static short) on
   a different family under protected scoring.
3. **This family is saturated, so it cannot test selection.** ONLINE reaches 3/192 and a
   random short battery 5/192: both are at the floor. Family B's functions are nearly
   determined by the 155 short inputs, so "selection" has almost no room to matter. A test
   of whether learned/selected counterexamples can beat coverage requires a family where
   short inputs are *provably insufficient* — that is the next objective.

## Post-hoc ceiling on *any* selection mechanism (not preregistered)
`analyze_ambiguity.py` counts, for sampled tasks, how many catalog candidates reproduce the
true function on all 155 short inputs, and how many of those also reproduce it on P.

| family | catalog | short-consistent candidates (6 tasks) | short+P-consistent |
|---|---:|---|---:|
| A | 2,411 atoms × 11 reducers | 7–17 (mean 10.3) | 3–16 |
| B | 1,539 atoms × 11 reducers | 4–2,921 (mean 986) | 0–706 |

Short inputs are **not** a complete discriminator, yet they still remove ~93 % of the
errors. The reason is that the accepted survivors are usually short-detectable: visible
long checks already reject most short-consistent-but-long-wrong candidates, and short
inputs catch a complementary error class.

The exploratory random-short arm leaves **5/192 = 2.6 %** protected wrong accepts. Those
are the only errors a 86-input short battery cannot see, so **2.6 % of tasks is the entire
population on which any better selection rule could win in this family**. At n = 192 that
population is 5 tasks: no selector can show a defensible advantage here. This is a
ceiling of the *family*, not of selection in general.

## Honest weaknesses
* One family, one host, one team; **external replications: 0**. Delayed ground-truth
  feedback is assumed for repair (stated in the prereg).
* The exploratory short control is **post hoc**, not preregistered; it is labelled
  `EXPLORATORY_POST_HOC_NOT_PREREGISTERED` in its JSON and is not part of the confirmatory
  verdict.
* RANDACC_SHORT and the harvest draw from the same 155-input short space, so "coverage"
  here is capped by the family's short space; this study says nothing about families whose
  short space is larger or less informative.
* Single-order stream; HO-54 already showed order robustness for the old metric, but
  order robustness of the protected metric was not re-tested.

## Compute
137.3 s for the 192 × 3 confirmatory runs, plus 192 further runs for the exploratory
short arm (same budget; wall not recorded). Sequential on one host. `ops` counts candidate
checks plus every union-battery probe; ONLINE is 1.20× BASE.

## Next objective
Construct a **short-insufficient** family: a DSL family in which distinct catalog programs
agree on all 155 length-1–3 inputs but disagree on length 4–9 inputs (verify by counting
short-equivalence classes of the catalog). There, preregister STATIC_SHORT vs ONLINE vs a
volume-matched long control. The falsifiable prediction is that STATIC_SHORT no longer
suffices and ONLINE beats it; if ONLINE still does not beat STATIC_SHORT, the self-repair
mechanism has no demonstrated value beyond coverage anywhere we can test it.

## Evidence
`RSI_LFS2_PREREGISTRATION.json/.tsq/.tsr` · `RSI_LFS2_RESULTS.json` (576 rows) ·
`RSI_LFS2_EXPLORATORY_SHORT_CONTROL.json` (192 rows, explicitly exploratory) ·
`verify_lfs2_offline.py` (zero CAIN imports; recomputes every statistic, seed order,
volume matching, protected-set size, token and flags; `VERIFY_LOG.txt` PASS) · code
`cain/ho10_power/phase_lfs2_protected_selfrepair.py` (hash matches prereg).
