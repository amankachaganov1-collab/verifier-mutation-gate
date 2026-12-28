# verifier-mutation-gate

A coding agent writes both the fix and the test, and the test turns green. How do you know the test actually checks anything?

```
python demo.py
```

Python 3.11+, standard library only, no API key, no cloud runners needed.

## The idea

Every AI-written verifier or test spec must pass a three-stage deterministic gate before it can approve a pull request:

1. **Baseline (no-op) check** — the verifier must `FAIL` on the unfixed state. If it passes, it is rejected as `VACUOUS_ON_BASELINE`.
2. **Candidate check + artifact proof + step cap** — on the fixed state, it must `PASS` within `max_steps` and return a concrete non-empty artifact (never bare `True`, `None`, or `""`).
3. **Fault-injection (mutation) gate** — it runs against injected faults (skipped write, wrong amount, stale screen, swallowed error). Validator exceptions do not count as clean kills. Any missed critical fault or `kill_rate < min_kill_rate` blocks the run with the exact list of surviving faults.

A small stdlib helper (`validate_assertion_spec`) also checks declarative test-step lists for empty steps, missing validation steps, tautological phrases, and missing expected artifacts.

## Limits

- Operates on state dicts/callbacks in this demo; plug it into real browser/device simulators by returning a `VerificationRun` with captured screenshots, DOM snapshots, or DB reads as `artifact`.
- Shallow-copies top-level state dicts before running callbacks; deeply nested fixtures should be copied or isolated by the runner.
- Does not generate faults automatically — pair with domain-specific fault catalogs for your critical flows.

## Tests

```
pip install pytest
python -m pytest -v
python break_it.py
```

`break_it.py` breaks the gate in 13 ways, one line at a time, to confirm the test suite catches every mutation.

Built with an AI coding agent. MIT license.
