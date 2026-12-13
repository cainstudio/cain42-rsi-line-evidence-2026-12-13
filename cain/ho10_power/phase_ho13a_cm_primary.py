"""RSI-HO-13A: PRIMARY replication of the compute-matched capability signal.

HO-12 produced, as a *secondary* endpoint, ARGMAX(2-gen board selection) −
compute-matched nonrecursive control (CM) = +0.315 (44/48 wins, 0 FP) at
1.0246x per-task ops, on the P_C pool.  A secondary endpoint is not a result
until it is replicated as a primary one.

This study replicates it on a **fourth, never-evaluated architecture pool P_F**,
with fresh selection draws and fresh deployment seeds, and pretests the honest
compute question by making the *full-lifecycle* ratio co-primary:

  C1 capability : cap(ARGMAX) - cap(CM) >= +0.03, 95% CI low > 0, 0 FP
  C2 compute    : (board_ops + N*ops(ARGMAX)) / (N*ops(CM)) <= 1.10
                  at the preregistered stream length N = 5000

Both must hold for CM_SELECTOR_REPLICATED.  Per-task ratios and break-even N
are also reported so the short-stream reality is visible.
"""
from __future__ import annotations

import hashlib
import json
import multiprocessing as mp
import pathlib
import random
import statistics as st
import sys
import time
from typing import Any

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.ho10_power.board_power import STATUS, POOLS, board_run  # noqa: E402
from cain.hda2_rsi.phase1_2_forensics import paired_stats  # noqa: E402
from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.meta_evo_v5.lodo_meta_evolver_v5 import V5_BASE_ARCHITECTURES  # noqa: E402
from cain.meta_evo_v5.phase_rsi_ho7_cm_confirm import _run as deploy  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO13A_CM_PRIMARY_2026-12-12"
OUT.mkdir(exist_ok=True)
POOL_NAME = "P_F_FOURTH"
N_SEL = 24
N_SEEDS = 48
STREAM_N = 5000


def _arch(name: str, **kw: Any) -> dict[str, Any]:
    base = dict(level=4, screen_mode="entropy_strata", screen_k=4,
                sequential_racing=True, max_arity=2, agnostic_synergy=True,
                cumulative_refine=True, thompson_bandit=False,
                plateau_early_stop=True, cand_cap=10)
    base.update(kw)
    base["name"] = name
    base["mechanism"] = name.lower()
    return base


POOL_F = {
    "K1_RS_C8_A2_S4": _arch("K1_RS_C8_A2_S4", screen_k=4, cand_cap=8),
    "K2_RS_TS_C11_A3_S5": _arch("K2_RS_TS_C11_A3_S5", screen_k=5, max_arity=3, thompson_bandit=True, cand_cap=11),
    "K3_S_C7_A2_S2": _arch("K3_S_C7_A2_S2", screen_mode="interleaved_fixed", screen_k=2,
                           sequential_racing=False, agnostic_synergy=False, cand_cap=7),
    "K4_RS_C9_A1_S3": _arch("K4_RS_C9_A1_S3", screen_k=3, max_arity=1, cand_cap=9),
    "K5_RS_C12_A3_S4N": _arch("K5_RS_C12_A3_S4N", screen_k=4, max_arity=3, agnostic_synergy=False, cand_cap=12),
    "K6_S_C14_A3_S6": _arch("K6_S_C14_A3_S6", screen_mode="interleaved_fixed", screen_k=6,
                            max_arity=3, cand_cap=14),
    "K7_RS_TS_C6_A2_S2": _arch("K7_RS_TS_C6_A2_S2", screen_k=2, thompson_bandit=True, cand_cap=6),
    "K8_RS_C10_A2_S5N": _arch("K8_RS_C10_A2_S5N", screen_k=5, agnostic_synergy=False, cand_cap=10),
    "K9_S_C8_A1_S3N": _arch("K9_S_C8_A1_S3N", screen_mode="interleaved_fixed", screen_k=3,
                            sequential_racing=False, max_arity=1, agnostic_synergy=False, cand_cap=8),
    "K10_RS_C13_A3_S7": _arch("K10_RS_C13_A3_S7", screen_k=7, max_arity=3, cand_cap=13),
}
POOLS[POOL_NAME] = POOL_F


def _jb(a):
    pool, name, sd = a
    try:
        return board_run(pool, name, sd)
    except Exception as e:  # noqa: BLE001
        return {"pool": pool, "arch": name, "draw": sd, "error": f"{type(e).__name__}: {e}"}


def _jd(a):
    try:
        return deploy(*a)
    except Exception as e:  # noqa: BLE001
        return {"arm": a[0], "seed": a[1], "error": f"{type(e).__name__}: {e}"}


def derive(beacon, tag, n, base):
    b = bytes.fromhex(beacon["randomness"])
    out, i = [], 0
    while len(out) < n:
        s = int.from_bytes(hashlib.sha256(b + tag + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + base
        if s not in out:
            out.append(s)
        i += 1
    return out


def main():
    sel_beacon = get_drand_beacon()
    sel_draws = derive(sel_beacon, b"|ho13asel|", N_SEL, 7000000)
    dep_beacon = get_drand_beacon()
    seeds = derive(dep_beacon, b"|ho13adep|", N_SEEDS, 8000000)

    pre = {
        "schema": "cain42.rsi_ho13a.cm.primary.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-13A-CM-PRIMARY",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does the HO-12 secondary compute-matched capability signal replicate as a primary endpoint?",
        "pool": POOL_F, "pool_name": POOL_NAME,
        "selection_draws": sel_draws, "deployment_seeds": seeds,
        "n_seeds": N_SEEDS, "stream_n_for_compute_gate": STREAM_N,
        "arms": {"ARGMAX_ARCH": 2, "LEVEL3_STATIC_Q1": 3,
                 "COMPUTE_MATCHED_UNIVERSAL_NONREC": 0},
        "co_primary": {
            "C1": "cap(ARGMAX)-cap(CM) >= 0.03, 95% CI low > 0, 0 FP",
            "C2": "(board_ops + N*ops(ARGMAX))/(N*ops(CM)) <= 1.10 at N=5000",
        },
        "decision": "CM_SELECTOR_REPLICATED iff C1 and C2; else CM_SELECTOR_NOT_REPLICATED.",
        "disclosure": "Per-task ops ratio and break-even N are reported; the claim is a long-stream claim.",
        "randomness_beacons": {"selection": sel_beacon, "deployment": dep_beacon},
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/board_power.py", "cain/ho10_power/phase_ho13a_cm_primary.py",
            "cain/meta_evo_v7/hard_family.py", "cain/meta_evo_v5/lodo_meta_evolver_v5.py",
            "cain/meta_evo_v5/phase_rsi_ho6_confirmatory.py",
            "cain/meta_evo_v5/phase_rsi_ho7_cm_confirm.py")},
    }
    pre_p = OUT / "RSI_HO13A_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    jobs = [(POOL_NAME, n, sd) for n in POOL_F for sd in sel_draws]
    with mp.get_context("fork").Pool(6, maxtasksperchild=24) as pool:
        brows = pool.map(_jb, jobs, chunksize=1)
    berr = [r for r in brows if "error" in r]
    cell = {}
    for r in brows:
        if "error" not in r:
            cell.setdefault(r["arch"], {})[r["draw"]] = r
    archs = [a for a in POOL_F if a in cell]
    means = {a: st.fmean(cell[a][s]["solve"] for s in sel_draws) for a in archs}
    top = max(means, key=lambda a: (means[a], a))
    board_ops = 0.0
    for a in archs:
        board_ops += sum(cell[a][s]["board_ops"] for s in sel_draws)
    tier = [a for a in archs if means[a] >= means[top] - 0.03 - 1e-12]
    print("selected", top, "tier", len(tier), "board_ops", int(board_ops), flush=True)

    arch_of = {"ARGMAX_ARCH": POOL_F[top],
               "LEVEL3_STATIC_Q1": V5_BASE_ARCHITECTURES["L3_Q1_COUPLED"],
               "COMPUTE_MATCHED_UNIVERSAL_NONREC": None}
    gens = {"ARGMAX_ARCH": 2, "LEVEL3_STATIC_Q1": 3, "COMPUTE_MATCHED_UNIVERSAL_NONREC": 0}
    dj = [(a, sd, arch_of[a], gens[a]) for a in arch_of for sd in seeds]
    with mp.get_context("fork").Pool(6, maxtasksperchild=12) as pool:
        drows = pool.map(_jd, dj, chunksize=1)
    wall = round(time.perf_counter() - t0, 2)
    derr = [r for r in drows if "error" in r]
    by = {}
    for r in drows:
        if "error" not in r:
            by.setdefault(r["arm"], {})[r["seed"]] = r
    val = lambda a, k: [by[a][s][k] for s in seeds]
    summary = {}
    for a in arch_of:
        sv = val(a, "unseen_5dom_solve")
        ov = val(a, "full_ops")
        summary[a] = {"n": len(sv), "mean": round(st.fmean(sv), 6),
                      "ops_mean": round(st.fmean(ov), 1),
                      "fp": sum(val(a, "false_positives"))}

    h1 = paired_stats(val("ARGMAX_ARCH", "unseen_5dom_solve"),
                      val("COMPUTE_MATCHED_UNIVERSAL_NONREC", "unseen_5dom_solve"))
    per_task = summary["ARGMAX_ARCH"]["ops_mean"] / summary["COMPUTE_MATCHED_UNIVERSAL_NONREC"]["ops_mean"]
    lifecycle = (board_ops + STREAM_N * summary["ARGMAX_ARCH"]["ops_mean"]) / \
                (STREAM_N * summary["COMPUTE_MATCHED_UNIVERSAL_NONREC"]["ops_mean"])
    fp = summary["ARGMAX_ARCH"]["fp"]
    c1 = bool(h1["mean"] >= 0.03 and h1["ci95_t"][0] > 0 and fp == 0)
    c2 = bool(lifecycle <= 1.10)
    verdict = "CM_SELECTOR_REPLICATED" if (c1 and c2) else "CM_SELECTOR_NOT_REPLICATED"
    # break-even N for 1.10 and 1.00
    d_ops = summary["ARGMAX_ARCH"]["ops_mean"] - summary["COMPUTE_MATCHED_UNIVERSAL_NONREC"]["ops_mean"]
    be110 = (board_ops / (1.10 * summary["COMPUTE_MATCHED_UNIVERSAL_NONREC"]["ops_mean"]
                          - summary["ARGMAX_ARCH"]["ops_mean"])) if d_ops < 0.10 * summary["COMPUTE_MATCHED_UNIVERSAL_NONREC"]["ops_mean"] else None
    be100 = (board_ops / d_ops) if d_ops > 0 else None

    res = {
        "schema": "cain42.rsi_ho13a.cm.primary.results.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": pre["study_id"], "prereg_sha256": pre_sha,
        "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
        "selection": {"draws": sel_draws, "selected": top, "tier": tier,
                      "board_ops": round(board_ops, 1),
                      "means": {a: round(means[a], 6) for a in archs},
                      "board": {a: {"solve": [cell[a][s]["solve"] for s in sel_draws],
                                    "board_ops": [cell[a][s]["board_ops"] for s in sel_draws]}
                                for a in archs}},
        "deployment_seeds": seeds, "arms": summary, "raw_rows": drows,
        "h1_argmax_minus_cm": h1,
        "ops_ratio_per_task": round(per_task, 4),
        "full_lifecycle_ratio_at_N": round(lifecycle, 4),
        "stream_n": STREAM_N,
        "breakeven_n_1_10": round(be110, 0) if be110 else None,
        "breakeven_n_1_00": round(be100, 0) if be100 else None,
        "flags": {"C1": c1, "C2": c2},
        "verdict": verdict,
        "errors": {"board": len(berr), "deploy": len(derr)},
    }
    (OUT / "RSI_HO13A_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-13A ===")
    for a, s in summary.items():
        print(f"  {a:32s} cap={s['mean']:.4f} ops={s['ops_mean']:.0f} fp={s['fp']}")
    print("  ARGMAX-CM", h1, "per-task", round(per_task, 4),
          "lifecycle@N=5000", round(lifecycle, 4))
    print("  flags", c1, c2, "breakeven 1.10:", res["breakeven_n_1_10"], "->", verdict)


if __name__ == "__main__":
    main()
