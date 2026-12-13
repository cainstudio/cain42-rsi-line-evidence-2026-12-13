"""RSI-HO-13B: does a genuinely spread architecture pool restore identifiability?

The HO-10P/11 law predicts that exact Top-1 selection is impossible because the
candidate pool is a broad equivalence class.  The strong form of that law is
falsifiable: build a pool with deliberately separated capability levels and see
whether exact Top-1 identification returns.

Preregistered
-------------
divergence gate : on both cross-fit folds the delta=0.03 tier around the best
                  contains <= 4 of 12 architectures AND the max-min spread is
                  >= 0.10.
primary         : P(exact Top-1 at M=32 draws/arch) >= 0.60 on the held-out
                  fold half (chance = 1/12 = 0.083).

Decision
--------
DIVERSITY_GATE_RESTORES_IDENTIFIABILITY iff both hold.
If the gate fails      -> SUBSTRATE_CANNOT_SUPPORT_SELECTION (law confirmed).
If gate passes but the
primary fails          -> DIVERGENCE_INSUFFICIENT_FOR_IDENTIFIABILITY (new,
                          stronger law: spread alone does not buy identity
                          because the elite remains internally tied).
"""
from __future__ import annotations

import hashlib
import json
import math
import multiprocessing as mp
import pathlib
import random
import statistics as st
import sys
import time

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.ho10_power.board_power import STATUS, board_run, top_tier  # noqa: E402
from cain.ho10_power.diversity_pool import POOL_NAME, SPREAD_POOL  # noqa: E402
from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO13B_DIVERSITY_2026-12-12"
OUT.mkdir(exist_ok=True)
DELTA = 0.03
N_DRAWS = 96
M_GRID = [8, 16, 32, 48]
REPS = 2000


def _job(a):
    pool, name, sd = a
    try:
        return board_run(pool, name, sd)
    except Exception as e:  # noqa: BLE001
        return {"pool": pool, "arch": name, "draw": sd, "error": f"{type(e).__name__}: {e}"}


def derive(beacon, n, base):
    b = bytes.fromhex(beacon["randomness"])
    out, i = [], 0
    while len(out) < n:
        s = int.from_bytes(hashlib.sha256(b + b"|ho13b|" + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + base
        if s not in out:
            out.append(s)
        i += 1
    return out


def _si(*parts):
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def boot_ci(vals, seed, n=1200):
    rng = random.Random(seed)
    bs = sorted(st.fmean(rng.choice(vals) for _ in range(len(vals))) for _ in range(n))
    return [round(bs[int(0.025 * n)], 6), round(bs[int(0.975 * n) - 1], 6)]


def ranks(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2.0 + 1.0
        i = j + 1
    return r


def spearman(a, b):
    ra, rb = ranks(a), ranks(b)
    ma, mb = st.fmean(ra), st.fmean(rb)
    num = math.fsum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    da = math.sqrt(math.fsum((x - ma) ** 2 for x in ra))
    db = math.sqrt(math.fsum((y - mb) ** 2 for y in rb))
    return num / (da * db) if da > 1e-12 and db > 1e-12 else 0.0


def main():
    beacon = get_drand_beacon()
    draws = derive(beacon, N_DRAWS, 6000000)
    rng = random.Random(_si("ho13b|split", beacon["randomness"]))
    order = list(range(N_DRAWS))
    rng.shuffle(order)
    ha, hb = order[:N_DRAWS // 2], order[N_DRAWS // 2:]

    pre = {
        "schema": "cain42.rsi_ho13b.diversity.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-13B-DIVERSITY-GATE",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does a deliberately spread candidate pool restore exact Top-1 identifiability?",
        "pool": SPREAD_POOL, "pool_name": POOL_NAME,
        "draws": draws, "folds": {"A": ha, "B": hb},
        "delta": DELTA, "m_grid": M_GRID, "replicates": REPS,
        "gate": "tier size <= 4 of 12 AND max-min spread >= 0.10 on BOTH folds",
        "primary": "P(exact Top-1 at M=32) >= 0.60",
        "decision": "DIVERSITY_GATE_RESTORES_IDENTIFIABILITY iff gate AND primary; "
                    "gate fail -> SUBSTRATE_CANNOT_SUPPORT_SELECTION; "
                    "gate pass + primary fail -> DIVERGENCE_INSUFFICIENT_FOR_IDENTIFIABILITY",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/board_power.py", "cain/ho10_power/diversity_pool.py",
            "cain/ho10_power/phase_ho13b_diversity.py", "cain/meta_evo_v7/hard_family.py",
            "cain/meta_evo_v5/lodo_meta_evolver_v5.py",
            "cain/meta_evo_v5/phase_rsi_ho6_confirmatory.py",
            "cain/meta_evo_v5/phase_rsi_ho7_cm_confirm.py")},
    }
    pre_p = OUT / "RSI_HO13B_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    jobs = [(POOL_NAME, n, sd) for n in SPREAD_POOL for sd in draws]
    with mp.get_context("fork").Pool(6, maxtasksperchild=24) as pool:
        rows = pool.map(_job, jobs, chunksize=1)
    wall = round(time.perf_counter() - t0, 2)
    errs = [r for r in rows if "error" in r]
    cell = {}
    for r in rows:
        if "error" not in r:
            cell.setdefault(r["arch"], {})[r["draw"]] = r
    archs = [a for a in SPREAD_POOL if a in cell]
    S = {a: [cell[a][s]["solve"] for s in draws] for a in archs}
    O = {a: [cell[a][s]["board_ops"] for s in draws] for a in archs}

    folds, power = {}, {}
    for fname, eidx, ridx in (("A_eval_B_ref", ha, hb), ("B_eval_A_ref", hb, ha)):
        rm = {a: st.fmean(S[a][i] for i in ridx) for a in archs}
        tier = top_tier(rm, DELTA)
        spread = max(rm.values()) - min(rm.values())
        folds[fname] = {"ref_means": {a: round(rm[a], 6) for a in archs},
                        "ref_top1": max(rm, key=lambda a: (rm[a], a)),
                        "tier": tier, "tier_size": len(tier),
                        "spread": round(spread, 6),
                        "gate_pass": bool(len(tier) <= 4 and spread >= 0.10)}
    for M in M_GRID:
        exact, tierhit, runs = [], [], []
        for rep in range(REPS):
            rng2 = random.Random(_si("ho13b|pow", M, rep))
            for eidx, ridx in ((ha, hb), (hb, ha)):
                rm = {a: st.fmean(S[a][i] for i in ridx) for a in archs}
                tier = set(top_tier(rm, DELTA))
                target = max(rm, key=lambda a: (rm[a], a))
                means = {a: st.fmean([S[a][i] for i in rng2.sample(eidx, M)]) for a in archs}
                pick = max(means, key=lambda a: (means[a], a))
                exact.append(1.0 if pick == target else 0.0)
                tierhit.append(1.0 if pick in tier else 0.0)
                runs.append(M * len(archs))
        power[M] = {"p_exact": round(st.fmean(exact), 4),
                    "p_exact_ci": boot_ci(exact, _si("ho13b|ex", M)),
                    "p_tier_hit": round(st.fmean(tierhit), 4),
                    "chance_exact": round(1.0 / len(archs), 4),
                    "runs": int(st.fmean(runs)),
                    "board_ops_mean": round(st.fmean(runs) * st.fmean(st.fmean(O[a]) for a in archs), 1)}

    gate = all(f["gate_pass"] for f in folds.values())
    primary = bool(power[32]["p_exact"] >= 0.60)
    if gate and primary:
        verdict = "DIVERSITY_GATE_RESTORES_IDENTIFIABILITY"
    elif not gate:
        verdict = "SUBSTRATE_CANNOT_SUPPORT_SELECTION"
    else:
        verdict = "DIVERGENCE_INSUFFICIENT_FOR_IDENTIFIABILITY"

    # reference stats on the full 96 draws
    fm = {a: st.fmean(S[a]) for a in archs}
    full_tier = top_tier(fm, DELTA)
    out = {
        "schema": "cain42.rsi_ho13b.diversity.results.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": pre["study_id"], "prereg_sha256": pre_sha,
        "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
        "pool_name": POOL_NAME, "draws": draws, "folds_idx": {"A": ha, "B": hb},
        "board": {a: {"solve": S[a], "board_ops": O[a]} for a in archs},
        "folds": folds, "power": power,
        "full_sample": {"means": {a: round(fm[a], 6) for a in archs},
                        "spread": round(max(fm.values()) - min(fm.values()), 6),
                        "tier": full_tier, "tier_size": len(full_tier)},
        "gate_pass": gate, "primary_pass": primary, "verdict": verdict,
        "errors": len(errs),
    }
    (OUT / "RSI_HO13B_RESULTS.json").write_text(json.dumps(out, indent=1) + "\n")

    print("\n=== RSI-HO-13B ===")
    for f, v in folds.items():
        print(f"  {f}: tier={v['tier_size']} spread={v['spread']:.3f} top={v['ref_top1']} gate={v['gate_pass']}")
    for M, v in power.items():
        print(f"  M={M:2d} p_exact={v['p_exact']:.3f} CI={v['p_exact_ci']} p_tier={v['p_tier_hit']:.3f} chance={v['chance_exact']}")
    print("  full-sample spread", round(max(fm.values()) - min(fm.values()), 3),
          "tier", len(full_tier), sorted(full_tier))
    print("  gate", gate, "primary", primary, "->", verdict)


if __name__ == "__main__":
    main()
