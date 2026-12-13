#!/usr/bin/env python3
"""Zero-CAIN-import verifier for RSI-HO-62 (near-miss battery on a short-insufficient family).

Recomputes every reported statistic, sign test, flag and verdict from the raw rows;
checks row coverage, arm set, headroom threshold, battery sizes/compositions, the
identity rejection == n_rejected / near_n, the select-op accounting, and the
construction check SHORT rejection == 0. Exit 0 = VERIFIED, exit 1 = FAILED.

It does NOT re-run the precompute or the selector (that would require CAIN imports);
it verifies the recorded evidence and every statistic derived from it.
"""
import hashlib
import json
import math
import pathlib
import statistics as st
import sys

HERE = pathlib.Path(__file__).resolve().parent
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
ARMS = ("SHORT", "MID", "LONG", "RAND", "DSB", "DSBM", "ORACLE", "DSB_MID", "DSB_ML")
HEADROOM_MIN_N = 8
N_TASKS = 480
GATE_MEAN_N = 12


def fail(m):
    print("FAIL:", m)
    print("HO62 VERIFY FAILED")
    return 1


def sp(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def main():
    res = json.loads((HERE / "RSI_HO62_RESULTS.json").read_text())
    pb = (HERE / "RSI_HO62_PREREGISTRATION.json").read_bytes()
    pre = json.loads(pb)
    if hashlib.sha256(pb).hexdigest() != res["prereg_sha256"]:
        return fail("prereg sha mismatch")
    if res["status_line"] != STATUS or pre["status_line"] != STATUS:
        return fail("status line")
    if pre["study_id"] != "RSI-HO-62-NEARMISS-BATTERY":
        return fail("study id")
    if list(pre["construction"]["batteries"]) != list(ARMS):
        return fail("arm list")

    rows = res["raw_rows"]
    if len(rows) != res["n_tasks"] * len(ARMS):
        return fail(f"row count {len(rows)}")
    tv = {}
    for r in rows:
        tv[(r["task_id"], r["arm"])] = r
    tids = sorted({r["task_id"] for r in rows})
    if len(tids) != N_TASKS:
        return fail(f"task count {len(tids)}")
    if res["n_tasks"] != N_TASKS:
        return fail("n_tasks")

    # ---- per-row structural checks ---------------------------------------
    for tid in tids:
        if set(a for (t, a) in tv if t == tid) != set(ARMS):
            return fail("missing arm")
        near = tv[(tid, "DSB")]["near_n"]
        if near < HEADROOM_MIN_N:
            return fail(f"near_n below headroom: {near}")
        for a in ARMS:
            r = tv[(tid, a)]
            if r["near_n"] != near:
                return fail("near_n disagreement across arms")
            if not (0.0 <= r["rejection_rate"] <= 1.0):
                return fail("rejection out of range")
            if abs(r["n_rejected"] - r["rejection_rate"] * near) > 1e-9:
                return fail("n_rejected / rate mismatch")
            if r["truth_size"] != 100 or r["checks_size"] != 8:
                return fail("truth/checks size")
        if tv[(tid, "SHORT")]["rejection_rate"] != 0.0:
            return fail("SHORT rejected a near-miss (construction broken)")
        if tv[(tid, "SHORT")]["bat_short"] != 16:
            return fail("SHORT composition")
        if tv[(tid, "MID")]["bat_mid"] != 16:
            return fail("MID composition")
        if tv[(tid, "LONG")]["bat_long"] != 16:
            return fail("LONG composition")
        if tv[(tid, "DSB_MID")]["bat_mid"] != 16:
            return fail("DSB_MID composition")
        for a in ("RAND", "DSB", "DSBM"):
            r = tv[(tid, a)]
            if r["bat_short"] + r["bat_mid"] + r["bat_long"] != 16:
                return fail(f"{a} composition sum")
        r = tv[(tid, "DSB_ML")]
        if r["bat_mid"] + r["bat_long"] != 16 or r["bat_short"] != 0:
            return fail("DSB_ML composition")
        if tv[(tid, "ORACLE")]["battery_size"] > 16:
            return fail("ORACLE too large")
        # select-op accounting
        for a in ("SHORT", "MID", "LONG", "RAND"):
            if tv[(tid, a)]["select_ops"] != 16:
                return fail("cheap arm select_ops")
        if tv[(tid, "DSB")]["select_ops"] != tv[(tid, "DSBM")]["select_ops"]:
            return fail("DSB/DSBM cost mismatch")
        if tv[(tid, "DSB")]["select_ops"] <= 16:
            return fail("DSB selection not charged")

    # ---- statistics ------------------------------------------------------
    def block(sel):
        mean = {a: st.fmean(tv[(t, a)]["rejection_rate"] for t in sel) for a in ARMS}

        def pair(a1, a2):
            b = sum(1 for t in sel if tv[(t, a1)]["rejection_rate"] > tv[(t, a2)]["rejection_rate"])
            c = sum(1 for t in sel if tv[(t, a1)]["rejection_rate"] < tv[(t, a2)]["rejection_rate"])
            return {"b": b, "c": c, "p": sp(b, c)}

        return {
            "n_tasks": len(sel), "mean_rejection": mean,
            "mean_near_n": st.fmean(tv[(t, "DSB")]["near_n"] for t in sel),
            "short_nonzero_tasks": sum(1 for t in sel if tv[(t, "SHORT")]["rejection_rate"] > 0),
            "pairs": {"MID_vs_RAND": pair("MID", "RAND"), "MID_vs_LONG": pair("MID", "LONG"),
                      "DSB_vs_DSBM": pair("DSB", "DSBM"), "DSB_vs_MID": pair("DSB", "MID"),
                      "DSB_vs_ORACLE": pair("DSB", "ORACLE"),
                      "DSBMID_vs_MID": pair("DSB_MID", "MID"),
                      "DSBML_vs_MID": pair("DSB_ML", "MID")},
        }

    allb = block(tids)
    head = block([t for t in tids if tv[(t, "DSB")]["near_n"] >= HEADROOM_MIN_N])
    pr, gr = head["pairs"], head["mean_rejection"]
    flags = {
        "GATE": head["n_tasks"] >= N_TASKS and head["mean_near_n"] >= GATE_MEAN_N,
        "H1": head["short_nonzero_tasks"] == 0,
        "H2": pr["MID_vs_RAND"]["p"] < 0.05 and pr["MID_vs_LONG"]["p"] < 0.05,
        "H3": pr["DSB_vs_DSBM"]["p"] < 0.05,
        "H4": gr["DSB"] >= gr["MID"] - 0.05,
        "H5": gr["DSB"] >= 0.80 * gr["ORACLE"],
    }
    if not flags["GATE"]:
        verdict = "HEADROOM_FAILED"
    elif flags["H3"] and flags["H4"] and flags["H5"]:
        verdict = "SELECTION_ADDS_VALUE"
    elif flags["H2"]:
        verdict = "BAND_EFFECT_ONLY"
    else:
        verdict = "NOT_SUPPORTED"

    if verdict != res["verdict"]:
        return fail(f"verdict {verdict} != {res['verdict']}")
    if flags != res["flags"]:
        return fail(f"flags {flags} != {res['flags']}")
    stored = res["stats"]["HEADROOM"]
    for a in ARMS:
        if abs(stored["mean_rejection"][a] - gr[a]) > 1e-12:
            return fail(f"stored mean {a}")
    if abs(stored["mean_near_n"] - head["mean_near_n"]) > 1e-12:
        return fail("stored mean_near_n")
    for k, v in pr.items():
        if stored["pairs"][k] != v:
            return fail(f"stored pair {k}")

    print("rows", len(rows), "tasks", len(tids), "scanned", res["scanned"])
    print("mean |N|", round(head["mean_near_n"], 2), "short_nonzero", head["short_nonzero_tasks"])
    print("mean rejection", {a: round(gr[a], 4) for a in ARMS})
    print("pairs", {k: (v["b"], v["c"], f"{v['p']:.3g}") for k, v in pr.items()})
    print("flags", flags, "VERDICT", verdict)
    print("HO62 VERIFIED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
