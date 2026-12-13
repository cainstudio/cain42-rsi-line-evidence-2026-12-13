"""RSI-HO-58 — is cross-family carry-over the harvest's SELECTION, or just short inputs?

HO-57 found that a battery harvested on family B cuts the evaluator's wrong accepts on
cold-start family-A streams by 58 % and beats a same-size random B-pool battery. After
sealing, 43/64 harvested inputs turned out to be length 2-3 while the random control was
almost all length 20 — and short inputs are known to be strong (HO-45/46). HO-58 separates
the two explanations on fresh seeds.

Arms on family A (32 cold-start streams x 12 tasks, THIN primary, FULL secondary):
  BASE           pool
  EMPTY          pool + own A-harvest
  CARRY          pool + H_B + own A-harvest
  CARRY_LEN      pool + |H_B| random B truth-distribution inputs with H_B's exact length
                 multiset (drawn from control B tasks, never counterexamples by selection)
                 + own A-harvest
  CARRY_SHORT    pool + |H_B| random B short inputs (length 1-3) + own A-harvest
  CARRY_ALLSHORT pool + all 155 B short inputs + own A-harvest   (secondary, reported only)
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

OUT = REPO / "CAIN42_RSI_HO58_LENGTH_FALSIFICATION_2026-12-13"
STATUS = h55.STATUS
N_STREAMS, STREAM_LEN, BUDGET_A = 32, 12, 3200
REGIMES = {"THIN": 0, "FULL": None}
ARMS = ("BASE", "EMPTY", "CARRY", "CARRY_LEN", "CARRY_SHORT", "CARRY_ALLSHORT")
GATE_MIN_WRONG = 20


def len_matched(h_b, ctrl_seeds, tag):
    """For each H_B item draw a random B truth-input of the same length from control tasks."""
    hb = {tuple(x) for x in h_b}
    by_len = {}
    for s in ctrl_seeds:
        for k in range(6):
            _, _, _, truth = h55._ctx("B", s, k)
            for x, _ in truth:
                if tuple(x) not in hb:
                    by_len.setdefault(len(x), set()).add(tuple(x))
    rng, used, out = random.Random(tag), set(), []
    for x in h_b:
        n = len(x)
        lens = sorted(by_len, key=lambda m: (abs(m - n), m))
        for m in lens:
            cand = sorted(by_len[m] - used)
            if cand:
                pick = rng.choice(cand)
                used.add(pick)
                out.append(list(pick))
                break
    return out


def short_sample(n, tag):
    pool = h55.FAM["B"]["short"]()
    return random.Random(tag).sample(pool, min(n, len(pool)))


def _job(args):
    regime, sid, arm, order, carried = args
    _, rows, own = h57.arm_stream((arm, order, carried, BUDGET_A, REGIMES[regime]))
    for r in rows:
        r.update(regime=regime, stream=sid)
    return regime, sid, arm, rows, own


def analyse(rows):
    tv = {(r["regime"], r["stream"], r["pos"], r["arm"]): r for r in rows if r["family"] == "A"}
    keys = sorted({k[:3] for k in tv})
    W = lambda k, a: int(tv[k + (a,)]["accepted"] and not tv[k + (a,)]["true_ok"])
    T = lambda k, a: int(tv[k + (a,)]["true_ok"])
    out = {}
    for reg in REGIMES:
        ks = [k for k in keys if k[0] == reg]
        def pair(a1, a2):
            b = sum(1 for k in ks if W(k, a2) and not W(k, a1))
            c = sum(1 for k in ks if W(k, a1) and not W(k, a2))
            return {"b": b, "c": c, "p_one_sided": h57.sign_test_p(b, c)}
        wrong = {a: sum(W(k, a) for k in ks) for a in ARMS}
        mo = lambda a: st.fmean(tv[k + (a,)]["ops"] for k in ks)
        out[reg] = {"n_tasks": len(ks), "wrong": wrong,
                    "true": {a: sum(T(k, a) for k in ks) for a in ARMS},
                    "carry_vs_empty": pair("CARRY", "EMPTY"),
                    "carry_vs_len": pair("CARRY", "CARRY_LEN"),
                    "carry_vs_short": pair("CARRY", "CARRY_SHORT"),
                    "carry_vs_allshort": pair("CARRY", "CARRY_ALLSHORT"),
                    "rel_reduction": (1 - wrong["CARRY"] / wrong["EMPTY"]) if wrong["EMPTY"] else 0.0,
                    "ops_ratio": mo("CARRY") / mo("BASE")}
    th = out["THIN"]
    F = {"GATE": th["wrong"]["EMPTY"] >= GATE_MIN_WRONG,
         "R": th["carry_vs_empty"]["p_one_sided"] < 0.05 and th["rel_reduction"] >= 0.25,
         "F1": th["carry_vs_len"]["p_one_sided"] < 0.05,
         "F2": th["carry_vs_short"]["p_one_sided"] < 0.05,
         "G_FULL_F1": out["FULL"]["carry_vs_len"]["p_one_sided"] < 0.05}
    if not F["GATE"]:
        v = "HEADROOM_FAILED"
    elif not F["R"]:
        v = "REPLICATION_FAILED"
    elif F["F1"] and F["F2"]:
        v = "SELECTION_MATTERS"
    elif not F["F1"] and not F["F2"]:
        v = "LENGTH_EXPLAINS"
    else:
        v = "MIXED"
    return out, F, v


def main():
    OUT.mkdir(exist_ok=True)
    beacon = get_drand_beacon()
    bb = bytes.fromhex(beacon["randomness"])

    def draw(tag, base, n):
        s, i = [], 0
        while len(s) < n:
            v = int.from_bytes(hashlib.sha256(bb + f"|ho58|{tag}|".encode() + i.to_bytes(4, "big")).digest()[:4], "big") % 90000 + base
            if v not in s:
                s.append(v)
            i += 1
        return s
    seeds_b = draw("B", 61000000, 16)
    seeds_ctrl = draw("Bctrl", 62000000, 16)
    seeds_a = draw("A", 63000000, 2 * N_STREAMS)
    order_b = [(s, k) for s in seeds_b for k in range(6)]
    streams = {sid: [(seeds_a[2 * sid + j // 6], j % 6) for j in range(STREAM_LEN)] for sid in range(N_STREAMS)}
    pre = {
        "schema": "cain42.rsi_ho58.length_falsification.preregistration.v1",
        "organization": "FIRME AI CORPORATION", "status_line": STATUS,
        "study_id": "RSI-HO-58-LENGTH-FALSIFICATION",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "question": "Does the B-harvested battery reduce family-A wrong accepts beyond (a) random "
                    "B inputs with the same length multiset and (b) random B short inputs?",
        "motivation": "HO-57 (commit 9be6c4395): 43/64 harvested inputs were length 2-3 while its "
                      "random control was long-input; HO-45/46 found short inputs strong.",
        "design": {"A_streams": N_STREAMS, "stream_length": STREAM_LEN, "budget_A": BUDGET_A,
                   "B_harvest": "96 fresh B tasks, full pool, budget 51200, ONLINE",
                   "regimes": {"THIN": "pool_k=0", "FULL": "full per-task probe pool"},
                   "arms": list(ARMS),
                   "CARRY_LEN": "per H_B item, a random distinct B truth-input of the same length "
                                "(nearest length if none) from 16 control B seeds x 6 tasks, "
                                "excluding H_B members",
                   "CARRY_SHORT": "|H_B| random distinct B short inputs (length 1-3, 155 total)",
                   "CARRY_ALLSHORT": "all 155 B short inputs (secondary, reported only)"},
        "seeds": {"B": seeds_b, "B_control": seeds_ctrl, "A": seeds_a},
        "primary_endpoint": "THIN wrong-accept count; exact one-sided sign test on discordant tasks",
        "hypotheses": {
            "GATE": f"THIN EMPTY wrong >= {GATE_MIN_WRONG} else HEADROOM_FAILED",
            "R": "replication of HO-57 P1: CARRY vs EMPTY p < 0.05 and reduction >= 25 %",
            "F1": "CARRY vs CARRY_LEN p < 0.05 (selection beyond length distribution)",
            "F2": "CARRY vs CARRY_SHORT p < 0.05 (selection beyond adding short inputs)",
            "G_FULL_F1": "FULL regime F1 (secondary, reported only)",
        },
        "decision": "HEADROOM_FAILED if not GATE; REPLICATION_FAILED if not R; SELECTION_MATTERS "
                    "iff F1 and F2; LENGTH_EXPLAINS iff neither; MIXED otherwise.",
        "prediction": "R replicates. F1 and F2 FAIL: a length-matched random battery is about as "
                      "good, so HO-57's content advantage is input length, not learned selection "
                      "(verdict LENGTH_EXPLAINS). CARRY_ALLSHORT likely beats CARRY outright.",
        "randomness_beacon": beacon,
        "code_hashes": {f: hashlib.sha256((REPO / f).read_bytes()).hexdigest() for f in (
            "cain/ho10_power/phase_ho58_length_falsification.py",
            "cain/ho10_power/phase_ho57_headroom_carryover.py",
            "cain/ho10_power/phase_ho55_fresh_transfer.py", "cain/ho10_power/family_a.py",
            "cain/ho10_power/phase_ho47_calibration_transfer.py", "cain/meta_evo_v9/atom_dsl.py")},
    }
    pp = OUT / "RSI_HO58_PREREGISTRATION.json"
    pp.write_text(json.dumps(pre, indent=1) + "\n")
    ts_ok, tsa = tsr_stamp(pp)
    pre_sha = hashlib.sha256(pp.read_bytes()).hexdigest()
    print("prereg", pre_sha[:16], "rfc3161", ts_ok, flush=True)

    t0 = time.perf_counter()
    h_b, b_rows = h57.harvest_b(order_b)
    lm = len_matched(h_b, seeds_ctrl, f"ho58|len|{beacon['randomness']}")
    sh = short_sample(len(h_b), f"ho58|short|{beacon['randomness']}")
    allsh = h55.FAM["B"]["short"]()
    carried = {"BASE": [], "EMPTY": [], "CARRY": h_b, "CARRY_LEN": lm,
               "CARRY_SHORT": sh, "CARRY_ALLSHORT": allsh}
    print("H_B", len(h_b), "len-matched", len(lm), "short", len(sh), flush=True)
    jobs = [(reg, sid, a, streams[sid], carried[a]) for reg in REGIMES for sid in range(N_STREAMS) for a in ARMS]
    with ProcessPoolExecutor(7) as ex:
        outs = list(ex.map(_job, jobs))
    wall = round(time.perf_counter() - t0, 2)
    rows = list(b_rows)
    for *_, r, _n in outs:
        rows += r
    stats, flags, verdict = analyse(rows)
    res = {"schema": "cain42.rsi_ho58.length_falsification.results.v1",
           "organization": "FIRME AI CORPORATION", "status_line": STATUS,
           "study_id": pre["study_id"], "prereg_sha256": pre_sha,
           "rfc3161_verified": ts_ok, "rfc3161_tsa": tsa, "wall_seconds": wall,
           "carried": {k: v for k, v in carried.items() if k != "CARRY_ALLSHORT"},
           "carried_sizes": {k: len(v) for k, v in carried.items()},
           "stats": stats, "flags": flags, "verdict": verdict,
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_HO58_RESULTS.json").write_text(json.dumps(res, indent=1) + "\n")
    print("\n=== RSI-HO-58 === wall", wall)
    for reg, s in stats.items():
        print(reg, json.dumps(s))
    print("flags", flags, "VERDICT", verdict)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "run":
    main()
