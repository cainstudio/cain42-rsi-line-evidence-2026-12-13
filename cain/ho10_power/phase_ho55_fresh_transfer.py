"""RSI-HO-55 — fresh-task, cross-family transfer of online self-repair.

HO-53/54 established the online self-repair effect on ONE fixed set of 96 family-B
tasks (robust to order, content-specific). HO-55 removes the dependence on that
task set:

  * family B with 96 NEW tasks from fresh beacon seeds;
  * family A (HO-22/29 generator: depth 4 over all ops and reducers, budget 3200)
    with 96 new tasks. A new family C was piloted in two vocabularies and had no
    accepted-but-wrong programs (nothing to repair), so A replaced it before freezing.

Arms per task (stream order = beacon seed order, fixed and preregistered):
  BASE    pool(task)
  ONLINE  pool(task) + accumulated counterexamples (starts EMPTY)
  RANDACC pool(task) + volume-matched random probe inputs (HO-54 control)

Preregistered
-------------
  R1 FRESH-B : second-half mean(ONLINE-BASE) >= 0.05, task-bootstrap CI excl. 0 (family B)
  R2 CROSS-A : same on family A
  R3 CONTENT : second-half mean(ONLINE-RANDACC) pooled over both families,
               task-bootstrap CI excl. 0
  R4 COST    : mean ops(ONLINE) <= 3.0 * mean ops(BASE) in each family

  TRANSFER_SUPPORTED iff R1 and R2 and R4; FRESH_ONLY iff R1 and R4 but not R2;
  otherwise NOT_SUPPORTED. R3 decides CONTENT_SPECIFIC vs VOLUME_NOT_EXCLUDED.

Assumption (unchanged): delayed ground-truth feedback is available.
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
from cain.meta_evo_v4.blinded_evaluator_v4 import IndependentBlindedEvaluatorV4  # noqa: E402
from cain.meta_evo_v9.atom_dsl import attempt_dsl  # noqa: E402
from cain.ho10_power.phase_ho29_calibrated_loop import UnionBatteryEvaluator  # noqa: E402
from cain.ho10_power import phase_ho47_calibration_transfer as fb  # noqa: E402
from cain.ho10_power import family_a as fa  # noqa: E402

OUT = REPO / "CAIN42_RSI_HO55_FRESH_TRANSFER_2026-12-13"
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
N_SEEDS, N_TASKS, BUDGET = 16, 6, 51200
CAP_PER_TASK, CAP_TOTAL = 40, 800

BUDGETS = {"B": 51200, "A": 3200}

FAM = {
    "B": dict(cat=fb._catalog_b, build=fb._build_task, pool=fb._probe_pool,
              ground=fb._ground, fresh=fb._fresh, short=fb._short_inputs, tag="ho55B"),
    "A": dict(cat=fa.catalog_a, build=fa.build_task_a, pool=fa.probe_pool_a,
              ground=fa.ground_a, fresh=fa.fresh_a, short=fa.short_inputs_a, tag="ho55A"),
}


def _ctx(fam, seed, idx):
    F = FAM[fam]
    task, true_fn = F["build"](seed + 1000 * idx)
    pool = F["pool"](random.Random(f"{F['tag']}|p|{seed}|{idx}"))
    ground = [x for x, _ in F["ground"](random.Random(f"{F['tag']}|g|{seed}|{idx}"), true_fn)]
    fresh = F["fresh"](random.Random(f"{F['tag']}|f|{seed}|{idx}"))
    seen, ti = set(), []
    for x in list(pool) + F["short"]() + ground + fresh:
        t = tuple(x)
        if t not in seen:
            seen.add(t)
            ti.append(list(x))
    return task, true_fn, pool, [(x, true_fn(x)) for x in ti]


def _run(fam, task, inputs, true_fn, seed, idx, truth, arm, cat):
    ev = UnionBatteryEvaluator(IndependentBlindedEvaluatorV4(), [(x, true_fn(x)) for x in inputs])
    res = attempt_dsl(task, BUDGETS[fam], cat, random.Random(f"ho55|{fam}|{seed}|{idx}"),
                      evaluator=ev, blind_id=ev.blind_arm_id(f"HO55_{arm}"))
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


def _rand_inputs(fam, pos, n):
    out, j = [], 0
    while len(out) < n:
        out += FAM[fam]["pool"](random.Random(f"ho55|rand|{fam}|{pos}|{j}"))[:36]
        j += 1
    return out[:n]


def _stream(args):
    fam, order = args
    cat = FAM[fam]["cat"]()
    on_acc, on_seen, rd_acc, rows = [], set(), [], []
    for pos, (seed, idx) in enumerate(order):
        task, true_fn, pool, truth = _ctx(fam, seed, idx)
        arms = {"BASE": list(pool), "ONLINE": list(pool) + on_acc, "RANDACC": list(pool) + rd_acc}
        viol_on = []
        for arm, inp in arms.items():
            a, ok, viol, ops = _run(fam, task, inp, true_fn, seed, idx, truth, arm, cat)
            rows.append({"family": fam, "pos": pos, "seed": seed, "idx": idx, "arm": arm,
                         "accepted": a, "true_ok": ok, "ops": ops, "battery_size": len(inp)})
            if arm == "ONLINE":
                viol_on = viol
        added = 0
        for x in viol_on[:CAP_PER_TASK]:
            t = tuple(x)
            if t not in on_seen and len(on_acc) < CAP_TOTAL:
                on_seen.add(t)
                on_acc.append(list(x))
                added += 1
        if added:
            rd_acc += _rand_inputs(fam, pos, added)
    return fam, rows, len(on_acc)


def _pilot_job(args):
    fam, seed, idx = args
    cat = FAM[fam]["cat"]()
    task, true_fn, pool, truth = _ctx(fam, seed, idx)
    a, ok, _, ops = _run(fam, task, list(pool), true_fn, seed, idx, truth, "BASE", cat)
    return fam, a, ok


def pilot():
    """Headroom pilot on NON-sealed seeds (1..12); BASE only; writes nothing sealed."""
    jobs = [(f, s, i) for f in ("B", "A") for s in range(1, 13) for i in range(2)]
    with ProcessPoolExecutor(4) as ex:
        out = list(ex.map(_pilot_job, jobs))
    for f in ("B", "A"):
        sub = [(a, ok) for g, a, ok in out if g == f]
        acc = sum(a for a, _ in sub)
        fa = sum(a and not ok for a, ok in sub)
        print(f"pilot {f}: n={len(sub)} accepted={acc} true={sum(ok for _, ok in sub)} "
              f"accepted_but_wrong={fa}")


def _boot(vals, seed, n=4000):
    rng = random.Random(seed)
    bs = sorted(st.fmean(rng.choice(vals) for _ in range(len(vals))) for _ in range(n))
    return [round(bs[int(0.025 * n)], 6), round(bs[int(0.975 * n) - 1], 6)]


def main():
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    b = bytes.fromhex(beacon["randomness"])
    seeds = {}
    for fam, base in (("B", 55000000), ("A", 56000000)):
        s, i = [], 0
        while len(s) < N_SEEDS:
            v = int.from_bytes(hashlib.sha256(b + f"|ho55|{fam}|".encode() + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + base
            if v not in s:
                s.append(v)
            i += 1
        seeds[fam] = s
    orders = {f: [(s, k) for s in seeds[f] for k in range(N_TASKS)] for f in seeds}

    pre = {
        "schema": "cain42.rsi_ho55.fresh_transfer.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-55-FRESH-TRANSFER",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does online self-repair (HO-53/54) hold on fresh family-B tasks and on "
                    "a different family (A)?",
        "families": {"B": "depth 5, ops diff/cummax/reverse/rle/prefix_sum, 6 reducers",
                     "A": "HO-22/29 generator: depth 4 over ALL base ops and ALL reducers, "
                          "short train inputs, budget 3200 (the regime of HO-29's documented gap)"},
        "seeds": seeds, "stream_length_per_family": 96, "budgets": BUDGETS,
        "arms": {"BASE": "pool(task)",
                 "ONLINE": "pool(task) + accumulated counterexamples (starts EMPTY)",
                 "RANDACC": "pool(task) + volume-matched random probe inputs"},
        "hypotheses": {
            "R1": "family B fresh tasks: second-half mean(ONLINE-BASE) >= 0.05, task-bootstrap CI excl 0",
            "R2": "family A: second-half mean(ONLINE-BASE) >= 0.05, task-bootstrap CI excl 0",
            "R3": "pooled second-half mean(ONLINE-RANDACC) task-bootstrap CI excl 0",
            "R4": "mean ops(ONLINE) <= 3.0 * mean ops(BASE) in each family",
        },
        "decision": "TRANSFER_SUPPORTED iff R1,R2,R4; FRESH_ONLY iff R1,R4 not R2; else "
                    "NOT_SUPPORTED. R3 -> CONTENT_SPECIFIC else VOLUME_NOT_EXCLUDED.",
        "pilot_disclosure": "BASE-only headroom pilots on non-sealed seeds 1..12 (24 tasks). A new "
                            "family C was tried in two vocabularies and had 0/24 accepted-but-wrong "
                            "programs both times (nothing to repair), so it was abandoned and the "
                            "pre-existing family A was used instead (3/24 accepted-but-wrong). See "
                            "RSI_HO55_PILOT.txt. Hypotheses and thresholds were not changed.",
        "prediction": "R1 passes (family B mechanism robust in HO-54). R2 is genuinely "
                      "uncertain: family A's pilot false-accept rate was 3/24 and its solve "
                      "rate is low at budget 3200, so the harvest may be small and the "
                      "second-half gain below 0.05.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho55_fresh_transfer.py", "cain/ho10_power/family_a.py",
            "cain/ho10_power/phase_ho47_calibration_transfer.py",
            "cain/ho10_power/phase_ho29_calibrated_loop.py", "cain/meta_evo_v9/atom_dsl.py")},
    }
    pre_p = OUT / "RSI_HO55_PREREGISTRATION.json"
    pre_p.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pre_p)
    pre_sha = hashlib.sha256(pre_p.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    with ProcessPoolExecutor(2) as ex:
        outs = list(ex.map(_stream, list(orders.items())))
    wall = round(time.perf_counter() - t0, 2)

    rows, per, accsz = [], {}, {}
    pooled_d4 = []
    for fam, frows, n_acc in sorted(outs):
        rows += frows
        accsz[fam] = n_acc
        tv = {(r["pos"], r["arm"]): r for r in frows}
        sec = range(48, 96)
        d1 = [float(tv[(p, "ONLINE")]["true_ok"]) - float(tv[(p, "BASE")]["true_ok"]) for p in sec]
        d4 = [float(tv[(p, "ONLINE")]["true_ok"]) - float(tv[(p, "RANDACC")]["true_ok"]) for p in sec]
        pooled_d4 += d4
        mo = lambda arm: st.fmean([tv[(p, arm)]["ops"] for p in range(96)])
        tr = lambda arm, rg: round(st.fmean([float(tv[(p, arm)]["true_ok"]) for p in rg]), 6)
        per[fam] = {"P1": round(st.fmean(d1), 6), "P1_ci": _boot(d1, 20261550 + ord(fam)),
                    "ON_minus_RAND_2nd": round(st.fmean(d4), 6),
                    "ops_ratio": round(mo("ONLINE") / mo("BASE"), 4),
                    "true": {a: {"all": tr(a, range(96)), "first": tr(a, range(48)),
                                 "second": tr(a, sec)} for a in ("BASE", "ONLINE", "RANDACC")},
                    "accumulated": n_acc}
    r3_ci = _boot(pooled_d4, 20261553)
    R1 = per["B"]["P1"] >= 0.05 and per["B"]["P1_ci"][0] > 0
    R2 = per["A"]["P1"] >= 0.05 and per["A"]["P1_ci"][0] > 0
    R3 = r3_ci[0] > 0
    R4 = all(per[f]["ops_ratio"] <= 3.0 for f in per)
    verdict = ("TRANSFER_SUPPORTED" if (R1 and R2 and R4) else
               "FRESH_ONLY" if (R1 and R4) else "NOT_SUPPORTED")
    attribution = "CONTENT_SPECIFIC" if R3 else "VOLUME_NOT_EXCLUDED"
    res = {"schema": "cain42.rsi_ho55.fresh_transfer.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "seeds": seeds, "per_family": per,
           "R3_pooled_mean": round(st.fmean(pooled_d4), 6), "R3_ci": r3_ci,
           "flags": {"R1": R1, "R2": R2, "R3": R3, "R4": R4},
           "verdict": verdict, "attribution": attribution,
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_HO55_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("\n=== RSI-HO-55 === wall", wall)
    for f, x in per.items():
        print(f"  {f}: P1 {x['P1']:+.3f} CI {x['P1_ci']}  ON-RAND {x['ON_minus_RAND_2nd']:+.3f}"
              f"  ops {x['ops_ratio']:.3f}  acc {x['accumulated']}  true {x['true']}")
    print(f"  R3 pooled {st.fmean(pooled_d4):+.4f} CI {r3_ci}")
    print("  flags", res["flags"], "VERDICT", verdict, "|", attribution)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--pilot":
        pilot()
    else:
        main()
