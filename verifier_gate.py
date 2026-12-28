"""Three-stage gate that rejects vacuous or weak AI-written verification suites.

Pure Python 3.11+ standard library. No network calls, no LLM, no API keys.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

StateDict = dict[str, Any]
ValidatorFn = Callable[[StateDict], "VerificationRun"]

_WEAK_ASSERTION_WORDS = frozenset({"true", "ok", "yes", "done", "pass", "works", "looks good", "no error"})


@dataclass(frozen=True)
class VerificationRun:
    passed: bool
    steps_used: int
    artifact: Any = None
    reason: str = ""


@dataclass(frozen=True)
class FaultSpec:
    name: str
    mutated_state: StateDict
    critical: bool = True


@dataclass(frozen=True)
class GateReport:
    accepted: bool
    status: str  # ACCEPTED | VACUOUS_ON_BASELINE | CANDIDATE_FAILED | MISSING_ARTIFACT | STEP_LIMIT_EXCEEDED | NO_FAULTS_PROVIDED | WEAK_VERIFIER | VALIDATOR_ERROR | INVALID_SPEC
    kill_rate: float
    killed_faults: tuple[str, ...] = field(default_factory=tuple)
    survived_faults: tuple[str, ...] = field(default_factory=tuple)
    survived_critical: tuple[str, ...] = field(default_factory=tuple)
    detail: str = ""


def _has_real_artifact(artifact: Any) -> bool:
    """Reject empty values and bare booleans so validators must cite concrete observations."""
    if artifact is None or isinstance(artifact, bool):
        return False
    if isinstance(artifact, str):
        return len(artifact.strip()) > 0
    if isinstance(artifact, (dict, list, tuple, set, bytes)):
        return len(artifact) > 0
    return True


def validate_assertion_spec(steps: list[dict[str, Any]], *, max_steps: int = 20) -> tuple[bool, str]:
    """Static check on declarative test steps (pure stdlib, no YAML dependency)."""
    if not isinstance(steps, list) or not steps:
        return False, "spec must contain at least one step"
    if len(steps) > max_steps:
        return False, f"spec has {len(steps)} steps, exceeding max_steps={max_steps}"

    validation_count = 0
    for idx, step in enumerate(steps, start=1):
        if not isinstance(step, dict):
            return False, f"step {idx} must be a mapping"
        kind = str(step.get("type", "")).strip().lower()
        if kind not in {"instruction", "validation"}:
            return False, f"step {idx} has unsupported type '{kind}'"
        text = str(step.get("text", "")).strip()
        if not text:
            return False, f"step {idx} has empty text"
        if kind == "validation":
            validation_count += 1
            if text.lower() in _WEAK_ASSERTION_WORDS:
                return False, f"step {idx} validation '{text}' is tautological"
            expect = step.get("expect_artifact")
            if not _has_real_artifact(expect):
                return False, f"step {idx} validation is missing expect_artifact"

    if validation_count == 0:
        return False, "spec must contain at least one validation step"
    return True, f"valid spec ({len(steps)} steps, {validation_count} validation(s))"


def _safe_run(validator: ValidatorFn, state: StateDict) -> tuple[VerificationRun | None, str | None]:
    try:
        res = validator(dict(state))
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"
    if not isinstance(res, VerificationRun):
        return None, "validator did not return VerificationRun"
    if not isinstance(res.passed, bool) or not isinstance(res.steps_used, int) or res.steps_used < 0:
        return None, "VerificationRun has invalid passed or steps_used field"
    return res, None


def evaluate_verifier(
    validator: ValidatorFn,
    *,
    baseline_state: StateDict,
    candidate_state: StateDict,
    faults: list[FaultSpec],
    max_steps: int = 20,
    min_kill_rate: float = 1.0,
) -> GateReport:
    """Gate a coding agent's verifier across baseline, candidate, and injected faults."""
    if max_steps < 1 or not (0.0 < min_kill_rate <= 1.0):
        return GateReport(False, "INVALID_SPEC", 0.0, detail="invalid max_steps or min_kill_rate")

    # Stage 1: Baseline / no-op check — verifier MUST fail before the fix.
    base_run, base_err = _safe_run(validator, baseline_state)
    if base_err is not None or base_run is None:
        return GateReport(False, "VALIDATOR_ERROR", 0.0, detail=f"baseline error: {base_err}")
    if base_run.steps_used > max_steps:
        return GateReport(False, "STEP_LIMIT_EXCEEDED", 0.0, detail=f"baseline used {base_run.steps_used} > {max_steps} steps")
    if base_run.passed:
        return GateReport(False, "VACUOUS_ON_BASELINE", 0.0, detail="verifier passed on unfixed baseline state")

    # Stage 2: Candidate check — must pass within step budget and return concrete artifact proof.
    cand_run, cand_err = _safe_run(validator, candidate_state)
    if cand_err is not None or cand_run is None:
        return GateReport(False, "VALIDATOR_ERROR", 0.0, detail=f"candidate error: {cand_err}")
    if cand_run.steps_used > max_steps:
        return GateReport(False, "STEP_LIMIT_EXCEEDED", 0.0, detail=f"candidate used {cand_run.steps_used} > {max_steps} steps")
    if not cand_run.passed:
        return GateReport(False, "CANDIDATE_FAILED", 0.0, detail=f"candidate failed: {cand_run.reason or 'no reason'}")
    if not _has_real_artifact(cand_run.artifact):
        return GateReport(False, "MISSING_ARTIFACT", 0.0, detail="passing run returned no concrete artifact proof")

    # Stage 3: Fault-injection / mutation gate.
    if not faults:
        return GateReport(False, "NO_FAULTS_PROVIDED", 0.0, detail="cannot trust verifier without injected faults")

    killed: list[str] = []
    survived: list[str] = []
    survived_critical: list[str] = []

    for fault in faults:
        run, err = _safe_run(validator, fault.mutated_state)
        if err is not None or run is None:
            # Crashing a validator does not count as a clean assertion failure.
            survived.append(fault.name)
            if fault.critical:
                survived_critical.append(fault.name)
            continue
        if run.steps_used > max_steps:
            return GateReport(False, "STEP_LIMIT_EXCEEDED", 0.0, detail=f"fault '{fault.name}' exceeded {max_steps} steps")
        if not run.passed:
            killed.append(fault.name)
        else:
            survived.append(fault.name)
            if fault.critical:
                survived_critical.append(fault.name)

    kill_rate = len(killed) / len(faults)
    if survived_critical:
        return GateReport(
            accepted=False,
            status="WEAK_VERIFIER",
            kill_rate=round(kill_rate, 4),
            killed_faults=tuple(killed),
            survived_faults=tuple(survived),
            survived_critical=tuple(survived_critical),
            detail=f"missed {len(survived_critical)} critical fault(s): {', '.join(survived_critical)}",
        )
    if kill_rate < min_kill_rate:
        return GateReport(
            accepted=False,
            status="WEAK_VERIFIER",
            kill_rate=round(kill_rate, 4),
            killed_faults=tuple(killed),
            survived_faults=tuple(survived),
            survived_critical=(),
            detail=f"kill_rate {kill_rate:.2f} < required {min_kill_rate:.2f}",
        )

    return GateReport(
        accepted=True,
        status="ACCEPTED",
        kill_rate=round(kill_rate, 4),
        killed_faults=tuple(killed),
        survived_faults=tuple(survived),
        survived_critical=(),
        detail=f"killed {len(killed)}/{len(faults)} fault(s), artifact verified",
    )
