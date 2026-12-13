#!/usr/bin/env python3
"""Zero-CAIN-import verifier for RSI-LFS-2 (protected-scoring self-repair).

Recomputes, from raw rows only: arm counts on the protected set P and on the old
truth metric T, all exact paired sign tests, every flag and the verdict; checks the
preregistration sha, the frozen code hashes, the beacon seed order, battery volume
matching (ONLINE == RANDACC at every position, all arms identical on task 0), the
protected-set size, and the exploratory short control.

Exit 0 = VERIFIED, exit 1 = FAILED.
"""
import hashlib
import json
import math
import pathlib
import statistics as st
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"
ARMS = ("BASE", "ONLINE", "RANDACC")
N = 192
GATE = 20


def fail(m):
    print("FAIL:", m)
    print("LFS2 VERIFY FAILED")
    raise SystemExit(1)


def sp(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def pair(tv, ks, a1, a2, col):
    b = sum(1 for k in ks if tv[(k, a2)][col] and not tv[(k, a1)][col])
    c = sum(1 for k in ks if tv[(k, a1)][col] and not tv[(k, a2)][col])
    return {"b": b, "c": c, "p_one_sided": sp(b, c)}


def main():
    pre_b = (HERE / "RSI_LFS2_PREREGISTRATION.json").read_bytes()
    pre = json.loads(pre_b)
    res = json.loads((HERE / "RSI_LFS2_RESULTS.json").read_text())
    if hashlib.sha256(pre_b).hexdigest() != res["prereg_sha256"]:
        fail("prereg sha")
    import subprocess
    v = subprocess.run(["openssl", "ts", "-verify", "-data",
                        str(HERE / "RSI_LFS2_PREREGISTRATION.json"),
                        "-in", str(HERE / "RSI_LFS2_PREREGISTRATION.tsr"),
                        "-CAfile", "/etc/ssl/certs/ca-certificates.crt"],
                       capture_output=True, text=True)
    if "Verification: OK" not in (v.stdout + v.stderr):
        fail("RFC-3161 token")
    print("RFC-3161 prereg token: OK (frozen before execution)")
    if res["status_line"] != STATUS or pre["status_line"] != STATUS:
        fail("status line")
    if list(pre["design"]["arms"]) != list(ARMS):
        fail("arm set")
    if set(pre["hypotheses"]) != {"GATE", "L1", "L2", "L3", "L4", "S1"}:
        fail("hypotheses")
    for rel, want in pre["code_hashes"].items():
        if hashlib.sha256((REPO / rel).read_bytes()).hexdigest() != want:
            fail(f"code hash {rel}")

    seeds = pre["seeds"]
    order = [(s, k) for s in seeds for k in range(6)][:N]
    rows = res["raw_rows"]
    tv = {(r["pos"], r["arm"]): r for r in rows}
    if len(tv) != N * len(ARMS):
        fail(f"row count {len(tv)}")
    for pos in range(N):
        for a in ARMS:
            r = tv[(pos, a)]
            if (r["seed"], r["idx"]) != order[pos]:
                fail("order")
            if r["P_size"] != 60:
                fail("P size")
            if r["accepted"] is False and (r["P_true"] or r["T_true"]):
                fail("true without accept")
            if r["P_wrong"] and not r["accepted"]:
                fail("P_wrong without accept")

    # acceptance structure of the frozen design
    for pos in range(N):
        if tv[(pos, "ONLINE")]["battery_size"] != tv[(pos, "RANDACC")]["battery_size"]:
            fail("volume mismatch ONLINE/RANDACC")
    b0 = tv[(0, "BASE")]["battery_size"]
    for a in ARMS:
        if tv[(0, a)]["battery_size"] != b0:
            fail("task 0 arms must be identical")

    ks = list(range(N))
    wrong = {a: sum(tv[(k, a)]["P_wrong"] for k in ks) for a in ARMS}
    twrong = {a: sum(tv[(k, a)]["T_wrong"] for k in ks) for a in ARMS}
    ptrue = {a: sum(tv[(k, a)]["P_true"] for k in ks) / N for a in ARMS}
    ops = {a: st.fmean(tv[(k, a)]["ops"] for k in ks) for a in ARMS}
    ob = pair(tv, ks, "ONLINE", "BASE", "P_wrong")
    orr = pair(tv, ks, "ONLINE", "RANDACC", "P_wrong")
    tob = pair(tv, ks, "ONLINE", "BASE", "T_wrong")
    rel = 1 - wrong["ONLINE"] / wrong["BASE"]
    trel = 1 - twrong["ONLINE"] / twrong["BASE"]
    ptd = ptrue["ONLINE"] - ptrue["BASE"]
    opsr = ops["ONLINE"] / ops["BASE"]

    s = res["stats"]
    if s["P_wrong"] != wrong or s["T_wrong"] != twrong:
        fail("wrong counts")
    for a in ARMS:
        if abs(s["P_true"][a] - ptrue[a]) > 1e-12:
            fail("P_true")
    for kk, mine in (("online_vs_base", ob), ("online_vs_rand", orr),
                     ("T_online_vs_base", tob)):
        if s[kk] != mine:
            fail(f"pair {kk}")
    for kk, mine in (("rel_reduction", rel), ("T_rel_reduction", trel),
                     ("P_true_diff", ptd), ("ops_ratio", opsr)):
        if abs(s[kk] - mine) > 1e-9:
            fail(kk)

    F = {"GATE": wrong["BASE"] >= GATE,
         "L1": ob["p_one_sided"] < 0.05 and rel >= 0.25,
         "L2": orr["p_one_sided"] < 0.05,
         "L3": ptd >= -0.02,
         "L4": opsr <= 3.0}
    v = ("HEADROOM_FAILED" if not F["GATE"]
         else "PROTECTED_SELF_REPAIR_SUPPORTED" if F["L1"] and F["L3"] and F["L4"]
         else "PROTECTED_SELF_REPAIR_NOT_SUPPORTED")
    if res["flags"] != F or res["verdict"] != v:
        fail(f"flags/verdict {res['flags']} {F} {res['verdict']} {v}")
    if res["external_replications"] != 0:
        fail("external claim")

    print(f"P_wrong {wrong}  (BASE headroom {wrong['BASE']}/{N})")
    print(f"T_wrong {twrong}  -> old-metric reduction {trel:.3f}, protected reduction {rel:.3f}")
    print(f"ONLINE vs BASE   b={ob['b']} c={ob['c']} p={ob['p_one_sided']:.3g}")
    print(f"ONLINE vs RANDACC b={orr['b']} c={orr['c']} p={orr['p_one_sided']:.3g}")
    print(f"T ONLINE vs BASE  b={tob['b']} c={tob['c']} p={tob['p_one_sided']:.3g}")
    print(f"P_true {dict((k, round(v, 4)) for k, v in ptrue.items())}  diff {ptd:+.4f}")
    print(f"ops ratio {opsr:.4f}")

    # exploratory short control
    ex = json.loads((HERE / "RSI_LFS2_EXPLORATORY_SHORT_CONTROL.json").read_text())
    exrows = {r["pos"]: r for r in ex["raw_rows"]}
    if len(exrows) != N:
        fail("exploratory row count")
    if ex["label"] != "EXPLORATORY_POST_HOC_NOT_PREREGISTERED":
        fail("exploratory label")
    for pos in range(N):
        if exrows[pos]["battery_size"] != tv[(pos, "ONLINE")]["battery_size"]:
            fail("exploratory volume match")
        if (exrows[pos]["seed"], exrows[pos]["idx"]) != order[pos]:
            fail("exploratory order")
    swrong = sum(exrows[k]["P_wrong"] for k in range(N))
    if ex["P_wrong"]["RANDACC_SHORT"] != swrong:
        fail("exploratory count")
    allr = dict(tv)
    allr.update({(r["pos"], "RANDACC_SHORT"): r for r in ex["raw_rows"]})
    os_ = pair(allr, ks, "ONLINE", "RANDACC_SHORT", "P_wrong")
    if ex["online_vs_short"] != os_:
        fail("exploratory pair")
    if ex["P_wrong"]["BASE"] != wrong["BASE"] or ex["P_wrong"]["ONLINE"] != wrong["ONLINE"]:
        fail("exploratory parent counts")

    print(f"EXPLORATORY RANDACC_SHORT P_wrong {swrong}  ONLINE vs SHORT b={os_['b']} "
          f"c={os_['c']} p={os_['p_one_sided']:.3g}  volume matched exactly")
    print("flags", F, "verdict", v)
    print("LFS2 VERIFIED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
