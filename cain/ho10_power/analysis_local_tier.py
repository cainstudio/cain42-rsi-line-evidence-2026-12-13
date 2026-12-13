#!/usr/bin/env python3
"""Post-hoc discriminator: is the top-tier "degeneracy" a small-sample artifact?

Alternative explanation (H_UNDERPOWER): with more board draws the estimated tier
would shrink toward 1, i.e. the arms are truly distinguishable and the earlier
tier was noise.

Test.  For a board of M draws sampled from the pool, compute the *local* tier
size on the board's own means at delta=0.03, as a function of M.

  * H_UNDERPOWER predicts local tier size -> 1 as M grows.
  * H_TRUE_EQUIVALENCE predicts local tier size -> the full-sample tier size
    (7-8 of 10) as M grows: small M *understates* the tier because the board
    maximum is inflated by the winner's curse.

This script reads only the already-published score matrices (no new engine runs)
and uses deterministic seeds.  It is explicitly POST-HOC / exploratory: the
hypothesis was formed after seeing the HO-10P power curve.

Output: CAIN42_RSI_HO10P_2026-12-12/RSI_HO10P_ADDENDUM_LOCAL_TIER.json
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import random
import statistics as st
import sys

REPO = pathlib.Path("/root/cain-studio-platform")
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
DELTA = 0.03
M_GRID = [4, 8, 12, 16, 24, 32, 48, 64, 96]
REPS = 2000
OUT = REPO / "CAIN42_RSI_HO10P_2026-12-12" / "RSI_HO10P_ADDENDUM_LOCAL_TIER.json"


def seed_int(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def analyse(S: dict[str, list[float]], tag: str) -> dict:
    archs = list(S)
    n = len(S[archs[0]])
    out = {}
    for M in M_GRID:
        if M > n:
            continue
        sizes, spreads, top_means = [], [], []
        for rep in range(REPS):
            rng = random.Random(seed_int("localtier", tag, M, rep))
            means = {a: st.fmean([S[a][i] for i in rng.sample(range(n), M)]) for a in archs}
            best = max(means.values())
            sizes.append(sum(1 for v in means.values() if v >= best - DELTA - 1e-12))
            spreads.append(best - min(means.values()))
            top_means.append(best)
        out[M] = {
            "local_tier_mean": round(st.fmean(sizes), 4),
            "local_tier_median": st.median(sizes),
            "spread_mean": round(st.fmean(spreads), 4),
            "board_max_mean": round(st.fmean(top_means), 4),
        }
    # full-sample (all draws) tier for reference
    fm = {a: st.fmean(S[a]) for a in archs}
    best = max(fm.values())
    out["full_sample"] = {
        "tier_size": sum(1 for v in fm.values() if v >= best - DELTA - 1e-12),
        "tier": sorted(a for a in archs if fm[a] >= best - DELTA - 1e-12),
        "spread": round(best - min(fm.values()), 4),
    }
    return out


def main() -> int:
    d10 = json.loads((REPO / "CAIN42_RSI_HO10P_2026-12-12" / "RSI_HO10P_RESULTS.json").read_text())
    d11 = json.loads((REPO / "CAIN42_RSI_HO11_2026-12-12" / "RSI_HO11_RESULTS.json").read_text())

    pools = {}
    for p in d10["board"]:
        pools[p] = analyse({a: d10["board"][p][a]["solve"] for a in d10["board"][p]}, p)
    pools[d11["pool_name"]] = analyse({a: v["solve"] for a, v in d11["board"].items()},
                                      d11["pool_name"])

    # adjudicate
    verdicts = {}
    for p, tab in pools.items():
        Ms = sorted(k for k in tab if isinstance(k, int))
        first, last = tab[Ms[0]]["local_tier_mean"], tab[Ms[-1]]["local_tier_mean"]
        full = tab["full_sample"]["tier_size"]
        monotone = all(tab[Ms[i]]["local_tier_mean"] <= tab[Ms[i + 1]]["local_tier_mean"] + 1e-9
                       for i in range(len(Ms) - 1))
        verdicts[p] = {
            "tier_at_Mmin": first, "tier_at_Mmax": last, "full_sample_tier": full,
            "monotone_increasing": bool(monotone),
            "shrinks_toward_one": bool(last <= 1.5),
            "grows_toward_fullsample": bool(last >= 0.75 * full),
            "classification_rule": "TRUE_EQUIVALENCE iff tier grows monotonically with M, "
                                   "reaches >=4 of 10 at the largest M, and does not shrink toward 1; "
                                   "else UNDERPOWERED_OR_MIXED. (Post-hoc rule; raw curve is reported.)",
            "verdict": ("TRUE_EQUIVALENCE" if (monotone and last >= 4.0 and not last <= 1.5)
                        else "UNDERPOWERED_OR_MIXED"),
        }

    out = {
        "schema": "cain42.rsi_ho10p.addendum.local_tier.v1",
        "organization": "FIRME AI CORPORATION",
        "status_line": STATUS,
        "class": "POST-HOC exploratory discriminator (hypothesis formed after HO-10P power curve)",
        "question": "Is the top-tier degeneracy a small-sample artifact (H_UNDERPOWER) or a true equivalence (H_TRUE_EQUIVALENCE)?",
        "method": "local tier size on the board's own means vs board size M, deterministic seeds",
        "delta": DELTA, "replicates": REPS, "m_grid": M_GRID,
        "source_matrices": {
            "HO10P": "RSI_HO10P_RESULTS.json#board",
            "HO11": "RSI_HO11_RESULTS.json#board",
        },
        "pools": pools, "verdicts": verdicts,
        "code_sha256": hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest(),
    }
    OUT.write_text(json.dumps(out, indent=1) + "\n")
    print("=" * 72)
    for p, tab in pools.items():
        print(f"\n{p}  (full-sample tier {tab['full_sample']['tier_size']}/{len(d10['board'].get(p, {})) or 10})")
        for M in sorted(k for k in tab if isinstance(k, int)):
            print(f"  M={M:3d}  local_tier={tab[M]['local_tier_mean']:.2f}  "
                  f"spread={tab[M]['spread_mean']:.3f}  board_max={tab[M]['board_max_mean']:.3f}")
        print("  ->", verdicts[p]["verdict"])
    print("\nwrote", OUT.relative_to(REPO))
    return 0


if __name__ == "__main__":
    sys.exit(main())
