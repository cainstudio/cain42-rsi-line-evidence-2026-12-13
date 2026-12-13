#!/usr/bin/env python3
"""Zero-CAIN-import verifier for RSI-SEQ-2 (sequential pruning on family C).

Recomputes every count, rejection mean, select-ops mean, exact paired sign test, flag and
the frozen verdict from raw rows; checks the prereg sha, RFC-3161 token, code hashes, task
count, arm set and the SEQ_CTRL cost identity.

Exit 0 = VERIFIED, exit 1 = FAILED.
"""
import hashlib
import json
import math
import pathlib
import statistics as st
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
ARMS = ("SHORT", "MID", "LONG", "RAND", "DSB", "DSBM", "SEQ8", "SEQ16", "SEQ_CTRL")
N_TASKS = 480


def fail(m):
    print("FAIL:", m)
    print("SEQ2 VERIFY FAILED")
    raise SystemExit(1)


def sp(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def pair(tv, ks, a1, a2):
    b = sum(1 for k in ks if tv[(k, a2)]["wrong_accept_replay"] and not tv[(k, a1)]["wrong_accept_replay"])
    c = sum(1 for k in ks if tv[(k, a1)]["wrong_accept_replay"] and not tv[(k, a2)]["wrong_accept_replay"])
    return {"b": b, "c": c, "p_one_sided": sp(b, c)}


def main():
    pre_b = (HERE / "RSI_SEQ2_PREREGISTRATION.json").read_bytes()
    pre = json.loads(pre_b)
    res = json.loads((HERE / "RSI_SEQ2_RESULTS.json").read_text())
    if hashlib.sha256(pre_b).hexdigest() != res["prereg_sha256"]:
        fail("prereg sha")
    v = subprocess.run(["openssl", "ts", "-verify", "-data",
                        str(HERE / "RSI_SEQ2_PREREGISTRATION.json"),
                        "-in", str(HERE / "RSI_SEQ2_PREREGISTRATION.tsr"),
                        "-CAfile", "/etc/ssl/certs/ca-certificates.crt"],
                       capture_output=True, text=True)
    if "Verification: OK" not in (v.stdout + v.stderr):
        fail("RFC-3161 token")
    if res["status_line"] != STATUS or pre["status_line"] != STATUS:
        fail("status")
    if tuple(pre["arms"]) != ARMS:
        fail("arm set")
    for rel, want in pre["code_hashes"].items():
        if hashlib.sha256((REPO / rel).read_bytes()).hexdigest() != want:
            fail("code hash " + rel)

    rows = res["raw_rows"]
    tv = {(r["task_id"], r["arm"]): r for r in rows}
    ks = sorted({r["task_id"] for r in rows})
    if len(ks) != N_TASKS or len(tv) != N_TASKS * len(ARMS):
        fail(f"rows {len(ks)}/{len(tv)}")
    for r in rows:
        if r["arm"] not in ARMS:
            fail("unknown arm")
        if r["battery_size"] != (8 if r["arm"] == "SEQ8" else 16):
            fail("battery size")
        if not (0 <= r["rejection_rate"] <= 1):
            fail("rejection range")
    for k in ks:
        if tv[(k, "SEQ_CTRL")]["select_ops"] != tv[(k, "SEQ16")]["select_ops"]:
            fail("SEQ_CTRL not cost-matched")

    wrong = {a: sum(tv[(k, a)]["wrong_accept_replay"] for k in ks) for a in ARMS}
    rej = {a: st.fmean(tv[(k, a)]["rejection_rate"] for k in ks) for a in ARMS}
    ops = {a: st.fmean(tv[(k, a)]["select_ops"] for k in ks) for a in ARMS}
    near = st.fmean(tv[(k, "MID")]["near_n"] for k in ks)
    q1 = pair(tv, ks, "SEQ16", "DSB")
    q3 = pair(tv, ks, "SEQ16", "SEQ_CTRL")
    q4 = pair(tv, ks, "SEQ8", "DSB")
    cost = ops["SEQ16"] / ops["DSB"]

    s = res["stats"]
    if s["wrong"] != wrong or s["mean_near"] != near:
        fail("counts")
    for a in ARMS:
        if abs(s["rejection"][a] - rej[a]) > 1e-6:
            fail("rejection " + a)
        if abs(s["select_ops"][a] - ops[a]) > 0.05:
            fail("select_ops " + a)
    for kk, mine in (("Q1", q1), ("Q3", q3), ("Q4", q4)):
        if s[kk] != mine:
            fail("pair " + kk)
    if abs(s["rej_SEQ_minus_MID"] - (rej["SEQ16"] - rej["MID"])) > 1e-6:
        fail("Q2 delta")
    if abs(s["cost_x_seq_vs_dsb"] - cost) > 1e-4:
        fail("cost ratio")

    F = {"GATE": len(ks) >= N_TASKS and near >= 40,
         "Q1": q1["p_one_sided"] < 0.05 and wrong["SEQ16"] < wrong["DSB"],
         "Q2": rej["SEQ16"] >= rej["MID"] - 0.05,
         "Q3": q3["p_one_sided"] < 0.05 and wrong["SEQ16"] < wrong["SEQ_CTRL"],
         "Q4": q4["p_one_sided"] < 0.05 and wrong["SEQ8"] < wrong["DSB"]}
    vd = ("GATE_FAILED" if not F["GATE"]
          else "SEQUENTIAL_FAMILY_C_SUPPORTED" if F["Q1"] and F["Q2"] and F["Q3"]
          else "SEQUENTIAL_FAMILY_C_NOT_SUPPORTED")
    if res["verdict"] != vd:
        fail(f"verdict {res['verdict']} vs {vd}")
    for kk in ("GATE", "Q1", "Q2", "Q3", "Q4"):
        if res["flags"][kk] != F[kk]:
            fail("flag " + kk)
    if res["external_replications"] != 0:
        fail("external claim")

    print(f"tasks {len(ks)}  mean |N| {near:.1f}")
    print(f"wrong {wrong}")
    print(f"rejection " + ", ".join(f"{a}={rej[a]:.3f}" for a in ARMS))
    print(f"Q1 SEQ16 vs DSB  b={q1['b']} c={q1['c']} p={q1['p_one_sided']:.3g}")
    print(f"Q3 SEQ16 vs CTRL b={q3['b']} c={q3['c']} p={q3['p_one_sided']:.3g}")
    print(f"Q4 SEQ8 vs DSB   b={q4['b']} c={q4['c']} p={q4['p_one_sided']:.3g}")
    print(f"Q2 rejection SEQ16 {rej['SEQ16']:.4f} vs MID {rej['MID']:.4f} "
          f"(delta {rej['SEQ16']-rej['MID']:+.4f}, bar -0.05)")
    print(f"select_ops SEQ16 {ops['SEQ16']:.1f} / DSB {ops['DSB']:.1f} = {cost:.3f}x")
    print("flags", F, "verdict", vd)
    print("SEQ2 VERIFIED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
