"""RSI-HO-15d — pooled multi-beacon replication of the meta-discovery effect.

3 fresh drand beacons x 24 seeds = 72 independent seeds. Primary: pooled
held(A) - held(B_PAIR) >= +0.03 with CI low > 0. Heterogeneity: every beacon
must show a positive effect and every leave-one-beacon-out pooled CI must stay
above zero. FP parity per beacon: A_FP <= min(B_PAIR_FP, CM_FP).
"""
from __future__ import annotations

import hashlib
import json
import multiprocessing as mp
import pathlib
import statistics as st
import sys
import time

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.hda2_rsi.phase1_2_forensics import paired_stats
from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp
from cain.ho10_power.phase_ho15c_fp_parity import _job

OUT = REPO / "CAIN42_RSI_HO15D_POOLED_2026-12-12"
OUT.mkdir(exist_ok=True)
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
ARMS = ["A_DISCOVER", "B_PAIR", "B_BEAM", "B_TWOSTAGE", "C_ABLATED", "CM"]
N_PER_BEACON = 24


def main():
    beacons = []
    for _ in range(3):
        beacons.append(get_drand_beacon())
        time.sleep(31)
    seeds_by_beacon, seed_to_beacon = [], {}
    for bi, bc in enumerate(beacons):
        b = bytes.fromhex(bc["randomness"])
        sd = []
        for i in range(N_PER_BEACON):
            s = int.from_bytes(hashlib.sha256(b + f"|ho15d{bi}|".encode() + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + (9300000 + bi * 100000)
            while s in seed_to_beacon:
                i += 1
                s = int.from_bytes(hashlib.sha256(b + f"|ho15d{bi}|".encode() + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + (9300000 + bi * 100000)
            sd.append(s)
            seed_to_beacon[s] = bi
        seeds_by_beacon.append(sd)
    seeds = [s for sd in seeds_by_beacon for s in sd]

    pre = {"schema": "cain42.rsi_ho15d.pooled.preregistration.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": "RSI-HO-15D-POOLED-REPLICATION",
           "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "question": "Is the meta-loop's advantage over the fixed composition pair stable across three independent drand beacons?",
           "beacons": [{"round": b["round"], "randomness": b["randomness"],
                        "seeds": seeds_by_beacon[i]} for i, b in enumerate(beacons)],
           "n_seeds": len(seeds), "arms": ARMS,
           "primary": {"contrast": "held(A_DISCOVER) - held(B_PAIR)", "sesoi": 0.03,
                       "require_ci_low_gt_zero": True},
           "heterogeneity": "every beacon effect > 0 AND every leave-one-beacon-out pooled CI low > 0",
           "fp_parity": "A_FP <= min(B_PAIR_FP, CM_FP) per beacon and pooled",
           "decision_rule": "POOLED_META_DISCOVERY_SUPPORTED iff pooled mean >= +0.03, pooled CI low > 0, all 3 beacon effects > 0, all 3 leave-one-out CI lows > 0, and FP parity holds.",
           "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest()
                           for f in ("cain/ho10_power/phase_ho15d_pooled.py",
                                     "cain/ho10_power/phase_ho15c_fp_parity.py")}}
    pre_p = OUT / "RSI_HO15D_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, "seeds", len(seeds), flush=True)

    t0 = time.perf_counter()
    rows = []
    for a in ARMS:
        with mp.get_context("fork").Pool(6, maxtasksperchild=6) as pool:
            rows.extend(pool.map(_job, [(a, sd) for sd in seeds], chunksize=1))
    wall = round(time.perf_counter() - t0, 2)
    by = {}
    for r in rows:
        if "error" not in r:
            by.setdefault(r["arm"], {})[r["seed"]] = r
    summary = {}
    for a in ARMS:
        if a not in by:
            continue
        by_b = []
        for bi in range(3):
            ss = [s for s in seeds_by_beacon[bi] if s in by[a]]
            by_b.append(round(st.fmean(by[a][s]["held_solve"] for s in ss), 4) if ss else None)
        summary[a] = {"n": len(by[a]), "held_solve": round(st.fmean(by[a][s]["held_solve"] for s in seeds if s in by[a]), 6),
                      "fp": sum(by[a][s]["fp"] for s in seeds if s in by[a]),
                      "by_beacon": by_b}

    def vals(a, ss):
        return [by[a][s]["held_solve"] for s in ss if s in by[a]]

    pooled = paired_stats(vals("A_DISCOVER", seeds), vals("B_PAIR", seeds))
    beacon_eff = {}
    loo = {}
    for bi in range(3):
        ss = seeds_by_beacon[bi]
        beacon_eff[bi] = paired_stats(vals("A_DISCOVER", ss), vals("B_PAIR", ss))["mean"]
        rest = [s for bj in range(3) if bj != bi for s in seeds_by_beacon[bj]]
        loo[bi] = paired_stats(vals("A_DISCOVER", rest), vals("B_PAIR", rest))["ci95_t"][0]
    fp_parity = all(
        sum(by["A_DISCOVER"][s]["fp"] for s in seeds_by_beacon[bi] if s in by["A_DISCOVER"])
        <= min(sum(by["B_PAIR"][s]["fp"] for s in seeds_by_beacon[bi] if s in by["B_PAIR"]),
               sum(by["CM"][s]["fp"] for s in seeds_by_beacon[bi] if s in by["CM"]))
        for bi in range(3))
    flags = {
        "pooled_mean_ge_sesoi": pooled["mean"] >= 0.03,
        "pooled_ci_low_gt_zero": pooled["ci95_t"][0] > 0,
        "all_beacons_positive": all(v > 0 for v in beacon_eff.values()),
        "all_loo_positive": all(v > 0 for v in loo.values()),
        "fp_parity": fp_parity,
    }
    verdict = "POOLED_META_DISCOVERY_SUPPORTED" if all(flags.values()) else "POOLED_META_DISCOVERY_NOT_SUPPORTED"
    res = {"schema": "cain42.rsi_ho15d.pooled.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": "RSI-HO-15D-POOLED-REPLICATION", "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "n_seeds": len(seeds), "arms": summary,
           "pooled_A_minus_B_PAIR": pooled, "beacon_effects": beacon_eff,
           "leave_one_out_ci_low": loo, "fp_parity": fp_parity, "flags": flags,
           "verdict": verdict, "raw_rows": rows, "errors": len([r for r in rows if "error" in r])}
    (OUT / "RSI_HO15D_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("\n=== VERDICT:", verdict, "===")
    for a, s in summary.items():
        print(f"  {a:12s} held={s['held_solve']:.4f} by_beacon={s['by_beacon']} fp={s['fp']}")
    print("pooled", pooled)
    print("beacon effects", beacon_eff, "LOO CI low", loo, "flags", flags)


if __name__ == "__main__":
    main()
