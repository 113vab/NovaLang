"""Tests for the six-phase pipeline orchestrator and strict error gating."""

from compiler.diagnostics import PhaseName, SourceSpan, make_diagnostic
from compiler.pipeline import (
    CompilerPipeline,
    ExecutionResult,
    PhaseOutcome,
    PhaseStatus,
)


def _passing_handler(label: str):
    def _run(source: str, artifact: object, options: dict[str, object]) -> PhaseOutcome:
        return PhaseOutcome(
            artifact=f"{artifact}->{label}",
            data={"stage": label},
            summary=f"{label} ok",
        )

    return _run


def test_pipeline_runs_all_six_phases_and_vm_on_success() -> None:
    handlers = {
        PhaseName.LEXICAL: _passing_handler("lex"),
        PhaseName.SYNTAX: _passing_handler("syn"),
        PhaseName.SEMANTIC: _passing_handler("sem"),
        PhaseName.IR_GENERATION: _passing_handler("ir"),
        PhaseName.OPTIMIZATION: _passing_handler("opt"),
        PhaseName.TARGET_CODEGEN: _passing_handler("asm"),
    }

    def fake_vm(source: str, target_artifact: object, max_steps: int) -> ExecutionResult:
        return ExecutionResult(
            executed=True,
            status="completed",
            output=f"ran:{target_artifact}",
            exit_code=0,
            steps_executed=3,
            duration_ms=0.1,
        )

    pipeline = CompilerPipeline(phase_handlers=handlers, vm_handler=fake_vm)
    result = pipeline.compile("int main() { return 0; }")

    assert result.success is True
    assert result.failed_phase is None
    assert len(result.phases) == 6
    assert all(p.status == PhaseStatus.PASSED for p in result.phases)
    assert result.execution.executed is True
    assert result.execution.status == "completed"
    assert result.execution.output.endswith("->lex->syn->sem->ir->opt->asm")


def test_pipeline_halts_downstream_phases_on_phase_2_failure() -> None:
    invoked: list[PhaseName] = []

    def lex_ok(source: str, artifact: object, options: dict[str, object]) -> PhaseOutcome:
        invoked.append(PhaseName.LEXICAL)
        return PhaseOutcome(artifact=["tok"], data={"token_count": 1}, summary="1 token")

    def syn_fail(source: str, artifact: object, options: dict[str, object]) -> PhaseOutcome:
        invoked.append(PhaseName.SYNTAX)
        diag = make_diagnostic(
            diag_id="d1",
            phase=PhaseName.SYNTAX,
            code="SYN001",
            category="Missing Semicolon",
            message="Expected ';'",
            span=SourceSpan.point(1, 10, 9),
            source=source,
            explanation="Statements must end with ';'.",
            suggestion="Add ';' at the end of the statement.",
        )
        return PhaseOutcome(diagnostics=[diag], summary="1 syntax error")

    def should_not_run(source: str, artifact: object, options: dict[str, object]) -> PhaseOutcome:
        raise AssertionError("Downstream phase should have been skipped")

    vm_called = False

    def vm_guard(source: str, target_artifact: object, max_steps: int) -> ExecutionResult:
        nonlocal vm_called
        vm_called = True
        return ExecutionResult(executed=True, status="completed")

    pipeline = CompilerPipeline(
        phase_handlers={
            PhaseName.LEXICAL: lex_ok,
            PhaseName.SYNTAX: syn_fail,
            PhaseName.SEMANTIC: should_not_run,
            PhaseName.IR_GENERATION: should_not_run,
            PhaseName.OPTIMIZATION: should_not_run,
            PhaseName.TARGET_CODEGEN: should_not_run,
        },
        vm_handler=vm_guard,
    )

    result = pipeline.compile("int x = 1")

    assert result.success is False
    assert result.failed_phase == PhaseName.SYNTAX
    assert invoked == [PhaseName.LEXICAL, PhaseName.SYNTAX]
    assert vm_called is False
    assert result.execution.executed is False
    assert result.execution.status == "skipped"
    assert [p.status for p in result.phases] == [
        PhaseStatus.PASSED,
        PhaseStatus.FAILED,
        PhaseStatus.SKIPPED,
        PhaseStatus.SKIPPED,
        PhaseStatus.SKIPPED,
        PhaseStatus.SKIPPED,
    ]
    assert len(result.diagnostics) == 1
    assert result.diagnostics[0].code == "SYN001"


def test_pipeline_halts_gracefully_on_excessive_nesting() -> None:
    pipeline = CompilerPipeline.create_default()

    cases = [
        f"int main() {{ int x = {'(' * 600}1{')' * 600}; return x; }}",
        f"int main() {{ {'{' * 500}int x = 1;{'}' * 500} return 0; }}",
        f"int main() {{ int x = {'-' * 120}1; return x; }}",
    ]
    for src in cases:
        res = pipeline.compile(src, execute=True)
        assert res.success is False
        assert res.failed_phase == PhaseName.SYNTAX
        assert res.phases[0].status == PhaseStatus.PASSED
        assert res.phases[1].status == PhaseStatus.FAILED
        assert res.phases[1].data is None
        assert all(p.status == PhaseStatus.SKIPPED and p.data is None for p in res.phases[2:])
        assert res.diagnostics[0].code == "SYN009"
        assert res.execution.status == "skipped"
