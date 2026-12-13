"""EXPLORATORY (post-hoc, not preregistered) short-input control for RSI-LFS-2.

The frozen LFS-2 RANDACC control is volume-matched but long-input. HO-58 showed
that on family A such a control cannot separate "counterexample content" from
"short inputs". This script adds the missing control on the SAME task order and
the SAME search RNG as the frozen run:

  RANDACC_SHORT : pool(task) + random distinct family-B short inputs, topped up
                  to exactly ONLINE's battery size at every position.

Scored on the same protected set P. Everything here is labelled EXPLORATORY;
it is not part of the preregistered confirmatory analysis.
"""
from __future__ import annotations

import json
import pathlib
import random
import sys

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.ho10_power import phase_ho55_fresh_transfer as h55  # noqa: E402
from cain.ho10_power import phase_lfs2_protected_selfrepair as m  # noqa: E402

OUT = m.OUT
RES = json.loads((OUT / "RSI_LFS2_RESULTS.json").read_text())
SHORT = [list(x) for x in h55.FAM["B"]["short"]()]


def sign_p(b, c):
    import math
    n = b + c
    return 1.0 if n == 0 else sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def main():
    tv = {(r["pos"], r["arm"]): r for r in RES["raw_rows"]}
    cat = h55.FAM["B"]["cat"]()
    rng = random.Random("lfs2|randacc_short")
    chosen, seen = [], set()
    rows = []
    for pos in range(m.N_TASKS):
        base = tv[(pos, "BASE")]
        seed, idx = base["seed"], base["idx"]
        target_extra = tv[(pos, "ONLINE")]["battery_size"] - base["battery_size"]
        while len(chosen) < target_extra:
            x = rng.choice(SHORT)
            t = tuple(x)
            if t not in seen:
                seen.add(t)
                chosen.append(list(x))
        task, true_fn, pool, truth = h55._ctx("B", seed, idx)
        P = m.protected(seed, idx, true_fn, pool, truth)
        battery = list(pool) + chosen[:target_extra]
        res, ev = m.run_arm(pool, battery, task, true_fn, seed, idx, cat, "RANDACC_SHORT")
        acc = bool(res["solved"])
        pviol = m.fails(res["fn"], P) if acc and res["fn"] is not None else []
        rows.append({"pos": pos, "seed": seed, "idx": idx, "arm": "RANDACC_SHORT",
                     "accepted": acc, "P_wrong": bool(acc and pviol),
                     "P_true": bool(acc and not pviol),
                     "ops": res["total_ops"] + getattr(ev, "probe_checks", 0),
                     "battery_size": len(battery)})
        if pos % 48 == 47:
            print("pos", pos, "done", flush=True)

    ks = list(range(m.N_TASKS))
    allr = dict(tv)
    allr.update({(r["pos"], "RANDACC_SHORT"): r for r in rows})

    def pair(a1, a2):
        b = sum(1 for k in ks if allr[(k, a2)]["P_wrong"] and not allr[(k, a1)]["P_wrong"])
        c = sum(1 for k in ks if allr[(k, a1)]["P_wrong"] and not allr[(k, a2)]["P_wrong"])
        return {"b": b, "c": c, "p_one_sided": sign_p(b, c)}
    wrong = {a: sum(allr[(k, a)]["P_wrong"] for k in ks)
             for a in ("BASE", "ONLINE", "RANDACC", "RANDACC_SHORT")}
    ptrue = {a: sum(allr[(k, a)]["P_true"] for k in ks) / len(ks)
             for a in ("BASE", "ONLINE", "RANDACC", "RANDACC_SHORT")}
    sizes_ok = all(allr[(k, "RANDACC_SHORT")]["battery_size"]
                   == allr[(k, "ONLINE")]["battery_size"] for k in ks)
    out = {"schema": "cain42.rsi_lfs2.exploratory_short_control.v1",
           "organization": "FIRME AI CORPORATION",
           "status_line": m.STATUS,
           "label": "EXPLORATORY_POST_HOC_NOT_PREREGISTERED",
           "parent_prereg_sha256": RES["prereg_sha256"],
           "question": "Is ONLINE's protected-scoring advantage over a volume-matched "
                       "long-input control still present against a volume-matched SHORT-input "
                       "control?",
           "volume_matched_exactly": sizes_ok,
           "P_wrong": wrong, "P_true": ptrue,
           "online_vs_short": pair("ONLINE", "RANDACC_SHORT"),
           "short_vs_base": pair("RANDACC_SHORT", "BASE"),
           "short_vs_rand": pair("RANDACC_SHORT", "RANDACC"),
           "ops": {"RANDACC_SHORT": sum(r["ops"] for r in rows) / len(rows)},
           "external_replications": 0, "raw_rows": rows}
    (OUT / "RSI_LFS2_EXPLORATORY_SHORT_CONTROL.json").write_text(json.dumps(out, indent=1) + "\n")
    print("\nEXPLORATORY: volume matched exactly:", sizes_ok)
    print("P_wrong", wrong)
    print("P_true", {k: round(v, 3) for k, v in ptrue.items()})
    print("ONLINE vs SHORT", out["online_vs_short"])
    print("SHORT vs BASE  ", out["short_vs_base"])


if __name__ == "__main__":
    main()
