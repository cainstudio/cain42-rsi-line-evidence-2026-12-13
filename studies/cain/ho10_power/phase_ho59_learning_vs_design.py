"""RSI-HO-59 — does online self-repair beat a static, designed short-input battery?

HO-53/54/55 reported that an evaluator which adds its own detected counterexamples to its
acceptance battery (ONLINE) cuts wrong accepts, and that the gain is CONTENT-specific
because volume-matched random probe inputs did not reproduce it. HO-58 then showed the
cross-family version of that content is input LENGTH: random short inputs do as well as
the harvest. The within-family content controls were also long-input, so the same
confound may explain HO-53..55.

HO-59 compares learning against a fixed design within each family (FULL probe pool,
32 cold-start streams x 12 tasks per family, fresh drand seeds):
  BASE          pool
  ONLINE        pool + own harvest (starts empty)                  (HO-55 design)
  STATIC_SHORT  pool + every short input of the family (len 1-3)    (no learning)
  ONLINE_SHORT  pool + every short input + own harvest
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import random
import statistics as st
import sys
import time
from concurrent.futures import ProcessPoolExecutor

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.ho10_power import phase_ho55_fresh_transfer as h55  # noqa: E402
from cain.ho10_power import phase_ho57_headroom_carryover as h57  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO59_LEARNING_VS_DESIGN_2026-12-13"
STATUS = h55.STATUS
N_STREAMS, STREAM_LEN = 32, 12
FAMS = ("A", "B")
ARMS = ("BASE", "ONLINE", "STATIC_SHORT", "ONLINE_SHORT")
GATE_MIN_WRONG = 20


def stream(args):
    fam, sid, arm, order = args
    cat = h55.FAM[fam]["cat"]()
    shorts = h55.FAM[fam]["short"]() if arm in ("STATIC_SHORT", "ONLINE_SHORT") else []
    learn = arm in ("ONLINE", "ONLINE_SHORT")
    own, seen, rows = [], set(), []
    for pos, (seed, idx) in enumerate(order):
        task, true_fn, pool, truth = h55._ctx(fam, seed, idx)
        inp = list(pool) + shorts + own
        a, ok, viol, ops = h57._run(fam, h55.BUDGETS[fam], task, inp, true_fn, seed, idx, truth, arm, cat)
        rows.append({"family": fam, "stream": sid, "pos": pos, "seed": seed, "idx": idx, "arm": arm,
                     "accepted": a, "true_ok": ok, "ops": ops, "battery_size": len(inp)})
        if learn:
            for x in viol[:h55.CAP_PER_TASK]:
                t = tuple(x)
                if t not in seen and len(own) < h55.CAP_TOTAL:
                    seen.add(t)
                    own.append(list(x))
    return rows


def analyse(rows):
    tv = {(r["family"], r["stream"], r["pos"], r["arm"]): r for r in rows}
    keys = sorted({k[:3] for k in tv})
    W = lambda k, a: int(tv[k + (a,)]["accepted"] and not tv[k + (a,)]["true_ok"])
    T = lambda k, a: int(tv[k + (a,)]["true_ok"])

    def block(ks):
        def pair(a1, a2):
            b = sum(1 for k in ks if W(k, a2) and not W(k, a1))
            c = sum(1 for k in ks if W(k, a1) and not W(k, a2))
            return {"b": b, "c": c, "p_one_sided": h57.sign_test_p(b, c)}
        mo = lambda a: st.fmean(tv[k + (a,)]["ops"] for k in ks)
        return {"n_tasks": len(ks),
                "wrong": {a: sum(W(k, a) for k in ks) for a in ARMS},
                "true": {a: sum(T(k, a) for k in ks) for a in ARMS},
                "online_vs_base": pair("ONLINE", "BASE"),
                "online_vs_static": pair("ONLINE", "STATIC_SHORT"),
                "static_vs_online": pair("STATIC_SHORT", "ONLINE"),
                "onlineshort_vs_static": pair("ONLINE_SHORT", "STATIC_SHORT"),
                "ops_vs_base": {a: mo(a) / mo("BASE") for a in ARMS}}
    out = {f: block([k for k in keys if k[0] == f]) for f in FAMS}
    out["POOLED"] = block(keys)
    P = out["POOLED"]
    F = {"GATE": P["wrong"]["BASE"] >= GATE_MIN_WRONG,
         "Q0": P["online_vs_base"]["p_one_sided"] < 0.05,
         "Q1": P["online_vs_static"]["p_one_sided"] < 0.05,
         "Q2": P["onlineshort_vs_static"]["p_one_sided"] < 0.05,
         "Q3": P["static_vs_online"]["p_one_sided"] < 0.05}
    if not F["GATE"]:
        v = "HEADROOM_FAILED"
    elif F["Q1"]:
        v = "LEARNING_BEATS_DESIGN"
    elif F["Q2"]:
        v = "LEARNING_ADDS_TO_DESIGN"
    else:
        v = "DESIGN_SUFFICES"
    return out, F, v


def main():
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    bb = bytes.fromhex(beacon["randomness"])

    def draw(tag, base, n):
        s, i = [], 0
        while len(s) < n:
            v = int.from_bytes(hashlib.sha256(bb + f"|ho59|{tag}|".encode() + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + base
            if v not in s:
                s.append(v)
            i += 1
        return s
    seeds = {"A": draw("A", 64000000, 2 * N_STREAMS), "B": draw("B", 65000000, 2 * N_STREAMS)}
    orders = {f: {sid: [(seeds[f][2 * sid + j // 6], j % 6) for j in range(STREAM_LEN)]
                  for sid in range(N_STREAMS)} for f in FAMS}
    pre = {
        "schema": "cain42.rsi_ho59.learning_vs_design.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-59-LEARNING-VS-DESIGN",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does online self-repair reduce wrong accepts more than a static battery of "
                    "every short input of the family (no learning)?",
        "motivation": "HO-58: the cross-family carry-over is input length. HO-53..55's content "
                      "controls were long-input random, so their content claims may share the confound.",
        "design": {"families": {"A": "HO-22/29 generator, budget 3200", "B": "HO-47 generator, budget 51200"},
                   "streams_per_family": N_STREAMS, "stream_length": STREAM_LEN,
                   "battery": "FULL per-task probe pool", "arms": list(ARMS),
                   "short_inputs": "all inputs of length 1-3 over the family alphabet (155 each)"},
        "seeds": seeds,
        "primary_endpoint": "wrong accepts (accepted and not truly correct), pooled over both "
                            "families (768 tasks); exact one-sided sign test on discordant tasks",
        "hypotheses": {
            "GATE": f"pooled BASE wrong >= {GATE_MIN_WRONG}, else HEADROOM_FAILED",
            "Q0": "ONLINE < BASE (replication of the self-repair effect), p < 0.05",
            "Q1": "ONLINE < STATIC_SHORT, p < 0.05 (learning beats the fixed design)",
            "Q2": "ONLINE_SHORT < STATIC_SHORT, p < 0.05 (learning adds on top of the design)",
            "Q3": "STATIC_SHORT < ONLINE, p < 0.05 (reported: the design beats learning)",
        },
        "decision": "HEADROOM_FAILED if not GATE; LEARNING_BEATS_DESIGN iff Q1; else "
                    "LEARNING_ADDS_TO_DESIGN iff Q2; else DESIGN_SUFFICES.",
        "prediction": "Q0 passes. Q1 fails and Q3 likely passes: a static all-short battery "
                      "catches the wrong programs from the first task, while ONLINE must first "
                      "be wrong to learn. Q2 is uncertain; I predict it fails (verdict "
                      "DESIGN_SUFFICES), which would mean HO-53..55's self-repair is equivalent "
                      "to a known designer heuristic in these families.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho59_learning_vs_design.py",
            "cain/ho10_power/phase_ho57_headroom_carryover.py",
            "cain/ho10_power/phase_ho55_fresh_transfer.py", "cain/ho10_power/family_a.py",
            "cain/ho10_power/phase_ho47_calibration_transfer.py", "cain/meta_evo_v9/atom_dsl.py")},
    }
    pp = OUT / "RSI_HO59_PREREGISTRATION.json"
    pp.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pp)
    pre_sha = hashlib.sha256(pp.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)
    t0 = time.perf_counter()
    jobs = [(f, sid, a, orders[f][sid]) for f in FAMS for sid in range(N_STREAMS) for a in ARMS]
    with ProcessPoolExecutor(7) as ex:
        outs = list(ex.map(stream, jobs))
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for o in outs for r in o]
    stats, flags, verdict = analyse(rows)
    res = {"schema": "cain42.rsi_ho59.learning_vs_design.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "stats": stats, "flags": flags, "verdict": verdict,
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_HO59_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("\n=== RSI-HO-59 === wall", wall)
    for k, s in stats.items():
        print(k, json.dumps({x: s[x] for x in ("wrong", "true", "online_vs_base", "online_vs_static", "onlineshort_vs_static")}))
    print("flags", flags, "VERDICT", verdict)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "run":
    main()
