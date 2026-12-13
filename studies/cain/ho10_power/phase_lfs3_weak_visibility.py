"""RSI-LFS-3 — can selection ever beat coverage? A regime built to favour selection.

WHY
---
LFS-2 left only 2.6 % of family-B tasks on which a short battery is blind, so no
selector could show an advantage there. HO-59/HO-51 say the passive harvest
rediscovers short inputs. The untested question is whether a *favourable* regime
exists at all: one in which the visible long checks are weak (so wrong programs
survive), the base battery is empty (so coverage is the only filter), and the
scoring is protected.

LFS-3 builds that regime deliberately:
  * visible checks are truncated to ONE train input + ONE test input (adv removed);
  * BASE battery is empty (cold evaluator);
  * scoring is on the same protected set P as LFS-2 (disjoint from every battery);
  * STATIC_SHORT gets all 155 length-1-3 inputs; ONLINE gets ONLY its own
    harvested counterexamples (no pool, no short hand-out); RAND_LONG gets the
    same number of random long inputs.

If selection has value anywhere in these families, it must show here: STATIC_SHORT
is fixed, ONLINE is unconstrained, and the error population is much larger.

Hypotheses (pre-registered)
  GATE  BASE P_wrong >= 40 over 192 tasks, else HEADROOM_FAILED
  H1    STATIC_SHORT vs BASE: p<0.05 and reduction >=25% (coverage still works)
  H2    ONLINE vs STATIC_SHORT: p<0.05 and reduction >=25% (selection adds value)
  H3    ONLINE vs RAND_LONG: p<0.05 (content, not volume)
  H4    mean ops(ONLINE) <= 3.0 * mean ops(BASE)

Decision: HEADROOM_FAILED if not GATE; SELECTION_ADDS_VALUE iff H2 and H3;
COVERAGE_SUFFICES even with weak visibility iff H1 and not H2; else MIXED.
Prediction: GATE H1 pass, H2 H3 fail -> COVERAGE_SUFFICES. The pilot (16 tasks,
non-sealed seeds 1..4 x 4) gave BASE 6, STATIC_SHORT 1, ONLINE 3, RAND_LONG 5.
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

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.ho10_power import phase_ho55_fresh_transfer as h55  # noqa: E402
from cain.ho10_power import phase_lfs2_protected_selfrepair as lfs2  # noqa: E402
from cain.ho10_power.phase_ho47_calibration_transfer import POOL_B  # noqa: E402

OUT = REPO / "CAIN42_RSI_LFS3_WEAK_VISIBILITY_2026-12-13"
STATUS = h55.STATUS
BUDGET, N_TASKS = 51200, 192
CAP_PER_TASK, CAP_TOTAL = 40, 800
GATE_MIN = 40
ARMS = ("BASE", "STATIC_SHORT", "ONLINE", "RAND_LONG")


def weaken(task):
    t = dict(task)
    t["train"] = task["train"][:1]
    t["adv"] = []
    t["test"] = task["test"][:1]
    return t


def protected(seed, idx, true_fn, pool, truth, task):
    """LFS-2 P, additionally excluding the two visible checks."""
    seen = {tuple(x) for x in pool} | {tuple(x) for x, _ in truth}
    for k in ("train", "adv", "test"):
        for item in task.get(k, []):
            seen.add(tuple(item[0]))
    rng = random.Random(f"lfs3|P|{seed}|{idx}")
    out, band = [], 0
    while band < 40:
        x = [rng.choice(POOL_B) for _ in range(rng.randint(4, 9))]
        if tuple(x) not in seen:
            seen.add(tuple(x)); out.append(x); band += 1
    long_band = 0
    while long_band < 20:
        x = [rng.choice(POOL_B) for _ in range(rng.randint(10, 90))]
        if tuple(x) not in seen:
            seen.add(tuple(x)); out.append(x); long_band += 1
    return [(x, true_fn(x)) for x in out]


def stream(order):
    cat = h55.FAM["B"]["cat"]()
    short = [list(x) for x in h55.FAM["B"]["short"]()]
    on, on_seen, rd, rows = [], set(), [], []
    for pos, (seed, idx) in enumerate(order):
        task0, fn, pool, truth = h55._ctx("B", seed, idx)
        task = weaken(task0)
        P = protected(seed, idx, fn, pool, truth, task)
        bat = {"BASE": [], "STATIC_SHORT": short, "ONLINE": list(on), "RAND_LONG": list(rd)}
        viol = []
        for arm in ARMS:
            res, ev = lfs2.run_arm(pool, bat[arm], task, fn, seed, idx, cat, arm)
            acc = bool(res["solved"])
            pw = bool(acc and res["fn"] is not None and lfs2.fails(res["fn"], P))
            tw = bool(acc and res["fn"] is not None and lfs2.fails(res["fn"], truth))
            rows.append({"pos": pos, "seed": seed, "idx": idx, "arm": arm,
                         "accepted": acc, "P_wrong": pw, "T_wrong": tw,
                         "P_true": bool(acc and not pw), "T_true": bool(acc and not tw),
                         "ops": res["total_ops"] + getattr(ev, "probe_checks", 0),
                         "battery_size": len(bat[arm]), "P_size": len(P)})
            if arm == "ONLINE" and acc and res["fn"] is not None:
                viol = lfs2.fails(res["fn"], truth)
        added = 0
        for x in viol[:CAP_PER_TASK]:
            t = tuple(x)
            if t not in on_seen and len(on) < CAP_TOTAL:
                on_seen.add(t); on.append(list(x)); added += 1
        if added:
            rd += h55._rand_inputs("B", pos, added)
    return rows, len(on)


def sign_p(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def analyse(rows):
    tv = {(r["pos"], r["arm"]): r for r in rows}
    ks = sorted({r["pos"] for r in rows})
    def pair(a1, a2, col):
        b = sum(1 for k in ks if tv[(k, a2)][col] and not tv[(k, a1)][col])
        c = sum(1 for k in ks if tv[(k, a1)][col] and not tv[(k, a2)][col])
        return {"b": b, "c": c, "p_one_sided": sign_p(b, c)}
    wrong = {a: sum(tv[(k, a)]["P_wrong"] for k in ks) for a in ARMS}
    twrong = {a: sum(tv[(k, a)]["T_wrong"] for k in ks) for a in ARMS}
    true = {a: sum(tv[(k, a)]["P_true"] for k in ks) / len(ks) for a in ARMS}
    ops = {a: st.fmean(tv[(k, a)]["ops"] for k in ks) for a in ARMS}
    rel = lambda a1, a2: 1 - wrong[a1] / wrong[a2] if wrong[a2] else 0.0
    out = {"n_tasks": len(ks), "P_wrong": wrong, "T_wrong": twrong, "P_true": true,
           "STATIC_vs_BASE": pair("STATIC_SHORT", "BASE", "P_wrong"),
           "ONLINE_vs_STATIC": pair("ONLINE", "STATIC_SHORT", "P_wrong"),
           "ONLINE_vs_RAND": pair("ONLINE", "RAND_LONG", "P_wrong"),
           "ONLINE_vs_BASE": pair("ONLINE", "BASE", "P_wrong"),
           "rel_STATIC_vs_BASE": rel("STATIC_SHORT", "BASE"),
           "rel_ONLINE_vs_STATIC": rel("ONLINE", "STATIC_SHORT"),
           "ops_ratio": ops["ONLINE"] / ops["BASE"], "ops": ops,
           "battery_sizes": {a: [tv[(k, a)]["battery_size"] for k in ks][-1] for a in ARMS}}
    F = {"GATE": wrong["BASE"] >= GATE_MIN,
         "H1": out["STATIC_vs_BASE"]["p_one_sided"] < 0.05 and out["rel_STATIC_vs_BASE"] >= 0.25,
         "H2": out["ONLINE_vs_STATIC"]["p_one_sided"] < 0.05 and out["rel_ONLINE_vs_STATIC"] >= 0.25,
         "H3": out["ONLINE_vs_RAND"]["p_one_sided"] < 0.05,
         "H4": out["ops_ratio"] <= 3.0}
    if not F["GATE"]:
        v = "HEADROOM_FAILED"
    elif F["H2"] and F["H3"]:
        v = "SELECTION_ADDS_VALUE"
    elif F["H1"]:
        v = "COVERAGE_SUFFICES_WEAK_VISIBILITY"
    else:
        v = "MIXED"
    return out, F, v


def main():
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    bb = bytes.fromhex(beacon["randomness"])
    seeds, i = [], 0
    while len(seeds) < 32:
        v = int.from_bytes(hashlib.sha256(bb + b"|lfs3|B|" + i.to_bytes(4, "big")).digest()[:4],
                           "big") % 90000 + 65000000
        if v not in seeds:
            seeds.append(v)
        i += 1
    order = [(s, k) for s in seeds for k in range(6)][:N_TASKS]
    pre = {
        "schema": "cain42.rsi_lfs3.weak_visibility.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-LFS-3-WEAK-VISIBILITY",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "In a regime built to favour selection (weak visible checks, empty base "
                    "battery, protected scoring), does online harvesting beat a static short "
                    "battery?",
        "design": {"family": "B (HO-53 generator, depth 5)", "budget": BUDGET,
                   "n_tasks": N_TASKS, "visible_checks": "train[:1] + test[:1], adv removed",
                   "arms": {"BASE": "empty battery",
                            "STATIC_SHORT": "all 155 length-1-3 family-B inputs",
                            "ONLINE": "own harvested counterexamples only (starts empty)",
                            "RAND_LONG": "volume-matched random long probe inputs"},
                   "protected_P": "40 inputs len 4-9 + 20 long, disjoint from pool, truth and "
                                  "the two visible checks",
                   "cap_per_task": CAP_PER_TASK, "cap_total": CAP_TOTAL},
        "seeds": seeds,
        "endpoints": {"primary": "P_wrong (accepted and fails a P input)",
                      "secondary": "T_wrong"},
        "hypotheses": {
            "GATE": f"BASE P_wrong >= {GATE_MIN}",
            "H1": "STATIC_SHORT vs BASE p<0.05 and reduction >=25%",
            "H2": "ONLINE vs STATIC_SHORT p<0.05 and reduction >=25%",
            "H3": "ONLINE vs RAND_LONG p<0.05",
            "H4": "mean ops(ONLINE) <= 3.0 * mean ops(BASE)"},
        "decision": "HEADROOM_FAILED if not GATE; SELECTION_ADDS_VALUE iff H2 and H3; "
                    "COVERAGE_SUFFICES_WEAK_VISIBILITY iff H1 and not H2; else MIXED.",
        "prediction": "GATE and H1 pass; H2 and H3 fail. A static short battery should still "
                      "dominate: the harvest's own output is 85% short (HO-51) but smaller "
                      "than the 155-input static battery.",
        "pilot_disclosure": "NON-SEALED seeds 1..4 x 4 tasks (16), same design: BASE 6, "
                            "STATIC_SHORT 1, ONLINE 3, RAND_LONG 5 P_wrong.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_lfs3_weak_visibility.py",
            "cain/ho10_power/phase_lfs2_protected_selfrepair.py",
            "cain/ho10_power/phase_ho55_fresh_transfer.py",
            "cain/ho10_power/phase_ho47_calibration_transfer.py",
            "cain/ho10_power/phase_ho29_calibrated_loop.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pp = OUT / "RSI_LFS3_PREREGISTRATION.json"
    pp.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pp)
    pre_sha = hashlib.sha256(pp.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    rows, harvested = stream(order)
    wall = round(time.perf_counter() - t0, 2)
    stats, flags, verdict = analyse(rows)
    res = {"schema": "cain42.rsi_lfs3.weak_visibility.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "harvested": harvested, "stats": stats, "flags": flags, "verdict": verdict,
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_LFS3_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("\n=== RSI-LFS-3 === wall", wall, "harvested", harvested)
    print(json.dumps(stats, indent=1))
    print("flags", flags, "VERDICT", verdict)


if __name__ == "__main__":
    main()
