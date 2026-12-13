"""RSI-HO-37B — calibration dial at fixed depth 5: does selection strictness
drive the recall defect? (HO-36 found depth does NOT.)

Hold depth = 5. Vary only the selection regime:
  RANDOM  : random 5-op compositions
  CALIB_3 : visible data not fit by the DEPTH-3 catalog  (weak filter)
  CALIB_4 : visible data not fit by the DEPTH-4 catalog  (strong; HO-35 generator)

Measure the P4 and P32 recall-defect rates (40 tasks each, same seeds).

Pre-stated: rate(RANDOM) <= rate(CALIB_3) <= rate(CALIB_4) under P4, and P32
reduces each. Falsifier: not monotone (=> depth x selection interaction).
"""
from __future__ import annotations

import hashlib
import itertools
import json
import pathlib
import random
import sys

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, _PROBES
from cain.ho10_power.depth_closure import build_tasks_from_specs, compose_atom, visible_fit
from cain.ho10_power.phase_ho22_witness_repair import _ground, _probe_pool, _matches
from cain.ho10_power.phase_ho25b_recall_repair import build_catalog, _extend
from cain.ho10_power.phase_ho25c_prevalence import probes_for
from cain.ho10_power.phase_ho33_recall_gated import build_l3

OUT = REPO / "CAIN42_RSI_HO37B_CALIB_DIAL_2026-12-12"
OUT.mkdir(exist_ok=True)
N_SEEDS = 8
N_TASKS = 5
DEPTH = 5


def fresh_seeds():
    base = hashlib.sha256(b"cain42|ho37b|calibdial|2026-12-12").digest()
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(base + i.to_bytes(4, "big")).digest()[:4], "big") % 900000 + 70000000
        if s not in seeds:
            seeds.append(s)
        i += 1
    return seeds


def gen_random(seed, n, tag):
    rng = random.Random(f"rnd|{seed}")
    return [([rng.choice(list(BASE_OPS)) for _ in range(DEPTH)], rng.choice(list(REDUCERS))) for _ in range(n)]


def gen_calib(seed, n, forbid, tag):
    rng = random.Random(f"cal|{seed}|{tag}")
    out, tried = [], 0
    while len(out) < n and tried < 400:
        tried += 1
        names = [rng.choice(list(BASE_OPS)) for _ in range(DEPTH)]
        r = rng.choice(list(REDUCERS))
        # same tag/seed/names/reducer as the final task -> identical visible data
        t = build_tasks_from_specs(seed, [(names, r)], tag)[0]
        if not visible_fit(t, forbid):
            out.append((names, r))
    return out


def dedupe_pairs(pairs):
    seen, out = set(), []
    for x, y in pairs:
        k = tuple(x)
        if k in seen:
            continue
        seen.add(k)
        out.append((x, y))
    return out


def truth_present(cat, red, vis, hid, truth):
    for an, af in cat.items():
        f = lambda xs, _a=af, _r=red: _r(_a(xs))
        if _matches(f, vis) and _matches(f, hid) and _matches(f, truth):
            return True
    return False


def main():
    seeds = fresh_seeds()
    l1, l2p4, l3p4 = build_l3(_PROBES)          # depth-2, depth-3, depth-4
    l4p4 = _extend(l3p4, _PROBES)               # depth-5 P4
    l4p32 = _extend(build_catalog(probes_for(32)), probes_for(32))  # depth-5 P32
    assert len(l4p32) != len(l4p4)
    short = [list(x) for n in (1, 2, 3) for x in itertools.product([-3, 0, 1, 2, 3], repeat=n)]

    regimes = {
        "RANDOM": lambda s, tag: gen_random(s, N_TASKS, tag),
        "CALIB_3": lambda s, tag: gen_calib(s, N_TASKS, l2p4, tag),
        "CALIB_4": lambda s, tag: gen_calib(s, N_TASKS, l3p4, tag),
    }

    result = {
        "schema": "cain42.rsi_ho37b.calibration_dial.v1",
        "status_line": "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED",
        "depth": DEPTH, "seeds": seeds,
        "catalog_sizes": {"P4": len(l4p4), "P32": len(l4p32),
                          "forbid_depth3": len(l2p4), "forbid_depth4": len(l3p4)},
        "regimes": {},
    }
    for rname, gen in regimes.items():
        d4 = d32 = total = 0
        tag = f"ho37b_{rname.lower()}"
        for seed in seeds:
            specs = gen(seed, tag)
            tasks = build_tasks_from_specs(seed, specs, tag)
            for idx, t in enumerate(tasks):
                names, rn = specs[idx]
                red = REDUCERS[rn]
                atom = compose_atom(names)
                tf = lambda xs, _a=atom, _r=red: _r(_a(xs))
                vis = t["train"] + t["adv"] + t["test"]
                hid = t["hidden_eval"]
                union = _probe_pool(random.Random(f"ho37b|p|{seed}|{idx}")) + short
                truth = dedupe_pairs(_ground(random.Random(f"ho37b|g|{seed}|{idx}"), tf)
                                     + [(x, tf(x)) for x in union])
                if not truth_present(l4p4, red, vis, hid, truth):
                    d4 += 1
                if not truth_present(l4p32, red, vis, hid, truth):
                    d32 += 1
                total += 1
        result["regimes"][rname] = {"n_tasks": total,
                                    "defects_P4": d4, "rate_P4": round(d4 / total, 6),
                                    "defects_P32": d32, "rate_P32": round(d32 / total, 6)}

    r = result["regimes"]
    mono = r["RANDOM"]["rate_P4"] <= r["CALIB_3"]["rate_P4"] <= r["CALIB_4"]["rate_P4"]
    p32_reduces = all(r[x]["rate_P32"] <= r[x]["rate_P4"] for x in r)
    result["prediction"] = {"monotone_in_strictness_P4": mono, "P32_reduces_each": p32_reduces}
    result["verdict"] = ("CALIBRATION_DIAL_CONFIRMED" if (mono and p32_reduces)
                         else "CALIBRATION_DIAL_NOT_CONFIRMED")
    (OUT / "CALIB_DIAL_RESULTS.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: result[k] for k in
                      ("catalog_sizes", "regimes", "prediction", "verdict")}, indent=1))


if __name__ == "__main__":
    main()
