#!/usr/bin/env python3
"""Zero-CAIN-import verifier for RSI-HO-59 (learning vs static design).

Recomputes every statistic, exact sign test, flag and the verdict from the raw rows,
and checks the design invariants that make the comparison valid:
  * prereg hash, status line, hypothesis set, decision rule;
  * stream order and task seeds for both families;
  * battery start volumes (pool, pool+155 short, pool+155 short+harvest);
  * true_ok implies accepted;
  * ops ratios recomputed from the rows.

Exit 0 = VERIFIED, exit 1 = FAILED.  No import from `cain`.
"""
import hashlib
import json
import math
import pathlib
import statistics as st
import sys

HERE = pathlib.Path(__file__).resolve().parent
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
FAMS = ("A", "B")
ARMS = ("BASE", "ONLINE", "STATIC_SHORT", "ONLINE_SHORT")
FLAG_KEYS = {"GATE", "Q0", "Q1", "Q2", "Q3"}
N_SHORT = 155


def fail(m):
    print("FAIL:", m)
    print("HO59 VERIFY FAILED")
    return 1


def sp(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def main():
    res = json.loads((HERE / "RSI_HO59_RESULTS.json").read_text())
    pb = (HERE / "RSI_HO59_PREREGISTRATION.json").read_bytes()
    pre = json.loads(pb)
    if hashlib.sha256(pb).hexdigest() != res["prereg_sha256"]:
        return fail("prereg sha")
    if res["status_line"] != STATUS or pre["status_line"] != STATUS:
        return fail("status line")
    if set(pre["hypotheses"]) != FLAG_KEYS:
        return fail("hypothesis set")
    if res["study_id"] != pre["study_id"]:
        return fail("study id")
    if res["external_replications"] != 0:
        return fail("external replication claim")

    d = pre["design"]
    if tuple(d["arms"]) != ARMS:
        return fail("arm list")
    S, L = d["streams_per_family"], d["stream_length"]
    seeds = pre["seeds"]
    for f in FAMS:
        if len(seeds[f]) != 2 * S:
            return fail(f"seed count {f}")

    # ---- raw rows ----------------------------------------------------------
    tv = {(r["family"], r["stream"], r["pos"], r["arm"]): r for r in res["raw_rows"]}
    if len(tv) != len(FAMS) * S * L * len(ARMS):
        return fail(f"row count {len(tv)}")
    for f in FAMS:
        for sid in range(S):
            for p in range(L):
                exp = (seeds[f][2 * sid + p // 6], p % 6)
                b0 = tv[(f, sid, 0, "BASE")]["battery_size"]
                for a in ARMS:
                    r = tv[(f, sid, p, a)]
                    if (r["seed"], r["idx"]) != exp:
                        return fail(f"stream order {f}")
                    if r["true_ok"] and not r["accepted"]:
                        return fail("true_ok without accept")
                # start volumes: ONLINE starts at pool; static arms add 155 shorts
                if tv[(f, sid, 0, "ONLINE")]["battery_size"] != b0:
                    return fail(f"ONLINE start volume {f}")
                for a in ("STATIC_SHORT", "ONLINE_SHORT"):
                    if tv[(f, sid, 0, a)]["battery_size"] != b0 + N_SHORT:
                        return fail(f"{a} start volume {f}")

    # ---- statistics --------------------------------------------------------
    W = lambda k, a: int(tv[k + (a,)]["accepted"] and not tv[k + (a,)]["true_ok"])
    T = lambda k, a: int(tv[k + (a,)]["true_ok"])

    def block(ks):
        def pair(a1, a2):
            b = sum(1 for k in ks if W(k, a2) and not W(k, a1))
            c = sum(1 for k in ks if W(k, a1) and not W(k, a2))
            return {"b": b, "c": c, "p_one_sided": sp(b, c)}

        mo = lambda a: st.fmean(tv[k + (a,)]["ops"] for k in ks)
        return {"n_tasks": len(ks),
                "wrong": {a: sum(W(k, a) for k in ks) for a in ARMS},
                "true": {a: sum(T(k, a) for k in ks) for a in ARMS},
                "online_vs_base": pair("ONLINE", "BASE"),
                "online_vs_static": pair("ONLINE", "STATIC_SHORT"),
                "static_vs_online": pair("STATIC_SHORT", "ONLINE"),
                "onlineshort_vs_static": pair("ONLINE_SHORT", "STATIC_SHORT"),
                "ops_vs_base": {a: mo(a) / mo("BASE") for a in ARMS}}

    keys = sorted({k[:3] for k in tv})
    out = {f: block([k for k in keys if k[0] == f]) for f in FAMS}
    out["POOLED"] = block(keys)
    P = out["POOLED"]
    F = {"GATE": P["wrong"]["BASE"] >= 20,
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

    if res["flags"] != F or res["verdict"] != v:
        return fail("flags/verdict")
    for k in out:
        s, o = res["stats"][k], out[k]
        for fld in ("n_tasks", "wrong", "true", "ops_vs_base"):
            if s[fld] != o[fld]:
                return fail(f"{k}.{fld}")
        for pk in ("online_vs_base", "online_vs_static", "static_vs_online",
                   "onlineshort_vs_static"):
            if [s[pk][x] for x in ("b", "c")] != [o[pk][x] for x in ("b", "c")]:
                return fail(f"{k}.{pk}")
            if abs(s[pk]["p_one_sided"] - o[pk]["p_one_sided"]) > 1e-12:
                return fail(f"{k}.{pk}.p")

    for k in ("A", "B", "POOLED"):
        o = out[k]
        print(f"{k}: wrong {o['wrong']}  ONLINE<BASE b={o['online_vs_base']['b']} "
              f"c={o['online_vs_base']['c']} p={o['online_vs_base']['p_one_sided']:.3g}  "
              f"SHORT<ONLINE b={o['static_vs_online']['b']} c={o['static_vs_online']['c']} "
              f"p={o['static_vs_online']['p_one_sided']:.3g}")
    print("ops_vs_base", {a: round(P["ops_vs_base"][a], 3) for a in ARMS})
    print("flags", F, "verdict", v)
    print("HO59 VERIFIED")
    return 0


sys.exit(main())
