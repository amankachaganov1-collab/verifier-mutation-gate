"""Run: python demo.py"""
from verifier_gate import FaultSpec, VerificationRun, evaluate_verifier


def main() -> None:
    baseline = {"screen": "checkout", "order_saved": False, "total_cents": 0, "error_banner": None}
    candidate = {"screen": "receipt", "order_saved": True, "total_cents": 4900, "error_banner": None}
    faults = [
        FaultSpec("skipped DB write", {**candidate, "order_saved": False}),
        FaultSpec("wrong total charged", {**candidate, "total_cents": 490}),
        FaultSpec("stale screen", {**candidate, "screen": "checkout"}),
        FaultSpec("swallowed error banner", {**candidate, "error_banner": "Payment timeout"}),
    ]

    def always_true(_state):
        return VerificationRun(True, steps_used=1, artifact={"screen": "receipt"})

    def screen_only(state):
        ok = state["screen"] == "receipt"
        return VerificationRun(ok, steps_used=2, artifact={"screen": state["screen"]})

    def no_artifact(state):
        ok = state["screen"] == "receipt" and state["order_saved"] and state["total_cents"] == 4900 and not state["error_banner"]
        return VerificationRun(ok, steps_used=3, artifact=True)

    def strict_verifier(state):
        ok = (
            state["screen"] == "receipt"
            and state["order_saved"] is True
            and state["total_cents"] == 4900
            and state["error_banner"] is None
        )
        return VerificationRun(ok, steps_used=3, artifact={"screen": state["screen"], "total_cents": state["total_cents"]})

    verifiers = [
        ("always_true", always_true),
        ("screen_only", screen_only),
        ("no_artifact (bool)", no_artifact),
        ("strict_verifier", strict_verifier),
    ]

    print(f"{'verifier':<20} {'accepted':<10} {'status':<22} {'kill':<7} detail")
    print("-" * 98)
    for name, fn in verifiers:
        r = evaluate_verifier(fn, baseline_state=baseline, candidate_state=candidate, faults=faults, max_steps=10)
        print(f"{name:<20} {str(r.accepted):<10} {r.status:<22} {r.kill_rate:<7.2f} {r.detail}")


if __name__ == "__main__":
    main()
