#!/usr/bin/env python3
"""Zero-CAIN-import verifier for RSI-HO-65 (independent sequential band discovery).

Recomputes every mean, sign test, curve, flag and verdict from the raw rows; checks the
construction invariants (SHORT rejection identically zero, headroom, battery sizes and
compositions), the label-budget curve, and the mechanism diagnostic.
Exit 0 = VERIFIED, exit 1 = FAILED.
"""
import hashlib
import json
import math
import statistics as st
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
ARMS = ("SHORT", "MID", "LONG", "RAND", "DSB", "SEQ", "RANDSEQ", "ORACLE")
K, KMAX = 16, 32
CURVE = (8, 16, 32)
KEYS = {"GATE", "S1", "S2", "S3", "S4", "S5"}


def fail(m):
    print("FAIL:", m)
    print("HO65 VERIFY FAILED")
    return 1


def sp(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def main():
    res = json.loads((HERE / "RSI_HO65_RESULTS.json").read_text())
    pb = (HERE / "RSI_HO65_PREREGISTRATION.json").read_bytes()
    pre = json.loads(pb)
    if hashlib.sha256(pb).hexdigest() != res["prereg_sha256"]:
        return fail("prereg sha")
    if res["status_line"] != STATUS or pre["status_line"] != STATUS:
        return fail("status")
    if set(pre["hypotheses"]) != KEYS:
        return fail("hypotheses")
    if pre["design"]["k"] != K or pre["design"]["k_max"] != KMAX:
        return fail("k design")

    rows = res["raw_rows"]
    by = {}
    for r in rows:
        by.setdefault((r["task_id"], r["k"]), {})[r["arm"]] = r
    n_tasks = len({t for t, _ in by})
    if n_tasks != 480:
        return fail(f"task count {n_tasks}")
    if len(rows) != n_tasks * len(ARMS) * len(CURVE):
        return fail("row count")
    for (t, k), v in by.items():
        if set(v) != set(ARMS):
            return fail("arm set")
        for a in ARMS:
            r = v[a]
            if not (0 <= r["battery_size"] <= k):
                return fail("battery size")
            if r["bat_short"] + r["bat_mid"] + r["bat_long"] != r["battery_size"]:
                return fail("composition sum")
            if not (0.0 <= r["rejection_rate"] <= 1.0):
                return fail("rate range")
    if max(r["rejection_rate"] for r in rows if r["arm"] == "SHORT") != 0.0:
        return fail("SHORT rejected a near-miss (construction broken)")

    head = {t: v for (t, k), v in by.items() if k == K}
    tasks = sorted(head)
    if min(head[t]["DSB"]["near_n"] for t in tasks) < 8:
        return fail("headroom")

    def pair(a1, a2):
        b = c = 0
        for t in tasks:
            r1, r2 = head[t][a1]["rejection_rate"], head[t][a2]["rejection_rate"]
            if r1 > r2:
                b += 1
            elif r1 < r2:
                c += 1
        return b, c, sp(b, c)

    mean = {a: st.fmean(head[t][a]["rejection_rate"] for t in tasks) for a in ARMS}
    s = res["stats"]
    if any(abs(s["mean_rejection"][a] - mean[a]) > 1e-12 for a in ARMS):
        return fail("means")
    for key, args in (("SEQ_vs_RAND", ("SEQ", "RAND")), ("SEQ_vs_DSB", ("SEQ", "DSB")),
                      ("SEQ_vs_MID", ("SEQ", "MID")), ("SEQ_vs_RANDSEQ", ("SEQ", "RANDSEQ")),
                      ("MID_vs_RAND", ("MID", "RAND"))):
        b, c, p = pair(*args)
        if [s["pairs"][key]["b"], s["pairs"][key]["c"]] != [b, c] or abs(s["pairs"][key]["p"] - p) > 1e-12:
            return fail("pair " + key)

    curve = {}
    for kk in CURVE:
        sel = {t: v for (t, k2), v in by.items() if k2 == kk}
        curve[kk] = {a: st.fmean(sel[t][a]["rejection_rate"] for t in sel)
                     for a in ("SHORT", "MID", "RAND", "DSB", "SEQ", "RANDSEQ")}
        for a, val in curve[kk].items():
            if abs(s["curve"][str(kk)][a] - val) > 1e-12:
                return fail(f"curve {kk} {a}")
    midfrac = st.fmean(head[t]["SEQ"]["seq_mid_frac"] for t in tasks)
    if abs(s["seq_mid_frac"] - midfrac) > 1e-12:
        return fail("mid frac")

    F = {"GATE": n_tasks >= 480 and s["mean_near_n"] >= 12,
         "S1": pair("SEQ", "RAND")[2] < 0.05,
         "S2": pair("SEQ", "DSB")[2] < 0.05,
         "S3": mean["SEQ"] >= mean["MID"] - 0.05,
         "S4": pair("SEQ", "RANDSEQ")[2] < 0.05,
         "S5": midfrac >= 0.50}
    v = ("HEADROOM_FAILED" if not F["GATE"] else
         "BAND_DISCOVERY_SUPPORTED" if all(F[x] for x in ("S1", "S2", "S3", "S4")) else
         "PARTIAL" if (F["S1"] and F["S2"]) else "NOT_SUPPORTED")
    if res["flags"] != F or res["verdict"] != v:
        return fail("flags/verdict")
    if res["external_replications"] != 0:
        return fail("external replication claim")

    print("mean rejection", {a: round(x, 4) for a, x in mean.items()})
    for key in ("SEQ_vs_RAND", "SEQ_vs_DSB", "SEQ_vs_MID", "SEQ_vs_RANDSEQ"):
        print(key, s["pairs"][key])
    print("curve", {kk: {a: round(x, 3) for a, x in d.items()} for kk, d in curve.items()})
    print("seq mid frac", round(midfrac, 3), "mean |N|", round(s["mean_near_n"], 1))
    print("flags", F, "verdict", v)
    print("HO65 VERIFIED")
    return 0


sys.exit(main())
