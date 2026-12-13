#!/usr/bin/env python3
"""Zero-CAIN-import verifier for RSI-SEQ-3 (replay-vs-search validation).

Recomputes replay and search wrong counts, exact agreement rates, the V3/V4 pairs,
flags and verdict from raw rows; checks prereg sha, RFC-3161 token, code hashes,
task/arm counts and battery sizes.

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
ARMS = ("SHORT", "MID", "RAND", "DSB", "SEQ16")
N = 96


def fail(m):
    print("FAIL:", m)
    print("SEQ3 VERIFY FAILED")
    raise SystemExit(1)


def sp(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def main():
    pre_b = (HERE / "RSI_SEQ3_PREREGISTRATION.json").read_bytes()
    pre = json.loads(pre_b)
    res = json.loads((HERE / "RSI_SEQ3_RESULTS.json").read_text())
    if hashlib.sha256(pre_b).hexdigest() != res["prereg_sha256"]:
        fail("prereg sha")
    v = subprocess.run(["openssl", "ts", "-verify", "-data",
                        str(HERE / "RSI_SEQ3_PREREGISTRATION.json"),
                        "-in", str(HERE / "RSI_SEQ3_PREREGISTRATION.tsr"),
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
    if len(ks) != N or len(tv) != N * len(ARMS):
        fail(f"rows {len(ks)}/{len(tv)}")
    for r in rows:
        if r["arm"] not in ARMS:
            fail("arm")
        if r["battery_size"] != 16:
            fail("battery size")
        if r["search_ops"] <= 0:
            fail("search ops")
        if r["replay_wrong"] not in (0, 1) or r["search_wrong"] not in (0, 1):
            fail("wrong flag")

    wr = {a: sum(tv[(k, a)]["replay_wrong"] for k in ks) for a in ARMS}
    ws = {a: sum(tv[(k, a)]["search_wrong"] for k in ks) for a in ARMS}
    ap = st.fmean(r["agree_pid"] for r in rows)
    aw = st.fmean(r["agree_wrong"] for r in rows)

    def pair(a1, a2):
        b = sum(1 for k in ks if tv[(k, a2)]["search_wrong"] and not tv[(k, a1)]["search_wrong"])
        c = sum(1 for k in ks if tv[(k, a1)]["search_wrong"] and not tv[(k, a2)]["search_wrong"])
        return {"b": b, "c": c, "p_one_sided": sp(b, c)}
    v3, v4 = pair("SEQ16", "MID"), pair("SEQ16", "DSB")
    s = res["stats"]
    if s["wrong_replay"] != wr or s["wrong_search"] != ws:
        fail("counts")
    if abs(s["agree_pid"] - ap) > 1e-9 or abs(s["agree_wrong"] - aw) > 1e-9:
        fail("agreement")
    if s["V3"] != v3 or s["V4"] != v4:
        fail("pairs")

    F = {"V1": ap >= 0.95, "V2": aw >= 0.95,
         "V3": ws["SEQ16"] < ws["MID"], "V4": ws["SEQ16"] < ws["DSB"]}
    vd = "REPLAY_VALIDATED" if F["V1"] and F["V2"] else "REPLAY_INVALID"
    if res["flags"] != F or res["verdict"] != vd:
        fail("flags/verdict")
    if res["external_replications"] != 0:
        fail("external claim")

    print(f"tasks {len(ks)}")
    print(f"replay wrong {wr}")
    print(f"search wrong {ws}")
    print(f"agreement accepted-program {ap:.6f}  wrong-status {aw:.6f}")
    print(f"V3 SEQ16 vs MID b={v3['b']} c={v3['c']} p={v3['p_one_sided']:.3g}")
    print(f"V4 SEQ16 vs DSB b={v4['b']} c={v4['c']} p={v4['p_one_sided']:.3g}")
    print("flags", F, "verdict", vd)
    print("SEQ3 VERIFIED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
