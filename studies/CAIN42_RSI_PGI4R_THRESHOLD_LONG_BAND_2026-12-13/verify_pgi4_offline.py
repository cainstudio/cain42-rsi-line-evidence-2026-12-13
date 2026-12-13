#!/usr/bin/env python3
"""Zero-CAIN-import verifier for RSI-PGI-4 (long-band induction).

Recomputes every mean, sign test, Holm adjustment, flag and verdict from the raw rows;
re-derives the harvest bands and prior means from the harvest records; checks row
coverage, battery sizes, composition, the induced-prior position, and the fact that the
declared flags are the ones implied by the measurements. Exit 0 = VERIFIED.

It does not re-run the generator (that would import CAIN); it verifies the recorded
evidence and every statistic derived from it.
"""
import hashlib
import json
import math
import pathlib
import statistics as st
import sys

HERE = pathlib.Path(__file__).resolve().parent
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
ARMS = ("SHORT", "MID", "LONG", "RAND", "LEN", "LEN16", "TRUTHRAND", "IMPORT_C", "ORACLE")
K = 16


def fail(m):
    print("FAIL:", m)
    print("PGI4 VERIFY FAILED")
    return 1


def sp(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def holm(ps):
    order = sorted(ps, key=lambda k: ps[k])
    out, m, prev = {}, len(ps), 0.0
    for i, k in enumerate(order):
        adj = min(1.0, max(prev, ps[k] * (m - i)))
        out[k] = adj
        prev = adj
    return out


def main():
    res = json.loads((HERE / "RSI_PGI4_RESULTS.json").read_text())
    pb = (HERE / "RSI_PGI4_PREREGISTRATION.json").read_bytes()
    pre = json.loads(pb)
    if hashlib.sha256(pb).hexdigest() != res["prereg_sha256"]:
        return fail("prereg sha")
    if res["status_line"] != STATUS or pre["status_line"] != STATUS:
        return fail("status")
    if pre["study_id"] != "RSI-PGI-4-LONG-BAND":
        return fail("study id")

    rows = res["raw_rows"]
    if len(rows) != res["stats"]["n_test"] * len(ARMS):
        return fail("row count")
    by = {}
    for r in rows:
        by.setdefault(r["task_id"], {})[r["arm"]] = r
    if len(by) != res["stats"]["n_test"]:
        return fail("task count")

    # per-row structural checks
    for t, v in by.items():
        if set(v) != set(ARMS):
            return fail("arm set")
        n = v["LEN"]["near_n"]
        if n != v["MID"]["near_n"] or n != v["RAND"]["near_n"]:
            return fail("near_n disagreement")
        if n < 8:
            return fail("near_n floor")
        for a in ARMS:
            x = v[a]
            if abs(x["n_rejected"] - x["rejection_rate"] * n) > 1e-9:
                return fail("rate identity")
            if x["bat_short"] + x["bat_mid"] + x["bat_long"] != len(x["battery"]):
                return fail("battery size")
            if a in ("SHORT", "MID", "LONG", "RAND", "LEN", "LEN16", "TRUTHRAND", "IMPORT_C") \
                    and len(x["battery"]) != K:
                return fail(f"battery size {a}")
        if v["SHORT"]["bat_short"] != K or v["MID"]["bat_mid"] != K or v["LONG"]["bat_long"] != K:
            return fail("fixed band composition")
        if v["LEN"]["mean_len"] < v["MID"]["mean_len"]:
            return fail("LEN not longer than MID")

    # statistics
    mean = {a: st.fmean(v[a]["rejection_rate"] for v in by.values()) for a in ARMS}
    mean_len = {a: st.fmean(v[a]["mean_len"] for v in by.values()) for a in ARMS}

    def pair(a1, a2):
        b = sum(1 for v in by.values() if v[a1]["rejection_rate"] > v[a2]["rejection_rate"])
        c = sum(1 for v in by.values() if v[a1]["rejection_rate"] < v[a2]["rejection_rate"])
        return {"b": b, "c": c, "p": sp(b, c)}

    pairs = {"LEN_vs_RAND": pair("LEN", "RAND"), "LEN_vs_MID": pair("LEN", "MID"),
             "LEN_vs_LONG": pair("LEN", "LONG"), "LEN_vs_IMPORT": pair("LEN", "IMPORT_C"),
             "LEN_vs_TRUTH": pair("LEN", "TRUTHRAND"), "MID_vs_RAND": pair("MID", "RAND")}
    hp = holm({k: pairs[k]["p"] for k in ("LEN_vs_RAND", "LEN_vs_MID", "LEN_vs_IMPORT",
                                          "LEN_vs_TRUTH")})
    recs = res["harvest_records"]
    cex = [x for r in recs for x in r["cex_lengths"]]
    n_wrong = sum(1 for r in recs if r["wrong"])
    bands = {"n": len(cex),
             "short": sum(1 for x in cex if x <= 3) / len(cex) if cex else 0.0,
             "mid": sum(1 for x in cex if 4 <= x <= 9) / len(cex) if cex else 0.0,
             "long": sum(1 for x in cex if x >= 40) / len(cex) if cex else 0.0}
    mean_n = st.fmean(v["LEN"]["near_n"] for v in by.values())
    flags = {
        "GATE": (len(by) >= 180 and mean_n >= 12 and n_wrong >= 20 and len(cex) >= 50
                 and bands["long"] >= 0.80),
        "H1": hp["LEN_vs_RAND"] < 0.05,
        "H2": hp["LEN_vs_MID"] < 0.05 and mean["LEN"] > mean["MID"],
        "H3": mean_len["LEN"] >= 32.0,
        "H4": mean["LEN"] >= mean["LONG"] - 0.05,
        "H5": hp["LEN_vs_IMPORT"] < 0.05,
        "H6": hp["LEN_vs_TRUTH"] < 0.05,
    }
    if not flags["GATE"]:
        verdict = "GATE_FAILED"
    elif flags["H2"] and flags["H3"] and flags["H4"] and flags["H5"]:
        verdict = "LONG_BAND_INDUCED"
    elif flags["H3"] and flags["H5"]:
        verdict = "PARTIAL"
    else:
        verdict = "NOT_SUPPORTED"

    if flags != res["flags"]:
        return fail(f"flags {flags} != {res['flags']}")
    if verdict != res["verdict"]:
        return fail(f"verdict {verdict} != {res['verdict']}")
    s = res["stats"]
    for a in ARMS:
        if abs(s["mean_rejection"][a] - mean[a]) > 1e-12:
            return fail(f"stored rejection {a}")
        if abs(s["mean_probe_len"][a] - mean_len[a]) > 1e-12:
            return fail(f"stored length {a}")
    for k, v in pairs.items():
        if s["pairs"][k] != v:
            return fail(f"stored pair {k}")
    if abs(s["harvest"]["prior_mean_len"] - st.fmean(res["priors"]["LEN"])) > 1e-9:
        return fail("prior mean")
    if abs(s["harvest"]["import_mean_len"] - st.fmean(res["priors"]["IMPORT_C"])) > 1e-9:
        return fail("import mean")

    print("tasks", len(by), "mean |N|", round(mean_n, 2), "rows", len(rows))
    print("harvest: wrong", n_wrong, "cex", len(cex), "bands", {k: round(v, 3) for k, v in bands.items()})
    print("prior mean len", round(st.fmean(res["priors"]["LEN"]), 2),
          "imported", round(st.fmean(res["priors"]["IMPORT_C"]), 2))
    print("rejection", {a: round(mean[a], 4) for a in ARMS})
    print("mean probe len", {a: round(mean_len[a], 1) for a in ARMS})
    print("pairs", {k: (v["b"], v["c"], f"{v['p']:.3g}") for k, v in pairs.items()})
    print("flags", flags, "VERDICT", verdict)
    print("PGI4 VERIFIED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
