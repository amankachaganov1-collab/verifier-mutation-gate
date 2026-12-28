"""Break the gate on purpose, one line at a time, and see whether the tests notice: python break_it.py"""
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SRC = Path(__file__).parent
MUTANTS = {
    "baseline pass allowed": ("if base_run.passed:", "if False:"),
    "baseline step cap ignored": ("if base_run.steps_used > max_steps:", "if False:"),
    "candidate fail ignored": ("if not cand_run.passed:", "if False:"),
    "candidate step cap ignored": ("if cand_run.steps_used > max_steps:", "if False:"),
    "missing artifact ignored": ("if not _has_real_artifact(cand_run.artifact):", "if False:"),
    "bool artifact accepted": ("if artifact is None or isinstance(artifact, bool):", "if artifact is None:"),
    "empty faults allowed": ("if not faults:", "if False:"),
    "critical fault ignored": ("if survived_critical:", "if False:"),
    "min kill rate ignored": ("if kill_rate < min_kill_rate:", "if False:"),
    "crash counted as kill": (
        "        if err is not None or run is None:\n            # Crashing a validator does not count as a clean assertion failure.\n            survived.append(fault.name)\n            if fault.critical:\n                survived_critical.append(fault.name)\n            continue",
        "        if err is not None or run is None:\n            killed.append(fault.name)\n            continue",
    ),
    "fault step cap ignored": ("if run.steps_used > max_steps:", "if False:"),
    "tautology allowed in spec": ("if text.lower() in _WEAK_ASSERTION_WORDS:", "if False:"),
    "missing validation in spec": ("if validation_count == 0:", "if False:"),
}


def run(item):
    name, (old, new) = item
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for file in SRC.glob("*.py"):
            shutil.copy(file, tmp)
        target = Path(tmp) / "verifier_gate.py"
        text = target.read_text(encoding="utf-8")
        if name != "ORIGINAL":
            assert text.count(old) == 1, f"{name}: {text.count(old)} matches"
            target.write_text(text.replace(old, new), encoding="utf-8")
        done = subprocess.run(
            [sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "test_verifier_gate.py"],
            cwd=tmp, capture_output=True, text=True, timeout=60,
        )
        lines = done.stdout.strip().splitlines()
        return name, done.returncode, lines[-1] if lines else done.stderr.strip()[-80:]


if __name__ == "__main__":
    missed = []
    with ThreadPoolExecutor(5) as pool:
        for name, code, last in pool.map(run, [("ORIGINAL", ("", "")), *MUTANTS.items()]):
            fine = (code == 0) == (name == "ORIGINAL")
            missed += [] if fine else [name]
            print(f"{'ok    ' if fine else 'MISSED'} {name}: {last}")
    sys.exit(1 if missed else 0)
