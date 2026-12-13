#!/usr/bin/env python3
"""Run every bundled study verifier in place and report PASS/FAIL.

Requires the full bundle (raw results present in each study directory).
"""
import pathlib, subprocess, sys
HERE = pathlib.Path(__file__).resolve().parent
ok = fail = 0
for d in sorted((HERE / "studies").iterdir()):
    if not d.is_dir() or d.name == "cain":
        continue
    vers = sorted(d.glob("verify_*.py"))
    if not vers:
        print("SKIP (no verifier)", d.name); continue
    r = subprocess.run([sys.executable, str(vers[0])], cwd=d, capture_output=True, text=True)
    good = r.returncode == 0 and ("VERIFIED" in r.stdout or "PASS" in r.stdout)
    print(("PASS " if good else "FAIL ") + d.name)
    if good: ok += 1
    else:
        fail += 1
        print((r.stdout + r.stderr).strip().splitlines()[-1][:200])
print(f"{ok} passed, {fail} failed")
sys.exit(0 if fail == 0 else 1)
