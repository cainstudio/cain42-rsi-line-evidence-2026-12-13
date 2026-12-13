#!/usr/bin/env python3
"""Build the standalone reproduction kit for the evaluator-repair thread (HO-21..32).

The kit is a directory a stranger can copy to any machine, run one command, and
see every independent verifier pass. It contains:

  root/CAIN42_RSI_HO2x_.../   the published evidence packages (data + seals)
  root/<code paths>           exact source bytes whose hashes the preregs pin
  verifiers/*.py              the twelve zero-CAIN-import verifiers
  verify_all.py               runs all twelve against the kit's own root
  README.md, Dockerfile       instructions and a dependency-free image

Only this thread's twelve studies are included; other concurrent studies that
happen to share the HO numbering are excluded by explicit allowlist.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import shutil
import subprocess
import sys

REPO = pathlib.Path("/root/cain-studio-platform")
KIT = REPO / "CAIN42_EVALUATOR_THREAD_REPRO_KIT_2026-12-12"

STUDIES = [
    "CAIN42_RSI_HO21_EVALUATOR_AUDIT_2026-12-12",
    "CAIN42_RSI_HO22_WITNESS_REPAIR_2026-12-12",
    "CAIN42_RSI_HO23_QUERY_FRONTIER_2026-12-12",
    "CAIN42_RSI_HO24_WITNESS_CONSTRUCTION_2026-12-12",
    "CAIN42_RSI_HO25_UNION_WITNESS_2026-12-12",
    "CAIN42_RSI_HO26_BALANCED_WITNESS_2026-12-12",
    "CAIN42_RSI_HO27_CROSSING_ENDPOINT_2026-12-12",
    "CAIN42_RSI_HO28_INFORMATIVE_CROSSING_2026-12-12",
    "CAIN42_RSI_HO29_CALIBRATED_LOOP_2026-12-12",
    "CAIN42_RSI_HO30_DEPTH4_REAUDIT_2026-12-12",
    "CAIN42_RSI_HO31_CALIBRATION_CURVE_2026-12-12",
    "CAIN42_RSI_HO32_TRUTH_REPAIR_2026-12-12",
]
STATUS = "AGI: NOT ESTABLISHED · RSI: EXPERIMENTAL · LEVEL E: NOT ESTABLISHED"

VERIFY_ALL = '''#!/usr/bin/env python3
"""Run every verifier in this kit against the kit's own evidence root."""
from __future__ import annotations
import os, pathlib, subprocess, sys

kit = pathlib.Path(__file__).resolve().parent
root = kit / "root"
env = dict(os.environ, CAIN_ROOT=str(root))
rows = []
for v in sorted((kit / "verifiers").glob("verify_*.py")):
    try:
        p = subprocess.run([sys.executable, str(v)], env=env, capture_output=True,
                           text=True, timeout=1800)
        out = (p.stdout + p.stderr).strip().splitlines()
        ok = p.returncode == 0 and any("INTEGRITY PASS" in ln for ln in out)
        rows.append((v.name, ok, out[-1] if out else ""))
    except Exception as e:
        rows.append((v.name, False, f"{type(e).__name__}: {e}"))

width = max(len(r[0]) for r in rows) if rows else 10
for name, ok, last in rows:
    print(f"{name:<{width}}  {'PASS' if ok else 'FAIL'}  {last}")
n_ok = sum(1 for r in rows if r[1])
print()
print(f"{n_ok}/{len(rows)} verifiers PASS")
print("KIT", "PASS" if n_ok == len(rows) else "FAIL")
sys.exit(0 if n_ok == len(rows) else 1)
'''

README = f'''# CAIN-42 evaluator-repair thread — reproduction kit

**Status:** {STATUS}

Twelve preregistered studies (HO-21…HO-32) on one question: are the programme's
reported solve rates calibrated, and can the evaluator be repaired? The kit lets
you re-verify every published record without CAIN installed and without network
access.

## What this establishes — and what it does not

It verifies **record integrity and statistical reproducibility** of the twelve
packages: preregistration hashes, code hashes, every recomputed endpoint,
bootstrap CIs, decision rules, and tamper detection.

It does **not** establish scientific truth, and it is **not** an external
replication of the original experiments (no engine is re-run here). External
replications recorded by the programme: **0**.

## Run it

```bash
python3 verify_all.py
```

Expected final line: `KIT PASS` (12/12 verifiers).

Requirements: Python 3.11+ and the `openssl` CLI (for RFC-3161 timestamp checks).
No third-party Python packages.

Docker alternative:

```bash
docker build -t cain-repro-kit .
docker run --rm cain-repro-kit
```

## Layout

```
root/                     evidence packages + exact pinned source bytes
verifiers/                twelve standalone verifiers (zero CAIN imports)
verify_all.py             runs all twelve with CAIN_ROOT=root
MANIFEST.json             sha256 of every file in the kit
SHA256SUMS.txt            flat checksum list
SIGNING_PUBLIC_KEY.pem    Ed25519 key for MANIFEST.json.sig
```

## Headline results you are re-verifying

| Study | Claim |
|---|---|
| HO-21 | hidden split over-reports by 16.7 pp |
| HO-22 | witness search reduces it 11× (gate mis-specified) |
| HO-23 | fixed-pool witnesses plateau at 3 % |
| HO-24 | a new single space does not break the floor |
| HO-25 | union + max-distinct plateaus at 2.1 % |
| HO-26 | balanced meets ≤1 % at k≈5 |
| HO-27 | crossing endpoint; ~2× vs fixed, 8 % balanced-vs-maxdist |
| HO-28 | 1.9× fewer queries on treatable tasks (all gates pass) |
| HO-29 | in-loop 22 pp gap removed; true capability rises |
| HO-30 | published depth-4 claim survives; gap is budget-dependent |
| HO-31 | budget-dependence monotonicity falsified; repair gap-free |
| HO-32 | superset truth: gap rises with budget; repair stays at 0 |

## If you want to run the experiments themselves

That requires the CAIN engine, which is not in this kit. The kit is the evidence
and statistics layer. A live-engine replication must be arranged with the
authors.
'''

DOCKERFILE = '''FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends \\
    openssl ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /kit
COPY . /kit
CMD ["python3", "verify_all.py"]
'''


def main() -> int:
    if KIT.exists():
        shutil.rmtree(KIT)
    (KIT / "root").mkdir(parents=True)
    (KIT / "verifiers").mkdir()

    code_paths = set()
    n_files = 0
    for s in STUDIES:
        src = REPO / s
        if not src.is_dir():
            print("MISSING study dir:", s)
            return 2
        shutil.copytree(src, KIT / "root" / s)
        n_files += sum(1 for _ in src.rglob("*") if _.is_file())
        pres = list(src.glob("*PREREGISTRATION.json"))
        if pres:
            pre = json.loads(pres[0].read_text())
            code_paths |= set(pre.get("code_hashes", {}))
        for v in src.glob("verify*.py"):
            short = s.replace("CAIN42_RSI_", "").replace("_2026-12-12", "").lower()
            shutil.copy2(v, KIT / "verifiers" / f"verify_{short}.py")

    missing = []
    for c in sorted(code_paths):
        dst = KIT / "root" / c
        dst.parent.mkdir(parents=True, exist_ok=True)
        if (REPO / c).exists():
            shutil.copy2(REPO / c, dst)
        else:
            missing.append(c)
    if missing:
        print("MISSING code files:", missing)
        return 2

    (KIT / "verify_all.py").write_text(VERIFY_ALL)
    (KIT / "README.md").write_text(README)
    (KIT / "Dockerfile").write_text(DOCKERFILE)
    (KIT / "verify_all.py").chmod(0o755)

    # manifest over everything except itself / sums / signature / key
    root_excl = {"MANIFEST.json", "MANIFEST.json.sig", "SHA256SUMS.txt", "SIGNING_PUBLIC_KEY.pem"}
    entries = []
    for p in sorted(KIT.rglob("*")):
        if p.is_file() and str(p.relative_to(KIT)) not in root_excl:
            entries.append({"path": str(p.relative_to(KIT)), "bytes": p.stat().st_size,
                            "sha256": hashlib.sha256(p.read_bytes()).hexdigest()})
    root_hex = [e["sha256"] for e in entries]
    level = [hashlib.sha256(b"\x00" + bytes.fromhex(h)).digest() for h in root_hex]
    while len(level) > 1:
        nxt = []
        for i in range(0, len(level), 2):
            nxt.append(hashlib.sha256(b"\x01" + level[i] + level[i + 1]).digest()
                       if i + 1 < len(level) else level[i])
        level = nxt
    merk = level[0].hex() if level else hashlib.sha256(b"").hexdigest()
    (KIT / "SHA256SUMS.txt").write_text(
        "".join(f"{e['sha256']}  {e['path']}\n" for e in entries))
    manifest = {"schema": "cain42.repro_kit_manifest.v1", "status_line": STATUS,
                "file_count": len(entries), "merkle_root": merk, "files": entries}
    (KIT / "MANIFEST.json").write_text(json.dumps(manifest, indent=1) + "\n")

    priv = pathlib.Path("/root/.cain-ho10-ho11-ed25519.pem")
    pub = KIT / "SIGNING_PUBLIC_KEY.pem"
    if not priv.exists():
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(priv)], check=True)
    subprocess.run(["openssl", "pkey", "-in", str(priv), "-pubout", "-out", str(pub)], check=True,
                   capture_output=True)
    subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", str(priv), "-rawin",
                    "-in", str(KIT / "MANIFEST.json"), "-out", str(KIT / "MANIFEST.json.sig")],
                   check=True, capture_output=True)
    print(f"kit built: {len(entries)} files, {len(STUDIES)} studies, "
          f"{len(list((KIT/'verifiers').glob('verify_*.py')))} verifiers, "
          f"{len(code_paths)} pinned code files")
    print("merkle_root", merk)
    return 0


if __name__ == "__main__":
    sys.exit(main())
