"""RSI-SEQ-3 — does the replay endpoint equal a real search? (validity audit of SEQ-2)

WHY
---
SEQ-2's primary endpoint is `wrong_accept_replay`: the first version-space fit not rejected
by the battery, scored on truth. That is a *simulation* of the search, not a search. If it
diverges from `attempt_dsl`, SEQ-2's 68-vs-92 result is an artefact of the replay model.

This study re-runs the same five arms on FRESH family-C tasks and computes BOTH:
  REPLAY  first fit (in the budget-limited enumeration) not rejected by the battery
  SEARCH  the program `attempt_dsl` actually accepts, with the same catalog, the same
          shuffled atom/reducer order (seed `ho62b|order|<key>`), the same 3,200-op
          budget, train=checks[:4], test=checks[4:], and the same labelled battery via
          UnionBatteryEvaluator.
It compares the accepted program identity and the wrong-accept status per task and arm.

HYPOTHESES (preregistered)
  V1  exact accepted-program agreement (including both None) on >= 95% of task-arm pairs
  V2  wrong-accept status agreement on >= 95% of task-arm pairs
  V3  under the REAL search, wrong(SEQ16) < wrong(MID)   (SEQ-2's ordering survives)
  V4  under the REAL search, wrong(SEQ16) < wrong(DSB)
  V5  reported only: real search ops per task (honest compute), no gate

Decision: REPLAY_VALIDATED iff V1 and V2; REPLAY_INVALID otherwise. V3/V4 decide whether
SEQ-2's capability ordering survives real execution. If REPLAY_INVALID, SEQ-2 must be
withdrawn as an artefact of its endpoint.

Arms: SHORT, MID, RAND, DSB, SEQ16 (the SEQ-2 contrast set). 96 fresh tasks, |N| >= 8.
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
from concurrent.futures import ProcessPoolExecutor

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))
mp.set_start_method("fork", force=True)

from cain.meta_evo_v3.phase4_rsi_so2 import get_drand_beacon, tsr_stamp  # noqa: E402
from cain.meta_evo_v4.blinded_evaluator_v4 import IndependentBlindedEvaluatorV4  # noqa: E402
from cain.meta_evo_v9.atom_dsl import attempt_dsl  # noqa: E402
from cain.ho10_power.phase_ho29_calibrated_loop import UnionBatteryEvaluator  # noqa: E402
from cain.ho10_power import phase_ho62_nearmiss_battery as h  # noqa: E402
from cain.ho10_power import phase_seq2_family_c as s2  # noqa: E402

OUT = REPO / "CAIN42_RSI_SEQ3_REPLAY_VALIDATION_2026-12-13"
STATUS = h.STATUS
N_TASKS = 96
K = h.K
ARMS = ("SHORT", "MID", "RAND", "DSB", "SEQ16")


def batteries(key):
    rng, f, chk, T, U, near, fits, cops = s2.build_task(key)
    scored, rops = h.rank_universe(fits, U, f, key)
    dsb = [u for _c, _r, u in scored[:K]]
    seq16, s16ops, v16, st16 = s2.seq_battery(fits, U, f, K, key)
    rngs = random.Random(f"seq2|s|{key}")
    bats = {
        "SHORT": rngs.sample([u for u in U if u[0] == "short"], K),
        "MID": rng.sample([u for u in U if u[0] == "mid"], K),
        "RAND": rng.sample(U, K),
        "DSB": dsb,
        "SEQ16": seq16,
    }
    sel = {a: (cops + rops + K if a == "DSB" else cops + s16ops + K if a == "SEQ16" else K)
           for a in ARMS}
    return f, chk, T, U, near, fits, bats, sel


def replay_pid(fits, bat, f):
    for pid in fits:
        if not h.rejects(pid, bat, f):
            return pid
    return None


def run_task(args):
    task_id, key = args
    cat = h.fc.catalog_c()
    f, chk, T, U, near, fits, bats, sel = batteries(key)
    rows = []
    for arm in ARMS:
        bat = bats[arm]
        pid = replay_pid(fits, bat, f)
        r_wrong = int(pid is not None and h.wrong_on_T(pid, T, f))
        bank = {"short": h.SHORT_BANK, "mid": h.MID_BANK, "long": h.LONG_BANK}
        pairs = [(bank[s][i], h._PROGS[f][s][i]) for s, i in bat]
        full = {"task_id": f"seq3:{key}", "domain": "family_c", "tier": 6, "out_type": "int",
                "train": [(h.LONG_BANK[i], h._PROGS[f]["long"][i]) for i in chk[:4]],
                "adv": [],
                "test": [(h.LONG_BANK[i], h._PROGS[f]["long"][i]) for i in chk[4:]],
                "hidden_eval": []}
        ev = UnionBatteryEvaluator(IndependentBlindedEvaluatorV4(), pairs)
        res = attempt_dsl(full, h.BUDGET, cat, random.Random(f"ho62b|order|{key}"),
                          evaluator=ev, blind_id=ev.blind_arm_id(f"SEQ3_{arm}"))
        accepted = bool(res["solved"])
        if accepted and res["program_name"]:
            rn, an = res["program_name"].split("(", 1)
            an = an[:-1]
            s_pid = h._KEYS.get((an, rn))
        else:
            s_pid = None
        s_wrong = int(s_pid is not None and h.wrong_on_T(s_pid, T, f))
        rows.append({"task_id": task_id, "arm": arm, "f": f,
                     "replay_pid": pid, "search_pid": s_pid,
                     "replay_wrong": r_wrong, "search_wrong": s_wrong,
                     "accepted": accepted,
                     "agree_pid": int(pid == s_pid),
                     "agree_wrong": int(r_wrong == s_wrong),
                     "battery_size": len(bat), "search_ops": res["total_ops"] + getattr(ev, "probe_checks", 0),
                     "select_ops": sel[arm], "near_n": len(near), "n_fits": len(fits)})
    return rows


def sign_p(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def analyse(rows):
    tv = {(r["task_id"], r["arm"]): r for r in rows}
    ks = sorted({r["task_id"] for r in rows})
    wrong_r = {a: sum(tv[(k, a)]["replay_wrong"] for k in ks) for a in ARMS}
    wrong_s = {a: sum(tv[(k, a)]["search_wrong"] for k in ks) for a in ARMS}
    agree_pid = st.fmean(r["agree_pid"] for r in rows)
    agree_wrong = st.fmean(r["agree_wrong"] for r in rows)

    def pair(a1, a2):
        b = sum(1 for k in ks if tv[(k, a2)]["search_wrong"] and not tv[(k, a1)]["search_wrong"])
        c = sum(1 for k in ks if tv[(k, a1)]["search_wrong"] and not tv[(k, a2)]["search_wrong"])
        return {"b": b, "c": c, "p_one_sided": sign_p(b, c)}
    out = {"n_tasks": len(ks), "wrong_replay": wrong_r, "wrong_search": wrong_s,
           "agree_pid": round(agree_pid, 6), "agree_wrong": round(agree_wrong, 6),
           "V3": pair("SEQ16", "MID"), "V4": pair("SEQ16", "DSB"),
           "search_ops_mean": round(st.fmean(r["search_ops"] for r in rows), 1)}
    F = {"V1": agree_pid >= 0.95, "V2": agree_wrong >= 0.95,
         "V3": wrong_s["SEQ16"] < wrong_s["MID"], "V4": wrong_s["SEQ16"] < wrong_s["DSB"]}
    v = "REPLAY_VALIDATED" if F["V1"] and F["V2"] else "REPLAY_INVALID"
    return out, F, v


def main():
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    bb = bytes.fromhex(beacon["randomness"])
    t0 = time.perf_counter()
    h._PROGS, h._KEYS, h._ATOMS, h._BY_SFP = h.precompute()
    pre_s = round(time.perf_counter() - t0, 1)
    seed_base = int.from_bytes(hashlib.sha256(bb + b"|seq3|base|").digest()[:4], "big") % 90000 + 72000000
    tasks, scanned = h.make_tasks(seed_base, N_TASKS)
    cat = h.fc.catalog_c()
    print("precompute", len(h._PROGS), f"{pre_s}s", "tasks", len(tasks), "scanned", scanned, flush=True)

    pre = {
        "schema": "cain42.rsi_seq3.replay_validation.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-SEQ-3-REPLAY-VALIDATION",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does SEQ-2's replay endpoint (first fit not rejected) agree with the "
                    "program a real attempt_dsl search accepts on the same task and battery?",
        "construction": {"family": "C (HO-62 table)", "n_tasks": len(tasks),
                         "seed_base": seed_base, "scanned": scanned,
                         "headroom_min_n": h.HEADROOM_MIN_N, "k": K, "budget": h.BUDGET,
                         "search_order": "random.Random('ho62b|order|<key>') on atoms then reducers",
                         "task_splits": "train=checks[:4], test=checks[4:], adv=[], hidden_eval=[]",
                         "battery": "labelled (stratum, idx) from U; UnionBatteryEvaluator"},
        "arms": list(ARMS),
        "endpoints": {"primary": "accepted-program agreement replay vs search",
                      "secondary": "wrong-accept status agreement",
                      "capability": "wrong accepts under the real search"},
        "hypotheses": {
            "V1": "exact accepted-program agreement >= 95% of task-arm pairs",
            "V2": "wrong-status agreement >= 95%",
            "V3": "real search: wrong(SEQ16) < wrong(MID)",
            "V4": "real search: wrong(SEQ16) < wrong(DSB)",
            "V5": "reported: mean real search ops"},
        "decision": "REPLAY_VALIDATED iff V1 and V2; REPLAY_INVALID otherwise. V3/V4 decide "
                    "whether SEQ-2's ordering survives real execution; on REPLAY_INVALID, "
                    "SEQ-2 is withdrawn as an endpoint artefact.",
        "prediction": "V1 and V2 pass (the replay mirrors attempt_dsl's criteria); V3 and V4 "
                      "hold. If V1 fails, the SEQ-2 result is invalid.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_seq3_replay_validation.py",
            "cain/ho10_power/phase_seq2_family_c.py",
            "cain/ho10_power/phase_ho62_nearmiss_battery.py",
            "cain/meta_evo_v9/atom_dsl.py")},
    }
    pp = OUT / "RSI_SEQ3_PREREGISTRATION.json"
    pp.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pp)
    pre_sha = hashlib.sha256(pp.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    with ProcessPoolExecutor(7) as ex:
        outs = list(ex.map(run_task, [(tid, key) for tid, key in tasks]))
    wall = round(time.perf_counter() - t0, 2)
    rows = [r for rs in outs for r in rs]
    stats, flags, verdict = analyse(rows)
    res = {"schema": "cain42.rsi_seq3.replay_validation.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa,
           "precompute_seconds": pre_s, "wall_seconds": wall,
           "tasks": len(tasks), "scanned": scanned, "seed_base": seed_base,
           "stats": stats, "flags": flags, "verdict": verdict,
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_SEQ3_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("\n=== RSI-SEQ-3 === wall", wall)
    print("replay wrong", stats["wrong_replay"])
    print("search wrong", stats["wrong_search"])
    print("agree pid", stats["agree_pid"], "agree wrong", stats["agree_wrong"])
    print("V3", stats["V3"], "V4", stats["V4"])
    print("flags", flags, "VERDICT", verdict)


if __name__ == "__main__":
    main()
