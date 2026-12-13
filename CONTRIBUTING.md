# Contributing to CAIN-42

Thank you for helping make agent execution governable. The project is **pre-publication**: the
workflow below is the intended one, and applies as soon as a public repository exists.

## Ground rules

1. **Never weaken an enforcement boundary to make a demo pass.** A failing security test is a
   finding, not an inconvenience.
2. **Separate claims from evidence.** Use the status vocabulary in
   `claims/CANONICAL-CLAIMS.json`: `IMPLEMENTED`, `TESTED`, `LIVE`, `VERIFIED`,
   `ATTESTED_UNVERIFIED`, `SIMULATED`, `PLANNED`, `NOT_DEPLOYED`, `NOT_PUBLISHED`, `BLOCKED`.
   `INDEPENDENTLY VERIFIED` is reserved for a named external party.
3. **No secrets, no customer data, no private keys.** `python3 scripts/opensource/release_assurance.py`
   must report zero high-severity findings.
4. **No new moats.** The canonical architecture is seven moats
   (`docs/architecture/CAIN-7-MOATS.md`). Extend; do not invent.
5. **Fail closed.** `UNKNOWN` and `ERROR` never become `ALLOW`.

## Development

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[frontier]"
pytest -q
```

Before opening a pull request:

```bash
pytest tests/test_mission1_mcpgate_boundary.py tests/test_evolution47_hosted_capability.py \
       tests/test_evolution47_consequence_lab.py tests/test_evolution48_hardware_trust.py -q
python3 scripts/opensource/build_open_core_manifest.py
python3 scripts/opensource/release_assurance.py
python3 scripts/claims/verify_canonical_claims.py
```

## What a good security change looks like

- It states the failure mode, the exact code path, and the test that reproduces it **before**
  the fix.
- The test measures the consequence (the protected action did not happen), not only a status.
- The change is restriction-only where possible: it can add a refusal, never a grant.
- Documentation and the claims registry are updated in the same change.

## Reporting a vulnerability

See `SECURITY.md`. Do not open a public issue for an unfixed vulnerability.

## Code of conduct

Participation is governed by `CODE_OF_CONDUCT.md`.
