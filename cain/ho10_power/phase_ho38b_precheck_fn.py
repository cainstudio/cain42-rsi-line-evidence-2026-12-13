"""RSI-HO-38B — practical precheck: how many truth-probes to catch a recall defect?

The generator-side truth-fit precheck asks "is the true function represented in the
solver catalog?" on a finite validation set V, not the full ground set G. A defect
is MISSED if some catalog atom matches the truth on V but diverges later.

Efficient formulation: for each task, scan a fixed ground order G and record each
atom's first-mismatch index. A defect is detected once |V| exceeds the largest
first-mismatch (all atoms shown to diverge). So detection_len = M+1 where
M = max_atoms(first_mismatch). Report FN(|V|) over defective tasks.

Depth-4 calibrated family (forbid depth-3), production P4 catalog, 24 seeds x 6.

Pre-stated: FN falls with |V|; report the |V| needed for >=95% detection.
Falsifier: even |V|=256 misses >=5% of defects -> precheck unreliable, need P32/oracle.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import random
import sys

REPO = pathlib.Path("/root/cain-studio-platform")
sys.path.insert(0, str(REPO))

from cain.meta_evo_v9.atom_dsl import BASE_OPS, REDUCERS, _PROBES
from cain.ho10_power.depth_closure import build_tasks_from_specs, compose_atom, visible_fit
from cain.ho10_power.phase_ho33_recall_gated import build_l3

OUT = REPO / "CAIN42_RSI_HO38B_PRECHECK_FN_2026-12-12"
OUT.mkdir(exist_ok=True)
N_SEEDS = 24
N_TASKS = 6
G_SIZE = 256
V_SIZES = [1, 2, 4, 8, 16, 32, 64, 128, 256]


def fresh_seeds():
    base = hashlib.sha256(b"cain42|ho38b|precheckfn|2026-12-12").digest()
    seeds, i = [], 0
    while len(seeds) < N_SEEDS:
        s = int.from_bytes(hashlib.sha256(base + i.to_bytes(4, "big")).digest()[:4], "big") % 900000 + 80000000
        if s not in seeds:
            seeds.append(s)
        i += 1
    return seeds


def gen_calib4(seed, n, forbid, tag):
    rng = random.Random(f"cal4b|{seed}|{tag}")
    out, tried = [], 0
    while len(out) < n and tried < 600:
        tried += 1
        names = [rng.choice(list(BASE_OPS)) for _ in range(4)]
        r = rng.choice(list(REDUCERS))
        t = build_tasks_from_specs(seed, [(names, r)], tag)[0]
        if not visible_fit(t, forbid):
            out.append((names, r))
    return out


def big_ground(rng):
    POOL = [2, 3, 5, 7, 11, 13, -3, -5, -7, 0, 1, 4, 6, 9, 15, -2, 8, -4]
    xs = [[rng.choice(POOL) for _ in range(rng.randint(5, 40))] for _ in range(G_SIZE - 24)]
    xs += [[rng.randint(-10**6, 10**6) for _ in range(rng.randint(5, 20))] for _ in range(16)]
    xs += [[7] * 12, [0] * 12, [-3] * 12, [1, -1] * 8, [2, 3, 5, 7, 11, 13],
           [-5, 5, -5, 5], [10**6, -10**6] * 4, [0] * 20]
    return xs[:G_SIZE]


def main():
    seeds = fresh_seeds()
    l1, l2, l3 = build_l3(_PROBES)  # depth-2/3/4 ; l3 = production depth-4 P4 solver
    cat = list(l3.items())

    per_task = []
    for seed in seeds:
        specs = gen_calib4(seed, N_TASKS, l2, "ho38b")
        tasks = build_tasks_from_specs(seed, specs, "ho38b")
        for idx, t in enumerate(tasks):
            names, rn = specs[idx]
            red = REDUCERS[rn]
            atom = compose_atom(names)
            tf = lambda xs, _a=atom, _r=red: _r(_a(xs))
            G = big_ground(random.Random(f"ho38b|G|{seed}|{idx}"))
            tG = []
            for x in G:
                try:
                    tG.append(tf(x))
                except Exception:
                    tG.append(("ERR",))
            max_fm = -1
            any_all = False
            for an, af in cat:
                fm = None
                for j, x in enumerate(G):
                    try:
                        v = red(af(x))
                    except Exception:
                        v = ("ERR",)
                    if v != tG[j]:
                        fm = j
                        break
                if fm is None:
                    any_all = True
                    break
                if fm > max_fm:
                    max_fm = fm
            defect = not any_all
            per_task.append({"defect": defect, "detection_len": (max_fm + 1) if defect else None})

    defective = [p["detection_len"] for p in per_task if p["defect"]]
    n = len(per_task)
    nd = len(defective)
    fn = {}
    for m in V_SIZES:
        missed = sum(1 for d in defective if d > m)
        fn[m] = round(missed / nd, 6) if nd else None
    # minimal |V| with FN <= 5%
    minv = None
    for m in V_SIZES:
        if fn[m] is not None and fn[m] <= 0.05:
            minv = m
            break
    defective_sorted = sorted(defective)
    p95 = defective_sorted[max(0, int(0.95 * (nd - 1)))] if nd else None

    result = {
        "schema": "cain42.rsi_ho38b.precheck_fn.v1",
        "status_line": "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED",
        "n_tasks": n, "n_defective": nd, "defect_rate": round(nd / n, 6),
        "catalog_size_P4": len(l3), "G_size": G_SIZE,
        "fn_by_Vsize": fn,
        "min_V_for_FN_le_5pct": minv,
        "detection_len_p95": p95,
        "detection_len_max": max(defective) if defective else None,
        "detection_len_median": (sorted(defective)[nd // 2] if nd else None),
    }
    result["verdict"] = ("PRECHECK_VIABLE" if (minv is not None and minv <= G_SIZE) else "PRECHECK_UNRELIABLE")
    (OUT / "PRECHECK_FN_RESULTS.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
