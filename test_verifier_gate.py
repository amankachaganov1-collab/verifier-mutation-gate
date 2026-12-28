import pytest

from verifier_gate import FaultSpec, VerificationRun, evaluate_verifier, validate_assertion_spec

BASE = {"screen": "checkout", "saved": False, "total": 0, "error": None}
CAND = {"screen": "receipt", "saved": True, "total": 4900, "error": None}
FAULTS = [
    FaultSpec("skipped_write", {**CAND, "saved": False}),
    FaultSpec("wrong_total", {**CAND, "total": 490}),
    FaultSpec("stale_screen", {**CAND, "screen": "checkout"}),
    FaultSpec("swallowed_error", {**CAND, "error": "timeout"}),
]


def _strict(state):
    ok = state["screen"] == "receipt" and state["saved"] and state["total"] == 4900 and state["error"] is None
    return VerificationRun(ok, steps_used=3, artifact={"receipt_total": state["total"]})


def test_strict_verifier_accepted():
    r = evaluate_verifier(_strict, baseline_state=BASE, candidate_state=CAND, faults=FAULTS)
    assert r.accepted is True
    assert r.status == "ACCEPTED"
    assert r.kill_rate == 1.0
    assert len(r.killed_faults) == 4


def test_vacuous_baseline_pass_rejected():
    fn = lambda s: VerificationRun(True, steps_used=1, artifact={"ok": 1})
    r = evaluate_verifier(fn, baseline_state=BASE, candidate_state=CAND, faults=FAULTS)
    assert not r.accepted
    assert r.status == "VACUOUS_ON_BASELINE"


def test_baseline_step_limit_exceeded():
    fn = lambda s: VerificationRun(False, steps_used=11, artifact={"x": 1})
    r = evaluate_verifier(fn, baseline_state=BASE, candidate_state=CAND, faults=FAULTS, max_steps=10)
    assert r.status == "STEP_LIMIT_EXCEEDED"
    assert "baseline used" in r.detail


def test_baseline_exception_reported():
    def boom(s):
        raise RuntimeError("crash")

    r = evaluate_verifier(boom, baseline_state=BASE, candidate_state=CAND, faults=FAULTS)
    assert r.status == "VALIDATOR_ERROR"


def test_candidate_failure_rejected():
    fn = lambda s: VerificationRun(False, steps_used=2, artifact={"x": 1}, reason="missing button")
    r = evaluate_verifier(fn, baseline_state=BASE, candidate_state=CAND, faults=FAULTS)
    assert r.status == "CANDIDATE_FAILED"
    assert "missing button" in r.detail


def test_candidate_step_limit_exceeded():
    fn = lambda s: VerificationRun(s["screen"] == "receipt", steps_used=5 if s["screen"] == "receipt" else 1, artifact={"x": 1})
    r = evaluate_verifier(fn, baseline_state=BASE, candidate_state=CAND, faults=FAULTS, max_steps=4)
    assert r.status == "STEP_LIMIT_EXCEEDED"
    assert "candidate used" in r.detail


@pytest.mark.parametrize("bad_artifact", [None, "", "   ", True, False, {}, [], b""])
def test_empty_or_bool_artifact_rejected(bad_artifact):
    fn = lambda s: VerificationRun(s["screen"] == "receipt", steps_used=2, artifact=bad_artifact)
    r = evaluate_verifier(fn, baseline_state=BASE, candidate_state=CAND, faults=FAULTS)
    assert not r.accepted
    assert r.status == "MISSING_ARTIFACT"


def test_no_faults_provided_rejected():
    r = evaluate_verifier(_strict, baseline_state=BASE, candidate_state=CAND, faults=[])
    assert not r.accepted
    assert r.status == "NO_FAULTS_PROVIDED"


def test_weak_verifier_catches_missed_critical_fault():
    screen_only = lambda s: VerificationRun(s["screen"] == "receipt", steps_used=2, artifact={"screen": s["screen"]})
    r = evaluate_verifier(screen_only, baseline_state=BASE, candidate_state=CAND, faults=FAULTS, min_kill_rate=0.25)
    assert not r.accepted
    assert r.status == "WEAK_VERIFIER"
    assert "wrong_total" in r.survived_critical
    assert "skipped_write" in r.survived_critical


def test_non_critical_fault_below_min_kill_rate_rejected():
    faults = [
        FaultSpec("critical_1", {**CAND, "saved": False}, critical=True),
        FaultSpec("minor_1", {**CAND, "total": 490}, critical=False),
    ]
    partial = lambda s: VerificationRun(bool(s["saved"]), steps_used=2, artifact={"saved": s["saved"]})
    r = evaluate_verifier(partial, baseline_state=BASE, candidate_state=CAND, faults=faults, min_kill_rate=1.0)
    assert not r.accepted
    assert r.status == "WEAK_VERIFIER"
    assert r.kill_rate == 0.5
    assert r.survived_critical == ()


def test_non_critical_fault_allowed_when_above_min_kill_rate():
    faults = [
        FaultSpec("critical_1", {**CAND, "saved": False}, critical=True),
        FaultSpec("minor_1", {**CAND, "total": 490}, critical=False),
    ]
    partial = lambda s: VerificationRun(bool(s["saved"]), steps_used=2, artifact={"saved": s["saved"]})
    r = evaluate_verifier(partial, baseline_state=BASE, candidate_state=CAND, faults=faults, min_kill_rate=0.5)
    assert r.accepted is True
    assert r.kill_rate == 0.5


def test_fault_validator_crash_counts_as_survived():
    def flaky(s):
        if s.get("error"):
            raise ValueError("unexpected error")
        ok = s["screen"] == "receipt" and s["saved"] and s["total"] == 4900
        return VerificationRun(ok, steps_used=2, artifact={"ok": "yes"})

    r = evaluate_verifier(flaky, baseline_state=BASE, candidate_state=CAND, faults=FAULTS)
    assert not r.accepted
    assert "swallowed_error" in r.survived_faults


def test_fault_step_limit_exceeded():
    def slow(s):
        steps = 12 if s.get("error") else 2
        ok = s["screen"] == "receipt" and s["saved"] and s["total"] == 4900 and s["error"] is None
        return VerificationRun(ok, steps_used=steps, artifact={"ok": "yes"})

    r = evaluate_verifier(slow, baseline_state=BASE, candidate_state=CAND, faults=FAULTS, max_steps=10)
    assert r.status == "STEP_LIMIT_EXCEEDED"


def test_invalid_gate_parameters():
    r = evaluate_verifier(_strict, baseline_state=BASE, candidate_state=CAND, faults=FAULTS, max_steps=0)
    assert r.status == "INVALID_SPEC"
    r2 = evaluate_verifier(_strict, baseline_state=BASE, candidate_state=CAND, faults=FAULTS, min_kill_rate=0.0)
    assert r2.status == "INVALID_SPEC"


def test_bad_return_type_rejected():
    fn = lambda s: True  # type: ignore[return-value]
    r = evaluate_verifier(fn, baseline_state=BASE, candidate_state=CAND, faults=FAULTS)
    assert r.status == "VALIDATOR_ERROR"


def test_validator_cannot_mutate_original_state():
    def mutator(s):
        s["saved"] = False
        return VerificationRun(s["screen"] == "receipt", steps_used=1, artifact={"x": 1})

    snap = dict(CAND)
    evaluate_verifier(mutator, baseline_state=BASE, candidate_state=CAND, faults=FAULTS)
    assert CAND == snap


def test_declarative_spec_valid():
    steps = [
        {"type": "instruction", "text": "Submit checkout form"},
        {"type": "validation", "text": "Receipt shows order total $49.00", "expect_artifact": "receipt.png"},
    ]
    ok, _ = validate_assertion_spec(steps)
    assert ok is True


def test_declarative_spec_rejects_empty_and_no_validation():
    assert validate_assertion_spec([])[0] is False
    assert validate_assertion_spec([{"type": "instruction", "text": "Click buy"}])[0] is False


def test_declarative_spec_rejects_tautological_and_missing_artifact():
    s1 = [{"type": "validation", "text": "looks good", "expect_artifact": "shot.png"}]
    s2 = [{"type": "validation", "text": "Total equals $49.00", "expect_artifact": ""}]
    assert validate_assertion_spec(s1)[0] is False
    assert validate_assertion_spec(s2)[0] is False


def test_declarative_spec_rejects_too_many_steps():
    steps = [{"type": "validation", "text": "Total matches invoice", "expect_artifact": "shot.png"}] * 5
    assert validate_assertion_spec(steps, max_steps=4)[0] is False
