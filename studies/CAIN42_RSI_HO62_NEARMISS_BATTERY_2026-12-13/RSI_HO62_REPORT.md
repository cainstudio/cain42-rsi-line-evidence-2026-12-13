# RSI-HO-62 — length-blind disagreement selection fails on a short-insufficient family; the ranking only helps once the band is known

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

**Study:** `RSI-HO-62-NEARMISS-BATTERY` · **Prereg SHA-256:** `076e9ef53c2725e7…` (RFC-3161 verified, frozen before execution)
**Verdict:** **`BAND_EFFECT_ONLY`** — GATE ✅, H1 ✅, H2 ✅, H3 ❌, H4 ❌, H5 ❌
**External replications:** 0

## Why this study

HO-61 reported that a disagreement-selected battery (DSB, no length hint) beats a
16-probe designed short battery on family A (26 vs 45 wrong, p=4.4e-4) and a
compute/composition-matched random control (26 vs 54, p=2.1e-6). Its own addenda then
bounded the claim: family A is *short-sufficient*, so the win might only show that 16
short probes omit useful long probes. The addendum named the missing regime — a family
where short inputs **provably cannot** separate candidate programs — and said HO-62 must
build it before any inheritance claim.

Two designs were attempted before this one, and both are preserved:

1. **Search-level pilot** (`phase_ho62a_search_endpoint_pilot.py`, 36 tasks). Underpowered
   by construction: among programs that fit the visible checks and all 155 short inputs,
   only ~3-4 % are wrong at length 4-9; the search accepts the first fitting candidate, so
   the ambiguous stratum had 0/5 wrong accepts. DSB cost 5.7×–246× the short arm.
2. **Budgeted version-space prefix** (3,200 ops): mean |N| = 0.5 near-misses per task, so
   the rare regime cannot be sampled at feasible *n*.

This study therefore *constructs* the short-insufficient regime with a precomputed
behaviour table, so near-miss sets are dense and the causal question is clean.

## Construction (frozen)

Family C, all 996 atoms × 11 reducers = 10,956 programs. For every program, precompute its
output on three fixed banks: **SHORT** 155 inputs (length 1-3, the complete short space),
**MID** 96 (length 4-9), **LONG** 128 (length 40-80), alphabet `{-3,-1,0,1,3}`.

A task is a configuration `(f, checks)` where `f` is a program and `checks` are 8 LONG
inputs (4 train + 4 hidden). Truth `T` = 40 MID + 30 SHORT + 30 LONG; universe `U` = 40
MID + 40 SHORT + 40 LONG, all pairwise disjoint by index. Batteries (K = 16) are drawn
only from `U`.

**Near-miss set N** = programs that agree with `f` on all 8 checks **and all 155 SHORT
inputs**, but differ from `f` on at least one truth input. Every member of N passes all
visible checks and every short input; therefore **no short battery can reject any of
them**, by construction. Tasks were scanned in a frozen order and the first 480 with
|N| ≥ 8 kept: 2,294 scanned, yield 20.9 %, mean |N| = **177.5**, median 143. N is used
only to score batteries, never to select them.

Batteries: `SHORT`, `MID`, `LONG` (16 from one band), `RAND` (16 uniform from U),
`DSB` (top-16 of U by distinct-output count across the search-order version space,
≤48 fits), `DSBM` (compute- and composition-matched random), `ORACLE` (greedy
max-coverage of N over U; upper bound). `DSB_MID` / `DSB_ML` are **exploratory**: the
same ranking restricted to the mid (or mid+long) band, i.e. given a length hint.

## Result (480 headroom tasks, 4,320 rows)

| arm | mean rejection of N | selection ops / SHORT |
|---|---:|---:|
| SHORT | **0.000** (0/480 tasks nonzero) | 1.0× |
| LONG | 0.244 | 1.0× |
| RAND | 0.771 | 1.0× |
| **MID** | **0.885** | 1.0× |
| **DSB** (length-blind) | **0.0185** | 500.7× |
| DSBM (matched random) | 0.019 | 500.7× |
| ORACLE | 0.971 | 2,190× |
| *DSB_MID* (exploratory, band hint) | *0.914* | 500.7× |
| *DSB_ML* (exploratory, band hint) | *0.920* | 500.7× |

* **GATE ✅** 480 tasks, mean |N| 177.5 ≥ 12.
* **H1 ✅** SHORT rejection is exactly 0 on every task — the construction does what it says.
* **H2 ✅** MID vs RAND **325/27, p = 2.2e-66**; MID vs LONG **420/20, p = 7.3e-99**.
* **H3 ❌** DSB vs DSBM **3/5, p = 0.855** — no effect of the ranking.
* **H4 ❌** DSB 0.0185 vs MID 0.885 (DSB vs MID: 1/462 discordant tasks).
* **H5 ❌** DSB 0.0185 vs 0.80 × ORACLE 0.777.
* *Exploratory E1* DSB_MID vs MID **188/96, p = 2.6e-8**; *E2* DSB_ML vs MID **191/100, p = 5.3e-8**.

**Why DSB fails, measured:** its mean composition is **15.78 short / 0.11 mid / 0.11
long** inputs. The version space contains many programs that agree on the 8 long checks
but differ on shorts; disagreement is therefore maximised on short inputs. The selector
faithfully maximises version-space entropy there — and every near-miss agrees on every
short input by construction, so the probes are wasted. The mechanism is not broken; it is
optimising the wrong objective for this family.

## What this establishes

1. **The HO-61 mechanism claim is deflated.** Disagreement selection is not a general
   procedure for discovering an acceptance battery. On family A it succeeded because the
   error population lived where the version space varied (short inputs). When the error
   population is provably short-consistent, the same selector spends 15.8/16 probes on
   shorts and rejects **1.8 %** of near-misses, while a *random* mid battery rejects
   **88.5 %**. The win in HO-61 was a band effect, not a discovery of which probes matter.
2. **The band is the dominant variable.** At equal volume and equal cost: short 0.0 %,
   long 24.4 %, mixed 77.1 %, mid 88.5 %, oracle 97.1 %. Only 2.9 % of near-misses are
   unreachable by any 16-input battery drawn from U.
3. **The ranking has real but conditional value.** Given the mid band, disagreement
   selection beats random mid by ~3 pp (91.4 % vs 88.5 %, p = 2.6e-8). The missing
   capability is not ranking; it is **region discovery** — deciding *where* the error
   population lives without being told.

## What this does not show

* It does not invalidate HO-61's family-A measurement. It bounds its interpretation:
  "best use of 16 probes on family A" ≠ "a selector that discovers useful probes".
* It does not show that no length-blind selector can work. It shows that *this* one
  (distinct-output count over the full version space) cannot, and explains why. A selector
  that first estimated the error region from the checks, or from active labelling, is
  untested.
* It does not show end-to-end search improvement. The primary endpoint is rejection of
  the near-miss set; the search-level replay is secondary and noisier (see limits).
* `DSB_MID`/`DSB_ML` receive a length hint and are exploratory, not candidate mechanisms.
  ORACLE uses N and is an upper bound, not deployable.

## Honest weaknesses

* **Constructed task family**, not `build_task_c`: the checks are 8 LONG bank inputs and
  the banks are fixed. This isolates the regime but is not the natural family-C generator.
* **Enriched population**: tasks are kept only if |N| ≥ 8. This conditions on a
  truth-labelled property of the task (not on the battery outcome); both arms face the
  same N, but the yield (20.9 %) and the conditioning are disclosed.
* **Replay is a model**, not the real synthesizer: it scans the precomputed version space
  in a shuffled order. It is reported but not gated. It also exposes a real limitation:
  ORACLE has more replay wrong accepts (131) than MID (93) despite covering N better,
  because many wrong programs are *not* short-consistent and ORACLE ignores them.
  Optimising N coverage is not the same as minimising all wrong accepts.
* One family, one host, one team; **external replications: 0**; delayed oracle labels
  assumed; no cost-competitiveness claim (DSB costs 500.7× the short arm).

## Compute

Precompute 10,956 programs × 379 bank inputs = 76.9 s. Confirmatory run 23.27 s for 480
tasks × 9 arms on one host. Selection compute is charged per row: DSB/DSBM 8,011.6 ops vs
16 for a fixed 16-input battery (500.7×); ORACLE 35,047 ops (2,190×). The cost is stated
in the primary table, not hidden.

## Next objective

The result identifies the missing capability precisely: **region discovery**. HO-63 should
test whether a selector can *infer* the band from observable structure without a length
hint — for example, by (a) estimating which probe lengths the visible checks already
constrain, (b) using active labelling to maximise reduction of the version space per
probe, or (c) meta-learning the band from a small number of *labelled* probe outcomes on
training tasks. The falsifiable target: on the same constructed family, a length-blind
selector that beats random mid (0.885) and approaches DSB_MID (0.914) at ≤2× the fixed
battery's selection cost. If no length-blind selector can beat random mid, then band
knowledge is a necessary input to acceptance-battery discovery, and the honest claim is
that CAIN-42 can *exploit* a known band but cannot yet *discover* it.

## Evidence

`RSI_HO62_PREREGISTRATION.json/.tsq/.tsr` (frozen before execution, pilot disclosed) ·
`RSI_HO62_RESULTS.json` (4,320 rows) · `verify_ho62_offline.py` (zero CAIN imports;
recomputes every mean, sign test, flag and verdict from raw rows; checks row coverage,
headroom, compositions, the identity rejection = n_rejected/|N|, the SHORT = 0
construction, and select-op accounting; `VERIFY_LOG.txt` PASS) · code
`cain/ho10_power/phase_ho62_nearmiss_battery.py` (hash matches prereg) · superseded design
`cain/ho10_power/phase_ho62a_search_endpoint_pilot.py`, preserved.
