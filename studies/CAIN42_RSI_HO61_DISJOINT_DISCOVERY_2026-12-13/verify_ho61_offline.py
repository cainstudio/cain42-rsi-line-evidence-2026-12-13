#!/usr/bin/env python3
"""Zero-CAIN-import verifier for RSI-HO-61 (disjoint discovery).

Recomputes every statistic, sign test, flag and verdict from the raw rows; checks the
disjointness invariant, stream order, battery sizes/compositions, and the exploratory
compute-matched control (DSB vs DSBM_FITS) from its own rows.
Exit 0 = VERIFIED, exit 1 = FAILED.
"""
import hashlib
import json
import math
import pathlib
import statistics as st
import sys

HERE = pathlib.Path(__file__).resolve().parent
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
ARMS = ("BASE", "SHORT", "DSB", "DSBM", "RAND", "LONG")
KEYS = {"E1", "E2", "E3", "E4", "E5", "DISJOINT"}


def fail(m):
    print("FAIL:", m)
    print("HO61 VERIFY FAILED")
    return 1


def sp(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def main():
    res = json.loads((HERE / "RSI_HO61_RESULTS.json").read_text())
    pb = (HERE / "RSI_HO61_PREREGISTRATION.json").read_bytes()
    pre = json.loads(pb)
    if hashlib.sha256(pb).hexdigest() != res["prereg_sha256"]:
        return fail("prereg sha")
    if res["status_line"] != STATUS or pre["status_line"] != STATUS:
        return fail("status")
    if set(pre["hypotheses"]) != KEYS:
        return fail("hypotheses")
    d = pre["design"]
    S, L, K = d["streams"], d["stream_length"], d["k"]
    A = pre["seeds"]["A"]
    if d["arms"] != list(ARMS):
        return fail("arm list")

    rows = res["raw_rows"]
    tv = {(r["stream"], r["pos"], r["arm"]): r for r in rows}
    if len(tv) != S * L * len(ARMS):
        return fail(f"row count {len(tv)}")

    # ---- order, sizes, composition, disjointness ---------------------------
    for sid in range(S):
        for p in range(L):
            exp = (A[2 * sid + p // 6], p % 6)
            for a in ARMS:
                r = tv[(sid, p, a)]
                if (r["seed"], r["idx"]) != exp:
                    return fail("stream order")
                if r["true_ok"] and not r["accepted"]:
                    return fail("true_ok without accept")
                if r["truth_size"] != 155:
                    return fail("truth size")
                if r["battery_size"] != (0 if a == "BASE" else K):
                    return fail(f"battery size {a}")
                if r["overlap"] != 0 or r["universe_truth_overlap"] != 0:
                    return fail("battery/truth overlap")
            if tv[(sid, p, "SHORT")]["bat_short"] != K:
                return fail("SHORT not all short")
            if tv[(sid, p, "LONG")]["bat_long"] != K:
                return fail("LONG not all long")
            if tv[(sid, p, "DSB")]["bat_short"] + tv[(sid, p, "DSB")]["bat_long"] != K:
                return fail("DSB composition sum")

    # ---- statistics --------------------------------------------------------
    ks = [(sid, p) for sid in range(S) for p in range(L)]
    W = lambda k, a: int(tv[k + (a,)]["accepted"] and not tv[k + (a,)]["true_ok"])
    T = lambda k, a: int(tv[k + (a,)]["true_ok"])

    def pair(a1, a2):
        b = sum(1 for k in ks if W(k, a2) and not W(k, a1))
        c = sum(1 for k in ks if W(k, a1) and not W(k, a2))
        return b, c, sp(b, c)

    wrong = {a: sum(W(k, a) for k in ks) for a in ARMS}
    true = {a: sum(T(k, a) for k in ks) for a in ARMS}
    s = res["stats"]
    if s["wrong"] != wrong or s["true"] != true:
        return fail("counts")
    for key, args in (("dsb_vs_base", ("DSB", "BASE")), ("dsb_vs_rand", ("DSB", "RAND")),
                      ("dsb_vs_match", ("DSB", "DSBM")), ("dsb_vs_short", ("DSB", "SHORT")),
                      ("short_vs_base", ("SHORT", "BASE"))):
        b, c, p = pair(*args)
        if [s[key]["b"], s[key]["c"]] != [b, c] or abs(s[key]["p"] - p) > 1e-12:
            return fail("pair " + key)
    rd = 1 - wrong["DSB"] / wrong["BASE"] if wrong["BASE"] else 0.0
    rs = 1 - wrong["SHORT"] / wrong["BASE"] if wrong["BASE"] else 0.0
    F = {"E1": pair("SHORT", "BASE")[2] < 0.05 and rs >= 0.50,
         "E2": pair("DSB", "BASE")[2] < 0.05 and rd >= 0.50,
         "E3": pair("DSB", "DSBM")[2] < 0.05,
         "E4": pair("DSB", "RAND")[2] < 0.05,
         "E5": wrong["DSB"] <= wrong["SHORT"] + 5 and true["DSB"] >= true["SHORT"] - 3,
         "DISJOINT": max(r["overlap"] for r in rows) == 0
                     and max(r["universe_truth_overlap"] for r in rows) == 0}
    v = ("DESIGN_INVALID_OVERLAP" if not F["DISJOINT"] else
         "DISCOVERY_SUPPORTED" if all(F[x] for x in ("E2", "E3", "E4", "E5")) else
         "PARTIAL" if (F["E2"] and F["E4"]) else "DISCOVERY_NOT_SUPPORTED")
    if res["flags"] != F or res["verdict"] != v:
        return fail("flags/verdict")

    # ---- exploratory compute-matched control ------------------------------
    cc = json.loads((HERE / "HO61_COMPUTE_CONTROL.json").read_text())
    if cc.get("confirmatory") is not False:
        return fail("compute control must be labelled non-sealed")
    ctl = {(r["stream"], r["pos"]): r for r in cc["rows"]}
    dsb = {k: tv[k + ("DSB",)] for k in ks}
    b = sum(1 for k in ks if (ctl[k]["accepted"] and not ctl[k]["true_ok"])
            and not (dsb[k]["accepted"] and not dsb[k]["true_ok"]))
    c = sum(1 for k in ks if (dsb[k]["accepted"] and not dsb[k]["true_ok"])
            and not (ctl[k]["accepted"] and not ctl[k]["true_ok"]))
    p = sp(b, c)
    cw = sum(1 for k in ks if ctl[k]["accepted"] and not ctl[k]["true_ok"])
    ct = sum(ctl[k]["true_ok"] for k in ks)
    if [cc["b"], cc["c"]] != [b, c] or abs(cc["p"] - p) > 1e-12:
        return fail("compute control pair")
    if cc["ctl_wrong"] != cw or cc["ctl_true"] != ct:
        return fail("compute control counts")
    if abs(st.fmean(ctl[k]["ops"] + ctl[k]["select_ops"] for k in ks)
           - st.fmean(dsb[k]["ops"] + dsb[k]["select_ops"] for k in ks)) > 200:
        return fail("compute control is not compute-matched")

    print(f"wrong {wrong}")
    print(f"true  {true}")
    print(f"DSB<BASE b={s['dsb_vs_base']['b']} c={s['dsb_vs_base']['c']} p={s['dsb_vs_base']['p']:.3g}")
    print(f"DSB<DSBM b={s['dsb_vs_match']['b']} c={s['dsb_vs_match']['c']} p={s['dsb_vs_match']['p']:.3g}")
    print(f"DSB<SHORT b={s['dsb_vs_short']['b']} c={s['dsb_vs_short']['c']} p={s['dsb_vs_short']['p']:.3g}")
    print(f"compute control: DSB {wrong['DSB']} vs DSBM_FITS {cw}; b={b} c={c} p={p:.3g}")
    print("flags", F, "verdict", v)
    print("HO61 VERIFIED")
    return 0


sys.exit(main())
