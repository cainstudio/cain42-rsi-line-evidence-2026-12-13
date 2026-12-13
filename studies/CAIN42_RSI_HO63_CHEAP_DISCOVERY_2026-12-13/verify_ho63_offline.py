#!/usr/bin/env python3
"""Zero-CAIN-import verifier for RSI-HO-63 (cheap discovery and label efficiency).

Recomputes every count, sign test, cost ratio, flag and the verdict from the raw rows;
checks stream order against the preregistered seeds, battery sizes and labels per arm,
CHEAP_CTRL's charged selection cost (= DSB_CHEAP's), the DSB_CHEAP/CHEAP_CTRL short/long
composition match, and the disjointness invariant. Exit 0 = VERIFIED, 1 = FAILED.
"""
import hashlib
import json
import math
import pathlib
import statistics as st
import sys

HERE = pathlib.Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parent
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
ARMS = ("BASE", "SHORT16", "RAND16", "DSB_FULL", "DSB_CHEAP", "CHEAP_CTRL", "SHORT64", "ALLU128")
SIZES = {"BASE": 0, "SHORT16": 16, "RAND16": 16, "DSB_FULL": 16, "DSB_CHEAP": 16,
         "CHEAP_CTRL": 16, "SHORT64": 64, "ALLU128": 128}
KEYS = {"C0", "C1", "C2", "C3", "C4", "C5", "DISJOINT"}


def fail(m):
    print("FAIL:", m)
    print("HO63 VERIFY FAILED")
    return 1


def sp(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def main():
    res = json.loads((HERE / "RSI_HO63_RESULTS.json").read_text())
    pb = (HERE / "RSI_HO63_PREREGISTRATION.json").read_bytes()
    pre = json.loads(pb)
    if hashlib.sha256(pb).hexdigest() != res["prereg_sha256"]:
        return fail("prereg sha")
    if res["status_line"] != STATUS or pre["status_line"] != STATUS:
        return fail("status line")
    if set(pre["hypotheses"]) != KEYS:
        return fail("hypothesis set")
    d = pre["design"]
    if d["arms"] != list(ARMS) or d["labels"] != SIZES:
        return fail("arms/labels")
    if res["params"] != d["dsb_cheap_params"]:
        return fail("params differ from preregistration")
    S, L = d["streams"], d["stream_length"]
    A = pre["seeds"]["A"]
    rows = res["raw_rows"]
    tv = {(r["stream"], r["pos"], r["arm"]): r for r in rows}
    if len(tv) != S * L * len(ARMS) or len(rows) != len(tv):
        return fail(f"row count {len(rows)}")
    for sid in range(S):
        for p in range(L):
            exp = (A[2 * sid + p // 6], p % 6)
            for a in ARMS:
                r = tv[(sid, p, a)]
                if (r["seed"], r["idx"]) != exp:
                    return fail("stream order")
                if r["true_ok"] and not r["accepted"]:
                    return fail("true_ok without accept")
                if r["battery_size"] != SIZES[a] or r["labels"] != SIZES[a]:
                    return fail(f"battery size {a}")
                if r["overlap"] != 0 or r["universe_truth_overlap"] != 0:
                    return fail("overlap with truth")
            c, x = tv[(sid, p, "DSB_CHEAP")], tv[(sid, p, "CHEAP_CTRL")]
            if c["select_ops"] != x["select_ops"]:
                return fail("CHEAP_CTRL not charged DSB_CHEAP's selection cost")
            if c["bat_short"] != x["bat_short"]:
                return fail("CHEAP_CTRL composition mismatch")
            if tv[(sid, p, "SHORT16")]["bat_short"] != 16 or tv[(sid, p, "SHORT64")]["bat_short"] != 64:
                return fail("short arms not all short")

    ks = [(sid, p) for sid in range(S) for p in range(L)]
    W = lambda k, a: int(tv[k + (a,)]["accepted"] and not tv[k + (a,)]["true_ok"])
    T = lambda k, a: int(tv[k + (a,)]["true_ok"])

    def pair(a1, a2):
        b = sum(1 for k in ks if W(k, a2) and not W(k, a1))
        c = sum(1 for k in ks if W(k, a1) and not W(k, a2))
        return {"b": b, "c": c, "p": sp(b, c)}

    s = res["stats"]
    wrong = {a: sum(W(k, a) for k in ks) for a in ARMS}
    true = {a: sum(T(k, a) for k in ks) for a in ARMS}
    tot = {a: st.fmean(tv[k + (a,)]["ops"] for k in ks) + st.fmean(tv[k + (a,)]["select_ops"] for k in ks)
           for a in ARMS}
    if wrong != s["wrong"] or true != s["true"]:
        return fail("wrong/true counts")
    for a in ARMS:
        if abs(tot[a] - s["total_ops"][a]) > 1e-6:
            return fail(f"total ops {a}")
    pairs = {"cheap_vs_ctrl": ("DSB_CHEAP", "CHEAP_CTRL"), "cheap_vs_short16": ("DSB_CHEAP", "SHORT16"),
             "cheap_vs_rand16": ("DSB_CHEAP", "RAND16"), "cheap_vs_full": ("DSB_CHEAP", "DSB_FULL"),
             "full_vs_cheap": ("DSB_FULL", "DSB_CHEAP"), "full_vs_short16": ("DSB_FULL", "SHORT16"),
             "cheap_vs_short64": ("DSB_CHEAP", "SHORT64"), "short64_vs_cheap": ("SHORT64", "DSB_CHEAP"),
             "allu_vs_cheap": ("ALLU128", "DSB_CHEAP"), "cheap_vs_base": ("DSB_CHEAP", "BASE")}
    for k, (a1, a2) in pairs.items():
        q = pair(a1, a2)
        if (q["b"], q["c"]) != (s[k]["b"], s[k]["c"]) or abs(q["p"] - s[k]["p"]) > 1e-12:
            return fail(f"pair {k}")
    cr = tot["DSB_CHEAP"] / tot["SHORT16"]
    if abs(cr - s["cost_ratio_cheap_short16"]) > 1e-9:
        return fail("cost ratio")
    noninf = 3
    costx = 2.0
    F = {"DISJOINT": True,
         "C0_replicates_HO61": pair("DSB_FULL", "SHORT16")["p"] < 0.05,
         "C1_noninferior_and_cheap": wrong["DSB_CHEAP"] <= wrong["DSB_FULL"] + noninf and cr <= costx,
         "C2_ranking_causal": pair("DSB_CHEAP", "CHEAP_CTRL")["p"] < 0.05,
         "C3_beats_designed16": pair("DSB_CHEAP", "SHORT16")["p"] < 0.05,
         "C4_label_efficient": wrong["DSB_CHEAP"] <= wrong["SHORT64"],
         "C5_selection_dominated_on_ops": wrong["ALLU128"] <= wrong["DSB_CHEAP"]
                                          and tot["ALLU128"] < tot["DSB_CHEAP"]}
    if F != res["flags"]:
        return fail(f"flags {F} vs {res['flags']}")
    if F["C1_noninferior_and_cheap"] and F["C2_ranking_causal"] and F["C3_beats_designed16"]:
        v = "CHEAP_DISCOVERY_SUPPORTED"
    elif F["C2_ranking_causal"] and F["C3_beats_designed16"]:
        v = "PARTIAL_DISCOVERY_NOT_CHEAP"
    else:
        v = "CHEAP_DISCOVERY_NOT_SUPPORTED"
    if v != res["verdict"]:
        return fail("verdict")
    if res.get("external_replications") != 0:
        return fail("external replication count")
    print(f"wrong {wrong}")
    print(f"cost ratio cheap/short16 {cr:.3f}; flags {F}")
    print(f"VERDICT {v}")
    print("HO63 VERIFIED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
