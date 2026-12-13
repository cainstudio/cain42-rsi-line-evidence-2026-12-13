# RSI-HO-65 — sequential version-space pruning discovers the band that one-shot selection misses

**AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED**

**Study:** `RSI-HO-65-INDEPENDENT-SEQ` · **Prereg SHA-256:** `056948d0cbb34761…` (RFC-3161 verified, frozen before execution)
**Verdict:** **`BAND_DISCOVERY_SUPPORTED`** — GATE, S1–S5 all pass
**External replications: 0**

## Why this study

HO-62 measured the failure precisely: on a short-insufficient family, the one-shot disagreement selector (DSB) spends **14.7/16** probes on shorts, where every near-miss agrees by construction, and rejects **29 %** of the near-miss set — while a random **mid** battery rejects **88.5 %**. The band was the dominant variable, and the band was *given*. HO-63 then showed selection is a **label-saving** mechanism: 16 selected labels can beat 16 designed, but 64 designed labels beat 16 selected. The missing capability is **region discovery**: decide where the error population lives without a length hint.

This is an independent implementation of the textbook alternative — sequential version-space pruning — on fresh seeds, using the **full check-consistent version space**. It was frozen before the concurrent session's HO-64 result existed, and it does not share that code. A duplicate design of my own (HO-64, crashed before results) is preserved as `WITHDRAWN`.

## Mechanism (no length hint)

1. `V` = every catalog program that agrees with the true function on the 8 visible long checks (mean |V| is bimodal; median 25, max 2,076).
2. Repeat up to k times: among unqueried universe inputs (40 short + 40 mid + 40 long), pick the one whose output partition of `V` has **maximum entropy**; query its true label; prune `V` to programs matching that label.
3. Stop early if |V| ≤ 1; the queried inputs are the battery.

The selector is never told which band matters. It starts with shorts because `V` contains many short-varying programs, prunes them, and then must move to mid because the near-misses agree on every short input. One-shot top-k commits before any label, so it cannot make that move.

## Result (480 headroom tasks, k = 16 labels, fresh beacon seeds)

| arm | mean rejection of N | mid fraction | select ops/task |
|---|---:|---:|---:|
| SHORT | 0.000 | 0.00 | 32 |
| LONG | 0.255 | 0.00 | 32 |
| RAND | 0.752 | 0.33 | 32 |
| **MID (band given)** | **0.898** | **1.00** | 32 |
| DSB (one-shot, HO-62) | 0.294 | 0.07 | 5,144 |
| **SEQ (discovered)** | **0.937** | **0.73** | 302,344 |
| RANDSEQ (same cost, random query) | 0.750 | 0.33 | 302,344 |
| ORACLE (upper bound) | 0.976 | — | 117,654 |

Exact one-sided paired sign tests over tasks:

* `SEQ` vs `RAND`: **345/9, p = 6.1e-90**
* `SEQ` vs `DSB` (the HO-62 failure mode): **442/0, p = 8.8e-134**
* `SEQ` vs `MID` (band handed to the baseline): **162/89, p = 2.4e-6** — discovery beats the hint
* `SEQ` vs `RANDSEQ` (identical cost and pruning, random query): **358/5, p = 2.8e-99**
* `MID` vs `RAND`: 322/24, p = 4.7e-68 (the band effect replicates)

### Band discovery is visible step by step

| step | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| short | 273 | 182 | 143 | 124 | 125 | 110 | 103 | 80 |
| mid | 194 | 288 | 326 | 334 | 327 | 342 | 347 | 359 |
| long | 13 | 10 | 11 | 22 | 28 | 28 | 30 | 41 |

57 % of tasks start on a short probe; by step 2 mid is the majority, and by step 8 it is 75 %. This is the mechanism HO-62 named as missing, observed directly.

### Label-budget curve (prefixes of the same 32-label run)

| k | SHORT | MID | RAND | DSB | **SEQ** |
|---:|---:|---:|---:|---:|---:|
| 8 | 0.000 | 0.808 | 0.588 | 0.022 | **0.876** |
| 16 | 0.000 | 0.898 | 0.752 | 0.294 | **0.937** |
| 32 | 0.000 | 0.955 | 0.871 | 0.905 | **0.965** |

SEQ leads at every label budget, including against the band-given MID. DSB only recovers at k=32, when a 32-sample universe happens to include more mid inputs by chance.

## What this establishes — and what it does not

**Established:** with a **full** version-space belief, sequential information-gain pruning discovers the informative band without being told, beats a random labelling policy at identical cost, beats the one-shot selector almost perfectly, and is **significantly better than a battery handed the correct band** at the same label budget. This is a genuine capability result for the *selection* component, and it is the first mechanism in this line that satisfies the region-discovery requirement HO-62 set.

**Not established / limits:**
* **Compute is not competitive.** 302k select ops/task vs 32 for a static battery (~9,400×), because the full version space is re-scored at every step. This is a **label-saving** mechanism, not a compute-saving one; it is only rational when oracle labels are expensive.
* **Full-V belief may be undeployable.** It requires enumerating ~11k programs × 8 checks per task. The concurrent SEQ-2 uses the reachable search-order prefix (≤48 fits) and finds SEQ best on the end-to-end primary, but its frozen rule failed on a secondary metric by 0.0017 — so deployability at the reachable-V scale is **not yet confirmed**.
* **Constructed family, mechanistic endpoint.** The target is rejection of the near-miss set N, not end-to-end wrong accepts. HO-62 already showed the two can diverge.
* One family, one host, one team; delayed oracle labels costed at 1 op each; **external replications: 0**. Status unchanged.

## Compute

Precompute 10,956 programs × 379 bank inputs: 135.9 s. Confirmatory run: 133.0 s, 480 tasks × 8 arms × 3 label budgets = 11,520 rows. Selection ops charged per row: `|catalog|×|checks|` for the belief, plus `|U|×min(|V|,256)` per step; RANDSEQ is charged identically.

## Evidence

`RSI_HO65_PREREGISTRATION.json/.tsq/.tsr` (frozen before execution) · `RSI_HO65_RESULTS.json` (11,520 rows) · `verify_ho65_offline.py` (zero CAIN imports; recomputes every mean, sign test, curve, flag and verdict; checks SHORT rejection is identically zero, headroom, battery sizes/compositions, and the mechanism diagnostic; `VERIFY_LOG.txt` PASS) · code `cain/ho10_power/phase_ho65_independent_seq.py` (hash matches prereg) · withdrawn duplicate `CAIN42_RSI_HO64_SEQUENTIAL_BAND_2026-12-13/WITHDRAWN.md`.

## Next objective

HO-66 must make the belief **deployable without losing the discovery** and close the end-to-end gap:

1. Use the reachable search-order version space (≤48 fits) or a cached behaviour table as the belief; target **≤2× DSB select ops** rather than 9,400× the static battery.
2. Primary endpoint must be **end-to-end wrong accepts on the real synthesizer**, with N rejection as a mechanistic secondary — HO-62 already showed the endpoints can diverge.
3. Preregister a **single primary endpoint** and justify every margin by power. SEQ-2's frozen rule failed by 0.0017 on a secondary metric; that is a decision-rule defect, not a mechanism failure, and it must not recur.
4. Only then test whether the discovered policy can be **inherited** by a successor (the actual RSI question): does a second generation starting from the sequential selector improve faster than one starting from the static short battery?
