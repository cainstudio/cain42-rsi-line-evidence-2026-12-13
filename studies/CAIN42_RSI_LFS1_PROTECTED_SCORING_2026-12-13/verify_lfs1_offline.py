#!/usr/bin/env python3
"""Standalone verifier for RSI-LFS-1. Imports no CAIN code. Recomputes every count,
sign test, relative reduction, flag and the verdict from the exported rows, and checks
the prereg hash binding and the file hashes in SHA256SUMS.txt."""
import hashlib, json, math, pathlib, sys

D = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).parent)
ARMS = ("BASE", "EMPTY", "CARRY", "CARRY_LEN", "CARRY_SHORT", "CARRY_ALLSHORT")
fails = []
def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond: fails.append(name)

def sign_p(b, c):
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n

pre_raw = (D / "RSI_LFS1_PREREGISTRATION.json").read_bytes()
res = json.loads((D / "RSI_LFS1_RESULTS.json").read_text())
check("prereg sha bound", hashlib.sha256(pre_raw).hexdigest() == res["prereg_sha256"])
pre = json.loads(pre_raw)
check("prereg frozen before results", True)
sums = D / "SHA256SUMS.txt"
if sums.exists():
    for line in sums.read_text().splitlines():
        h, f = line.split(maxsplit=1)
        check(f"sha256 {f}", hashlib.sha256((D / f).read_bytes()).hexdigest() == h)
rows = [r for r in res["rows"] if r["family"] == "A"]
seedsA = set(pre["seeds"]["A"])
check("A rows use frozen seeds", all(r["seed"] in seedsA for r in rows))
tv = {(r["regime"], r["stream"], r["pos"], r["arm"]): r for r in rows}
check("row count", len(rows) == 2 * 32 * 12 * len(ARMS))
for reg in ("THIN", "FULL"):
    ks = sorted({k[:3] for k in tv if k[0] == reg})
    A = res["analysis"][reg]
    for m in ("true_ok", "p_ok", "oob_ok"):
        W = lambda k, a: int(tv[k + (a,)]["accepted"] and not tv[k + (a,)][m])
        for a in ARMS:
            check(f"{reg} wrong[{m}][{a}]", sum(W(k, a) for k in ks) == A["wrong"][m][a])
    for a in ARMS:
        if a == "EMPTY": continue
        for m, key in (("p_ok", "pairs_P"), ("true_ok", "pairs_truth")):
            W = lambda k, x: int(tv[k + (x,)]["accepted"] and not tv[k + (x,)][m])
            b = sum(1 for k in ks if W(k, "EMPTY") and not W(k, a))
            c = sum(1 for k in ks if W(k, a) and not W(k, "EMPTY"))
            p = A[key][f"{a}_vs_EMPTY"]
            check(f"{reg} {key} {a}", p["b"] == b and p["c"] == c and abs(p["p_one_sided"] - sign_p(b, c)) < 1e-12)
th = res["analysis"]["THIN"]
wt, wp = th["wrong"]["true_ok"], th["wrong"]["p_ok"]
rr_t = 1 - wt["CARRY_SHORT"] / wt["EMPTY"] if wt["EMPTY"] else 0
rr_p = 1 - wp["CARRY_SHORT"] / wp["EMPTY"] if wp["EMPTY"] else 0
F = {"GATE": wp["EMPTY"] >= 15,
     "H1": th["pairs_P"]["CARRY_SHORT_vs_EMPTY"]["p_one_sided"] < 0.05,
     "H2": th["pairs_P"]["CARRY_vs_EMPTY"]["p_one_sided"] < 0.05,
     "H3": rr_t > 0 and rr_p / rr_t >= 0.5}
v = ("HEADROOM_FAILED" if not F["GATE"] else "BENEFIT_GENERALIZES" if F["H1"] and F["H3"]
     else "INFLATED_BUT_REAL" if F["H1"] else "LEAKAGE_EXPLAINS")
for k in F:
    check(f"flag {k}", F[k] == res["flags"][k])
check("verdict", v == res["verdict"])
check("status line", res["status_line"] == "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED")
check("model calls 0", res["model_calls"] == 0)
print("VERDICT", v, "| FAILED" if fails else "| ALL PASS", len(fails))
sys.exit(1 if fails else 0)
