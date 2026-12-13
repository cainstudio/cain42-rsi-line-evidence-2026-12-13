"""RSI-HO-57 — headroom-gated cross-family carry-over of online self-repair.

HO-56 asked whether a counterexample battery harvested on family B gives the evaluator
a head start on family A. It could not answer: EMPTY made only 2 wrong accepts in the
first 48 A tasks, so the attainable effect (0.042) was below the bar (0.05).

HO-57 fixes the design, not the bar:
  * the family-A search budget is chosen on a NON-sealed pilot so that the empty-start
    arm still makes >= 8 wrong accepts in the first 48 tasks (headroom gate);
  * the primary endpoint is the WRONG-ACCEPT COUNT (accepted but not truly correct),
    the quantity carry-over can actually change, with an exact paired sign test;
  * a headroom gate is re-checked on the sealed run: if EMPTY makes < 8 wrong accepts
    in the first half, the verdict is HEADROOM_FAILED (uninformative), not negative.

Arms on family A (same tasks, order, search RNG):
  BASE        pool(task)
  EMPTY       pool(task) + A-harvest (starts empty)               (HO-55 design)
  CARRY       pool(task) + H_B + A-harvest
  CARRY_RAND  pool(task) + |H_B| random B-distribution inputs + A-harvest
"""
from __future__ import annotations

import hashlib
import json
import math
import pathlib
import random
import statistics as st
import sys
import time
from concurrent.futures import ProcessPoolExecutor

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.meta_evo_v4.blinded_evaluator_v4 import IndependentBlindedEvaluatorV4  # noqa: E402
from cain.meta_evo_v9.atom_dsl import attempt_dsl  # noqa: E402
from cain.ho10_power.phase_ho29_calibrated_loop import UnionBatteryEvaluator  # noqa: E402
from cain.ho10_power import phase_ho55_fresh_transfer as h55  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO57_HEADROOM_CARRYOVER_2026-12-13"
STATUS = h55.STATUS
N_SEEDS, N_TASKS = 16, 6
BUDGET_B = 51200
HEADROOM_MIN = 8


def _run(fam, budget, task, inputs, true_fn, seed, idx, truth, arm, cat):
    ev = UnionBatteryEvaluator(IndependentBlindedEvaluatorV4(), [(x, true_fn(x)) for x in inputs])
    res = attempt_dsl(task, budget, cat, random.Random(f"ho55|{fam}|{seed}|{idx}"),
                      evaluator=ev, blind_id=ev.blind_arm_id(f"HO57_{arm}"))
    acc = bool(res["solved"])
    ok, viol = False, []
    if acc and res["fn"] is not None:
        ok = True
        for x, y in truth:
            try:
                if res["fn"](x) != y:
                    ok = False
                    viol.append(list(x))
            except Exception:
                ok = False
                viol.append(list(x))
    return acc, ok, viol, res["total_ops"] + getattr(ev, "probe_checks", 0)


def harvest_b(order):
    cat = h55.FAM["B"]["cat"]()
    acc, seen, rows = [], set(), []
    for pos, (seed, idx) in enumerate(order):
        task, true_fn, pool, truth = h55._ctx("B", seed, idx)
        a, ok, viol, ops = _run("B", BUDGET_B, task, list(pool) + acc, true_fn, seed, idx, truth, "ONLINE", cat)
        rows.append({"family": "B", "pos": pos, "seed": seed, "idx": idx, "arm": "ONLINE",
                     "accepted": a, "true_ok": ok, "ops": ops, "battery_size": len(pool) + len(acc)})
        for x in viol[:h55.CAP_PER_TASK]:
            t = tuple(x)
            if t not in seen and len(acc) < h55.CAP_TOTAL:
                seen.add(t)
                acc.append(list(x))
    return acc, rows


def rand_b(n):
    out, j = [], 0
    while len(out) < n:
        out += h55.FAM["B"]["pool"](random.Random(f"ho57|carryrand|{j}"))[:36]
        j += 1
    return out[:n]


def arm_stream(args):
    arm, order, carried, budget = args[:4]
    pool_k = args[4] if len(args) > 4 else None
    cat = h55.FAM["A"]["cat"]()
    own, seen, rows = [], set(), []
    for pos, (seed, idx) in enumerate(order):
        task, true_fn, pool, truth = h55._ctx("A", seed, idx)
        if pool_k is not None:
            pool = pool[:pool_k]
        inp = list(pool) + ([] if arm == "BASE" else list(carried) + own)
        a, ok, viol, ops = _run("A", budget, task, inp, true_fn, seed, idx, truth, arm, cat)
        rows.append({"family": "A", "pos": pos, "seed": seed, "idx": idx, "arm": arm,
                     "accepted": a, "true_ok": ok, "ops": ops, "battery_size": len(inp)})
        if arm != "BASE":
            for x in viol[:h55.CAP_PER_TASK]:
                t = tuple(x)
                if t not in seen and len(own) < h55.CAP_TOTAL:
                    seen.add(t)
                    own.append(list(x))
    return arm, rows, len(own)


def sign_test_p(b, c):
    """Exact one-sided binomial p for b successes out of b+c discordant pairs (p0=0.5)."""
    n = b + c
    if n == 0:
        return 1.0
    return sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def pilot_pool(ks=(0, 2, 4, 8), budget=3200):
    order = [(s, k) for s in range(1, 9) for k in range(N_TASKS)]
    jobs = [(arm, order, [], budget, kk) for kk in ks for arm in ("BASE", "EMPTY")]
    with ProcessPoolExecutor(8) as ex:
        outs = list(ex.map(arm_stream, jobs))
    lines = []
    for j, (_, rows, own) in zip(jobs, outs):
        h = [r for r in rows if r["pos"] < 48]
        wrong = sum(r["accepted"] and not r["true_ok"] for r in h)
        lines.append(f"pool_k {j[4]:3d} {j[0]:5s}: true={sum(r['true_ok'] for r in h)} wrong_accepts={wrong} own={own} ops={st.fmean(r['ops'] for r in h):.0f}")
    return lines


def pilot(budgets=(3200, 12800, 51200)):
    """Non-sealed headroom pilot: seeds 1..8 x 6 tasks = 48 A tasks, EMPTY + BASE only."""
    order = [(s, k) for s in range(1, 9) for k in range(N_TASKS)]
    jobs = [(arm, order, [], bud) for bud in budgets for arm in ("BASE", "EMPTY")]
    with ProcessPoolExecutor(6) as ex:
        outs = list(ex.map(arm_stream, jobs))
    lines = []
    for (arm, order_, _, bud), (_, rows, own) in zip(jobs, outs):
        wrong = sum(r["accepted"] and not r["true_ok"] for r in rows)
        true = sum(r["true_ok"] for r in rows)
        ops = st.fmean(r["ops"] for r in rows)
        lines.append(f"budget {bud:6d} {arm:5s}: n=48 true={true} wrong_accepts={wrong} own_harvest={own} mean_ops={ops:.0f}")
    return lines


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "pilot_pool":
    for ln in pilot_pool():
        print(ln, flush=True)

if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "pilot":
    t0 = time.perf_counter()
    for ln in pilot():
        print(ln, flush=True)
    print("wall", round(time.perf_counter() - t0, 1))


# ---------------------------------------------------------------- sealed study
N_STREAMS, STREAM_LEN, BUDGET_A = 32, 12, 3200
REGIMES = {"THIN": 0, "FULL": None}          # pool_k: 0 = visible examples + harvest only
ARMS = ("BASE", "EMPTY", "CARRY", "CARRY_RAND")
GATE_MIN_WRONG = 20                          # EMPTY THIN wrong accepts (pilot: 40 / 288)


def _job(args):
    regime, sid, arm, order, carried = args
    _, rows, own = arm_stream((arm, order, carried, BUDGET_A, REGIMES[regime]))
    for r in rows:
        r.update(regime=regime, stream=sid)
    return regime, sid, arm, rows, own


def analyse(rows, h_b_size):
    tv = {(r["regime"], r["stream"], r["pos"], r["arm"]): r for r in rows if r["family"] == "A"}
    keys = sorted({k[:3] for k in tv})
    W = lambda k, a: int(tv[k + (a,)]["accepted"] and not tv[k + (a,)]["true_ok"])
    T = lambda k, a: int(tv[k + (a,)]["true_ok"])
    out = {}
    for reg in REGIMES:
        ks = [k for k in keys if k[0] == reg]
        wrong = {a: sum(W(k, a) for k in ks) for a in ARMS}
        true = {a: sum(T(k, a) for k in ks) for a in ARMS}
        def pair(a1, a2):
            b = sum(1 for k in ks if W(k, a2) and not W(k, a1))   # a1 avoids a2's wrong accept
            c = sum(1 for k in ks if W(k, a1) and not W(k, a2))
            return b, c, round(sign_test_p(b, c), 8)
        bc_e, bc_r = pair("CARRY", "EMPTY"), pair("CARRY", "CARRY_RAND")
        mo = lambda a: st.fmean(tv[k + (a,)]["ops"] for k in ks)
        out[reg] = {
            "n_tasks": len(ks), "wrong": wrong, "true": true,
            "carry_vs_empty": {"b": bc_e[0], "c": bc_e[1], "p_one_sided": bc_e[2]},
            "carry_vs_rand": {"b": bc_r[0], "c": bc_r[1], "p_one_sided": bc_r[2]},
            "rel_reduction": round(1 - wrong["CARRY"] / wrong["EMPTY"], 6) if wrong["EMPTY"] else None,
            "true_diff_per_task": round((true["CARRY"] - true["EMPTY"]) / len(ks), 6),
            "ops_ratio": round(mo("CARRY") / mo("BASE"), 4),
            "wrong_by_pos": {a: [sum(W(k, a) for k in ks if k[2] == p) for p in range(STREAM_LEN)] for a in ARMS},
        }
    th, fu = out["THIN"], out["FULL"]
    gate = th["wrong"]["EMPTY"] >= GATE_MIN_WRONG
    P1 = th["carry_vs_empty"]["p_one_sided"] < 0.05 and (th["rel_reduction"] or 0) >= 0.25
    P2 = th["carry_vs_rand"]["p_one_sided"] < 0.05
    P3 = th["true_diff_per_task"] >= -0.02
    P4 = th["ops_ratio"] <= 3.0
    G1 = fu["carry_vs_empty"]["p_one_sided"] < 0.05 and fu["wrong"]["CARRY"] < fu["wrong"]["EMPTY"]
    if not gate:
        verdict = "HEADROOM_FAILED"
    elif P1 and P3 and P4:
        verdict = "CARRYOVER_SUPPORTED"
    else:
        verdict = "CARRYOVER_NOT_SUPPORTED"
    flags = {"GATE": gate, "P1": P1, "P2": P2, "P3": P3, "P4": P4, "G1": G1}
    return out, flags, verdict, ("CONTENT_SPECIFIC" if P2 else "CONTENT_NOT_ESTABLISHED")


def main():
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    bb = bytes.fromhex(beacon["randomness"])

    def draw(tag, base, n):
        s, i = [], 0
        while len(s) < n:
            v = int.from_bytes(hashlib.sha256(bb + f"|ho57|{tag}|".encode() + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + base
            if v not in s:
                s.append(v)
            i += 1
        return s
    seeds_b = draw("B", 59000000, 16)
    seeds_a = draw("A", 60000000, 2 * N_STREAMS)
    order_b = [(s, k) for s in seeds_b for k in range(N_TASKS)]
    streams = {sid: [(seeds_a[2 * sid + j // 6], j % 6) for j in range(STREAM_LEN)] for sid in range(N_STREAMS)}
    pre = {
        "schema": "cain42.rsi_ho57.headroom_carryover.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-57-HEADROOM-CARRYOVER",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does a counterexample battery self-harvested on family B reduce the "
                    "evaluator's wrong accepts on cold-start family-A streams, beyond a "
                    "same-size random B battery?",
        "why_redesigned": "HO-56 had no headroom (EMPTY 2 wrong accepts in 48). Non-sealed pilot "
                          "(RSI_HO57_PILOT.txt): budget does not create headroom (EMPTY 2/48 at "
                          "3.2k/12.8k/51.2k); self-repair saturates within a few tasks, so many "
                          "short cold-start streams are used instead of one long stream. Thin "
                          "battery 24x12 tasks: BASE 67, EMPTY 40 wrong accepts; full pool: 25 / 22.",
        "design": {"B_harvest": "96 fresh B tasks, full pool, budget 51200, ONLINE (HO-55)",
                   "A_streams": N_STREAMS, "stream_length": STREAM_LEN, "budget_A": BUDGET_A,
                   "regimes": {"THIN": "pool_k=0: visible examples + carried + own harvest",
                               "FULL": "full per-task probe pool"},
                   "arms": {"BASE": "pool", "EMPTY": "pool + own A-harvest (fresh per stream)",
                            "CARRY": "pool + H_B + own A-harvest",
                            "CARRY_RAND": "pool + |H_B| random B-pool inputs + own A-harvest"}},
        "seeds": {"B": seeds_b, "A": seeds_a},
        "primary_endpoint": "wrong-accept count (accepted and not truly correct) over all "
                            "N_STREAMS*STREAM_LEN THIN-regime tasks",
        "hypotheses": {
            "GATE": f"THIN EMPTY wrong accepts >= {GATE_MIN_WRONG}; else verdict HEADROOM_FAILED",
            "P1": "THIN: exact one-sided sign test on tasks discordant in wrong-accept between "
                  "CARRY and EMPTY, p < 0.05, AND relative reduction 1-W_CARRY/W_EMPTY >= 0.25",
            "P2": "THIN: same sign test CARRY vs CARRY_RAND, p < 0.05 (content, not volume)",
            "P3": "THIN: (true_CARRY - true_EMPTY)/n >= -0.02 (reduction not bought by refusing)",
            "P4": "THIN: mean ops(CARRY) <= 3.0 * mean ops(BASE)",
            "G1": "FULL (secondary, reported only): sign test CARRY vs EMPTY p < 0.05",
        },
        "decision": "HEADROOM_FAILED if not GATE; CARRYOVER_SUPPORTED iff P1,P3,P4; else "
                    "CARRYOVER_NOT_SUPPORTED. Attribution CONTENT_SPECIFIC iff P2.",
        "prediction": "P1 likely passes in THIN (any extra inputs help a thin battery). P2 is the "
                      "real question; I predict P2 FAILS: a same-size random B battery catches "
                      "about as many A wrong programs as the harvested one, i.e. carry-over is "
                      "volume, not learned content. G1 likely fails (little FULL headroom).",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho57_headroom_carryover.py",
            "cain/ho10_power/phase_ho55_fresh_transfer.py", "cain/ho10_power/family_a.py",
            "cain/ho10_power/phase_ho47_calibration_transfer.py", "cain/meta_evo_v9/atom_dsl.py")},
    }
    pp = OUT / "RSI_HO57_PREREGISTRATION.json"
    pp.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pp)
    pre_sha = hashlib.sha256(pp.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    h_b, b_rows = harvest_b(order_b)
    rnd = rand_b(len(h_b))
    print("H_B size", len(h_b), flush=True)
    carried = {"BASE": [], "EMPTY": [], "CARRY": h_b, "CARRY_RAND": rnd}
    jobs = [(reg, sid, a, streams[sid], carried[a]) for reg in REGIMES for sid in range(N_STREAMS) for a in ARMS]
    with ProcessPoolExecutor(7) as ex:
        outs = list(ex.map(_job, jobs))
    wall = round(time.perf_counter() - t0, 2)
    rows = list(b_rows)
    own = {}
    for reg, sid, a, r, n in outs:
        rows += r
        own.setdefault(reg, {}).setdefault(a, 0)
        own[reg][a] += n
    stats, flags, verdict, attribution = analyse(rows, len(h_b))
    res = {"schema": "cain42.rsi_ho57.headroom_carryover.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "H_B_size": len(h_b), "own_harvest_total": own, "stats": stats,
           "flags": flags, "verdict": verdict, "attribution": attribution,
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_HO57_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("\n=== RSI-HO-57 === wall", wall, "H_B", len(h_b))
    for reg, s in stats.items():
        print(reg, json.dumps({k: v for k, v in s.items() if k != "wrong_by_pos"}))
    print("flags", flags, "VERDICT", verdict, "|", attribution)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "run":
    main()
