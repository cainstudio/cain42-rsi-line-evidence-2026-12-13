# RSI-PGI-4 — the harvest-induced band rule finds a LONG band; band discovery is not a mid-band artifact

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

**Study:** `RSI-PGI-4-LONG-BAND` · **Prereg SHA-256:** `cac881ef21223dd3…` (RFC-3161 verified, frozen before execution)
**Verdict:** **`LONG_BAND_INDUCED`** — GATE ✅, H1 ✅, H2 ✅, H3 ✅, H4 ✅, H5 ✅, H6 ✅
**External replications:** 0 · **Model calls:** 0

## Why this study

PGI-3 showed that the length profile of the evaluator's own counterexamples induces the
**mid** band on HO-62's short-insufficient family C, beats random and uninformed
generators, and that importing family A's short prior collapses. Its own report named the
decisive missing test:

> "It does not show band discovery when the correct band is not mid. … Family C admits
> almost no such near-misses (3 of 3,000 tasks). … This test needs a different program
> class."

PGI-4 builds that program class. If the rule discovers bands, the same rule must move to
**long** and beat a mid battery there. If it stays mid, PGI-3 is a property of family C.

## Family D (explicit length-threshold atoms)

Alphabet `{-3,-1,0,1,3}`; atoms are list→list, reducers list→scalar.

* **True class:** `bump16/24/32/40` — the identity below 16, `x+1` above. All four are
  identical on the tested bands.
* **16 wrong long-only atoms:** `id`, `2x`, `3x`, `-x`, `reverse`, `sort`, `x+3`, `x-1`,
  `abs`, `clamp`, `x²`, and five **length-gated** variants `gated48…gated80` that match
  the truth below their threshold and differ only above it.
* 8 reducers (`last`, `first`, `sum`, `max`, `min`, `count_pos`, `count_neg`,
  `max_prefix_zero`) → 160 programs.

Task: checks = 8 **MID** inputs (length 4–9); truth T = 40 **LONG** (40–80) + 30 MID +
30 SHORT; universe U = 64 SHORT + 64 MID + 64 LONG, disjoint. Every wrong atom is the
identity on all short and mid inputs, so **no short or mid battery can reject them** — the
mirror image of HO-62. Mean |N| over the 480 test tasks = **15.71**.

Rule under test: **PGI-3's, unchanged.** Harvest on 120 training tasks (disjoint seeds)
accepted with the inherited default battery SHORT16; keep the **lengths** of the truth
inputs where the accepted program differs. Generate each probe by sampling a target length
from the prior and taking the nearest unused U input.

Arms (K = 16): SHORT, MID, LONG, RAND (fixed), LEN (own harvest), LEN16 (first 16 training
tasks), TRUTHRAND (same count of uniformly drawn T inputs), IMPORT_C (PGI-3's **actual**
sealed family-C prior, mean length 14.1), ORACLE (greedy cover of N).

## Result (480 test tasks)

| arm | mean rejection of N | mean probe length | replay wrong accepts |
|---|---:|---:|---:|
| SHORT | 0.000 | 2.8 | 376 |
| MID (wrong band) | 0.000 | 6.5 | 376 |
| LONG (band hint) | 0.969 | 58.1 | 47 |
| RAND | 0.917 | 22.4 | 99 |
| **LEN (own harvest)** | **0.9741** | **60.1** | **37** |
| LEN16 | 0.9705 | 61.0 | 48 |
| TRUTHRAND | 0.9313 | 25.6 | 95 |
| IMPORT_C (family-C prior) | 0.8044 | 14.3 | 167 |
| ORACLE | 0.9972 | 78.9 | 3 |

**Harvest:** 104 wrong accepts / 120 training tasks; 3,109 counterexample inputs;
**100 % of them long**; induced prior mean length **60.0** (imported family-C prior 14.1).

Exact paired sign tests (Holm over the four mechanism contrasts):

* **H1 ✅** LEN > RAND: **277/32, p = 3.7e-50** (Holm 7.5e-50).
* **H2 ✅** LEN > MID: **480/0, p = 3.2e-145** — the mid band is the wrong band here.
* **H3 ✅** mean LEN probe length 60.1 ≥ 32 — the prior itself moved to long.
* **H4 ✅** LEN 0.9741 ≥ LONG 0.9690 − 0.05.
* **H5 ✅** LEN > IMPORT_C: **372/5, p = 2.0e-103** — the family-C prior is wrong here.
* **H6 ✅** LEN > TRUTHRAND: **247/37, p = 1.4e-39** — the signal is the counterexamples,
  not the label composition.
* Secondary: LEN > LONG itself, **116/79, p = 0.0049**; the empirical prior covers the
  long distribution slightly better than a generic long battery (60.1 vs 58.1 mean
  length). This is a modest, honest secondary effect, not the main claim.

## What this establishes

1. **Band discovery is not a mid-band artifact.** The same induction rule that found mid
   on family C finds long on family D, with no change to the rule. The induced prior
   moves from 14.1 (imported) to 60.0, and the battery beats the wrong mid band (0.974 vs
   0.000) and the imported prior (0.974 vs 0.804).
2. **Priors must be re-induced per family; inheritance is harmful.** Importing the sealed
   family-C mid prior reaches 0.804 and 167 replay wrong accepts, versus 0.974 and 37 for
   the own-harvest prior. This replicates PGI-3's cross-family result in the opposite
   direction (mid → long).
3. **The rule is label-cheap here.** Sixteen training tasks (LEN16) reach 0.9705, and the
   whole harvest costs 120 × 3,200 search ops plus delayed truth labels on the training
   tasks. The test battery itself costs 16 selection ops.

## What this does not show

* **The long band is long by construction.** Family D is built with threshold atoms so the
  error population is long-only. This is a *generalization test of the rule*, not a
  discovery that long is informative in a natural domain.
* **It is not RSI and not first-order capability growth.** One fixed induction rule adapts
  its output to the family's evidence; that is level-2 adaptation.
* **The band effect is partly coarse.** The imported mid prior still reaches 0.804 because
  most near-misses (11 of 16 per reducer) are wrong at any long length; only the five
  gated variants require probes above specific thresholds. The claim is that the induced
  prior is long and significantly better, not that a mid battery is useless.
* Constructed family; one host; one team; delayed truth labels assumed; **external
  replications: 0**. Status unchanged.

## Honest weaknesses

* **Pilot-calibrated design (disclosed).** An initial version used 10 atoms and
  catalog-order replay; it produced mean |N| = 6 and an empty harvest because the first
  fit was always a correct `bump` variant. The replay order was corrected to a per-task
  shuffled version space (as the real search does) and the catalog was enlarged to 16
  long-only wrong atoms, five length-gated. The sealed run uses fresh beacon seeds; the
  pilot result is recorded in the preregistration and is not part of the confirmatory
  evidence.
* The construction is a threshold micro-world, not the natural family-C generator or a
  professional domain. Its near-miss set is small (15.7) and the task reduces to
  identifying a long-only transform.
* `LEN` and `LONG` are close; the secondary "LEN > LONG" should be read as a coverage
  detail, not a strong superiority claim.
* ORACLE uses N and is an upper bound, not deployable.

## Compute

Precompute and the full confirmatory run: **12.52 s** on one host (160 programs × 443 bank
inputs, 480 tasks × 9 arms), no model calls. Selection cost is 16 label operations per
battery plus the one-time 120-task harvest; no compute advantage is claimed.

## Next objective

Test the rule on a **mixed-band** family: near-misses that are wrong on short *and* long
inputs but correct on mid, so the correct prior is bimodal rather than a single band. The
falsifiable prediction is that the induced length histogram becomes bimodal and a
single-band battery (short-only or long-only) is insufficient, while the induced prior
covers both. Second: repeat on a **natural** (non-threshold) program class whose long
errors are not put there by construction. Only then can the claim move from "the rule
adapts to a constructed band" to "the rule discovers bands in domains it did not shape."

## Evidence

`RSI_PGI4_PREREGISTRATION.json/.tsq/.tsr` (frozen before execution; pilot disclosed) ·
`RSI_PGI4_RESULTS.json` (4,320 rows, 120 harvest records, both priors) ·
`verify_pgi4_offline.py` (zero CAIN imports; recomputes every mean, sign test, Holm
adjustment, flag and verdict from raw rows and harvest records; checks row coverage,
battery sizes, the induced/imported prior means, and the declared flags; `VERIFY_LOG.txt`
PASS) · code `cain/prior_induction/pgi4_long_band.py` (hash matches the preregistration).
