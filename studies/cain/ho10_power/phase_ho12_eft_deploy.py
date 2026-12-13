"""RSI-HO-12: end-to-end deployment trial of the only supported selection
mechanism — efficiency-aware tie-break (EFT).

HO-11 showed, in simulation on a held-out architecture pool, that choosing the
measured-cheapest member of the delta-equivalence tier costs ~0.006-0.008
capability for ~12-15% less per-run compute.  Simulation is not deployment.
This study runs the loop for real:

  1. measure a fresh board (10 P_C architectures x 24 fresh task draws);
  2. ARGMAX arm: deploy the board's best architecture;
     EFT arm: deploy the cheapest architecture inside the board's delta-tier;
  3. deploy both (plus the static Q1 baseline and the compute-matched
     nonrecursive control) on 48 fresh seeds over the 5 untouched domains;
  4. measure capability AND total operations.

Preregistered decision
----------------------
  P1 non-inferiority:  capability(EFT) - capability(ARGMAX) >= -0.03
                       with 95% CI low > -0.05
  P2 compute:          ops(EFT) / ops(ARGMAX) <= 0.90
  P3 integrity:        zero false positives in the EFT arm
  EFT_DEPLOYMENT_SUPPORTED iff P1 and P2 and P3.

Secondary (reported, not gating): ARGMAX - CM, Q1 - CM, and the realized
per-arm ops.  If EFT and ARGMAX select the same architecture, P2 fails and the
result is honestly negative.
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

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.ho10_power.board_power import STATUS, board_run  # noqa: E402
from cain.ho10_power.holdout_pool import POOL_NAME, FRESH2_POOL  # noqa: E402
from cain.hda2_rsi.phase1_2_forensics import paired_stats  # noqa: E402
from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, holm_bonferroni, tsr_stamp  # noqa: E402
from cain.meta_evo_v5.lodo_meta_evolver_v5 import V5_BASE_ARCHITECTURES  # noqa: E402
from cain.meta_evo_v5.phase_rsi_ho7_cm_confirm import _run as deploy  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO12_2026-12-12"
OUT.mkdir(exist_ok=True)
DELTA = 0.03
N_SEL = 24
N_SEEDS = 48


def _job_board(a):
    pool, name, sd = a
    try:
        return board_run(pool, name, sd)
    except Exception as e:  # noqa: BLE001
        return {"pool": pool, "arch": name, "draw": sd, "error": f"{type(e).__name__}: {e}"}


def _job_deploy(a):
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
    sel_draws = derive(sel_beacon, b"|ho12sel|", N_SEL, 4000000)
    dseed_beacon = get_drand_beacon()
    seeds = derive(dseed_beacon, b"|ho12dep|", N_SEEDS, 5000000)

    code_hashes = {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
        "cain/ho10_power/board_power.py",
        "cain/ho10_power/holdout_pool.py",
        "cain/ho10_power/phase_ho12_eft_deploy.py",
        "cain/meta_evo_v7/hard_family.py",
        "cain/meta_evo_v5/lodo_meta_evolver_v5.py",
        "cain/meta_evo_v5/phase_rsi_ho6_confirmatory.py",
        "cain/meta_evo_v5/phase_rsi_ho7_cm_confirm.py",
    )}
    pre = {
        "schema": "cain42.rsi_ho12.eft_deploy.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-12-EFT-DEPLOYMENT",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does the HO-11 efficiency tie-break produce a real compute saving "
                    "at non-inferior capability in an end-to-end deployment on untouched domains?",
        "pool": FRESH2_POOL, "pool_name": POOL_NAME,
        "selection_draws": sel_draws, "deployment_seeds": seeds,
        "delta": DELTA, "n_seeds": N_SEEDS,
        "selection_rule": {
            "ARGMAX": "architecture with the highest mean solve on the 24-draw board",
            "EFT": "architecture with the lowest mean measured board_ops inside the "
                   "delta=0.03 tier around the board maximum",
        },
        "arms": {"EFT_ARCH": 2, "ARGMAX_ARCH": 2, "LEVEL3_STATIC_Q1": 3,
                 "COMPUTE_MATCHED_UNIVERSAL_NONREC": 0},
        "primary": {"P1": "cap(EFT)-cap(ARGMAX) >= -0.03 and CI low > -0.05",
                    "P2": "ops(EFT)/ops(ARGMAX) <= 0.90",
                    "P3": "zero false positives in the EFT arm"},
        "decision_rule": "EFT_DEPLOYMENT_SUPPORTED iff P1 and P2 and P3; else EFT_DEPLOYMENT_NOT_SUPPORTED.",
        "claim_policy": "Deployment trial on a fresh board and fresh seeds. No AGI/RSI/Level-E upgrade.",
        "randomness_beacons": {"selection": sel_beacon, "deployment": dseed_beacon},
        "code_hashes": code_hashes,
    }
    pre_p = OUT / "RSI_HO12_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    # 1. fresh board
    jobs = [(POOL_NAME, n, sd) for n in FRESH2_POOL for sd in sel_draws]
    with mp.get_context("fork").Pool(6, maxtasksperchild=24) as pool:
        brows = pool.map(_job_board, jobs, chunksize=1)
    berr = [r for r in brows if "error" in r]
    cell = {}
    for r in brows:
        if "error" not in r:
            cell.setdefault(r["arch"], {})[r["draw"]] = r
    archs = [a for a in FRESH2_POOL if a in cell]
    means = {a: st.fmean(cell[a][s]["solve"] for s in sel_draws) for a in archs}
    ops = {a: st.fmean(cell[a][s]["board_ops"] for s in sel_draws) for a in archs}
    best_mean = max(means.values())
    tier = sorted(a for a in archs if means[a] >= best_mean - DELTA - 1e-12)
    argmax = max(means, key=lambda a: (means[a], a))
    eft = min(tier, key=lambda a: (ops[a], a))
    print("argmax", argmax, "eft", eft, "tier", len(tier), flush=True)

    # 2. deploy
    arch_of = {"EFT_ARCH": FRESH2_POOL[eft], "ARGMAX_ARCH": FRESH2_POOL[argmax],
               "LEVEL3_STATIC_Q1": V5_BASE_ARCHITECTURES["L3_Q1_COUPLED"],
               "COMPUTE_MATCHED_UNIVERSAL_NONREC": None}
    gens = {"EFT_ARCH": 2, "ARGMAX_ARCH": 2, "LEVEL3_STATIC_Q1": 3,
            "COMPUTE_MATCHED_UNIVERSAL_NONREC": 0}
    dj = [(a, sd, arch_of[a], gens[a]) for a in arch_of for sd in seeds]
    with mp.get_context("fork").Pool(6, maxtasksperchild=12) as pool:
        drows = pool.map(_job_deploy, dj, chunksize=1)
    wall = round(time.perf_counter() - t0, 2)
    derr = [r for r in drows if "error" in r]
    by = {}
    for r in drows:
        if "error" not in r:
            by.setdefault(r["arm"], {})[r["seed"]] = r
    val = lambda a, k: [by[a][s][k] for s in seeds if s in by.get(a, {})]
    summary = {}
    for a in arch_of:
        if a not in by:
            continue
        sv = val(a, "unseen_5dom_solve")
        summary[a] = {"n": len(sv), "mean": round(st.fmean(sv), 6),
                      "sd": round(st.stdev(sv), 6) if len(sv) > 1 else 0.0,
                      "ops_mean": round(st.fmean(val(a, "full_ops")), 1),
                      "fp": sum(val(a, "false_positives")),
                      "cap_per_10k": round(st.fmean(sv) / max(0.1, st.fmean(val(a, "full_ops")) / 1e4), 6)}

    h1 = paired_stats(val("EFT_ARCH", "unseen_5dom_solve"), val("ARGMAX_ARCH", "unseen_5dom_solve"))
    ratio = summary["EFT_ARCH"]["ops_mean"] / summary["ARGMAX_ARCH"]["ops_mean"]
    fp = summary["EFT_ARCH"]["fp"]
    p1 = bool(h1["mean"] >= -0.03 and h1["ci95_t"][0] > -0.05)
    p2 = bool(ratio <= 0.90)
    p3 = bool(fp == 0)
    verdict = "EFT_DEPLOYMENT_SUPPORTED" if (p1 and p2 and p3) else "EFT_DEPLOYMENT_NOT_SUPPORTED"

    sec = {}
    if "COMPUTE_MATCHED_UNIVERSAL_NONREC" in summary:
        for a in ("ARGMAX_ARCH", "EFT_ARCH", "LEVEL3_STATIC_Q1"):
            if a in summary:
                sec[f"{a}_minus_CM"] = paired_stats(val(a, "unseen_5dom_solve"),
                                                    val("COMPUTE_MATCHED_UNIVERSAL_NONREC", "unseen_5dom_solve"))

    res = {
        "schema": "cain42.rsi_ho12.eft_deploy.results.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": pre["study_id"], "prereg_sha256": pre_sha,
        "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
        "selection": {
            "draws": sel_draws,
            "board": {a: {"solve": [cell[a][s]["solve"] for s in sel_draws],
                          "board_ops": [cell[a][s]["board_ops"] for s in sel_draws]}
                      for a in archs},
            "means": {a: round(means[a], 6) for a in archs},
            "ops": {a: round(ops[a], 1) for a in archs},
            "tier": tier, "argmax": argmax, "eft": eft,
            "argmax_ops": round(ops[argmax], 1), "eft_ops": round(ops[eft], 1),
            "same_architecture": argmax == eft,
        },
        "deployment_seeds": seeds, "arms": summary, "raw_rows": drows,
        "h1_eft_minus_argmax": h1, "ops_ratio_eft_over_argmax": round(ratio, 4),
        "false_positives_eft": fp,
        "primary_flags": {"P1": p1, "P2": p2, "P3": p3},
        "secondary": sec, "verdict": verdict,
        "errors": {"board": len(berr), "deploy": len(derr)},
    }
    (OUT / "RSI_HO12_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")

    print("\n=== RSI-HO-12 ===")
    print("tier", len(tier), "argmax", argmax, "eft", eft, "same", argmax == eft)
    for a, s in summary.items():
        print(f"  {a:32s} cap={s['mean']:.4f} ops={s['ops_mean']:.0f} fp={s['fp']} cap/10k={s['cap_per_10k']:.4f}")
    print("  EFT-ARGMAX", h1, "ratio", round(ratio, 4), "fp", fp)
    print("  flags", p1, p2, p3, "->", verdict)


if __name__ == "__main__":
    main()
