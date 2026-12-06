"""Six-phase compiler pipeline orchestrator and phase-gating data models."""

from __future__ import annotations

import inspect
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

from compiler.diagnostics import (
    PHASE_ORDER,
    PHASE_TITLES,
    SIX_PHASES,
    CompilerDiagnostic,
    PhaseName,
    Severity,
)


class PhaseStatus(str, Enum):
    """Execution status of an individual compiler phase."""

    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass
class PhaseOutcome:
    """Internal result returned by an individual phase runner."""

    artifact: Any = None
    data: dict[str, Any] | None = None
    summary: str = ""
    diagnostics: list[CompilerDiagnostic] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return any(d.severity == Severity.ERROR for d in self.diagnostics)


@dataclass
class PhaseResult:
    """Serialized phase result exposed to the API and UI."""

    phase: PhaseName
    order: int
    title: str
    status: PhaseStatus
    duration_ms: float
    summary: str
    errors: list[CompilerDiagnostic] = field(default_factory=list)
    data: dict[str, Any] | None = None


@dataclass
class ExecutionResult:
    """Controlled LensVM execution output."""

    executed: bool
    status: str  # "completed" | "runtime_error" | "skipped"
    output: str = ""
    exit_code: int | None = None
    steps_executed: int = 0
    duration_ms: float = 0.0
    runtime_error: CompilerDiagnostic | None = None


@dataclass
class CompileResult:
    """Complete six-phase compilation and optional execution report."""

    success: bool
    failed_phase: PhaseName | None
    total_duration_ms: float
    phases: list[PhaseResult]
    diagnostics: list[CompilerDiagnostic]
    execution: ExecutionResult


PhaseHandler = Callable[[str, Any, dict[str, Any]], PhaseOutcome]
VMHandler = Callable[[str, Any, int], ExecutionResult]


class CompilerPipeline:
    """Orchestrates Phases 1..6 sequentially and stops dependent phases on error."""

    def __init__(
        self,
        phase_handlers: dict[PhaseName, PhaseHandler],
        vm_handler: VMHandler | None = None,
        *,
        allow_partial: bool = False,
    ) -> None:
        self._phase_handlers = phase_handlers
        self._vm_handler = vm_handler
        self._allow_partial = allow_partial

    @classmethod
    def create_default(cls) -> CompilerPipeline:
        """Create the complete six-phase CompilerPipeline wired with LensVM."""
        from compiler.codegen import run_codegen_phase
        from compiler.ir_generator import run_ir_generation_phase
        from compiler.lexer import run_lexical_phase
        from compiler.optimizer import run_optimization_phase
        from compiler.parser import run_syntax_phase
        from compiler.semantic import run_semantic_phase
        from compiler.vm import run_vm_execution

        implemented: dict[PhaseName, PhaseHandler] = {
            PhaseName.LEXICAL: run_lexical_phase,
            PhaseName.SYNTAX: run_syntax_phase,
            PhaseName.SEMANTIC: run_semantic_phase,
            PhaseName.IR_GENERATION: run_ir_generation_phase,
            PhaseName.OPTIMIZATION: run_optimization_phase,
            PhaseName.TARGET_CODEGEN: run_codegen_phase,
        }
        return cls(
            phase_handlers=implemented,
            vm_handler=run_vm_execution,
            allow_partial=False,
        )

    def compile(
        self,
        source: str,
        *,
        execute: bool = True,
        optimization_enabled: bool = True,
        max_steps: int = 10_000,
        max_memory_slots: int = 1_024,
    ) -> CompileResult:
        """Run Phases 1..6 in order, halting downstream phases on the first failing phase."""
        pipeline_start = time.perf_counter()
        phases: list[PhaseResult] = []
        all_diagnostics: list[CompilerDiagnostic] = []
        failed_phase: PhaseName | None = None
        unimplemented_hit = False
        current_artifact: Any = source
        options = {
            "optimization_enabled": optimization_enabled,
            "max_steps": max_steps,
            "max_memory_slots": max_memory_slots,
        }

        for phase in SIX_PHASES:
            title = PHASE_TITLES[phase]
            order = PHASE_ORDER[phase]

            if failed_phase is not None:
                phases.append(
                    PhaseResult(
                        phase=phase,
                        order=order,
                        title=title,
                        status=PhaseStatus.SKIPPED,
                        duration_ms=0.0,
                        summary=f"Stopped: {PHASE_TITLES[failed_phase]} failed",
                        errors=[],
                        data=None,
                    )
                )
                continue

            handler = self._phase_handlers.get(phase)
            if handler is None:
                if self._allow_partial:
                    unimplemented_hit = True
                    phases.append(
                        PhaseResult(
                            phase=phase,
                            order=order,
                            title=title,
                            status=PhaseStatus.SKIPPED,
                            duration_ms=0.0,
                            summary="Skipped: phase not yet implemented",
                            errors=[],
                            data=None,
                        )
                    )
                    continue
                raise RuntimeError(f"No compiler handler registered for phase '{phase.value}'")

            phase_start = time.perf_counter()
            outcome = handler(source, current_artifact, options)
            duration_ms = round((time.perf_counter() - phase_start) * 1000.0, 3)

            all_diagnostics.extend(outcome.diagnostics)

            if outcome.has_errors:
                failed_phase = phase
                error_count = sum(1 for d in outcome.diagnostics if d.severity == Severity.ERROR)
                phases.append(
                    PhaseResult(
                        phase=phase,
                        order=order,
                        title=title,
                        status=PhaseStatus.FAILED,
                        duration_ms=duration_ms,
                        summary=outcome.summary or f"{error_count} error(s) detected",
                        errors=outcome.diagnostics,
                        data=outcome.data,
                    )
                )
                current_artifact = None
            else:
                phases.append(
                    PhaseResult(
                        phase=phase,
                        order=order,
                        title=title,
                        status=PhaseStatus.PASSED,
                        duration_ms=duration_ms,
                        summary=outcome.summary or f"{title} completed",
                        errors=outcome.diagnostics,
                        data=outcome.data,
                    )
                )
                current_artifact = outcome.artifact

        success = failed_phase is None and not unimplemented_hit

        if success and execute and self._vm_handler is not None:
            sig = inspect.signature(self._vm_handler)
            if "max_memory_slots" in sig.parameters:
                execution = self._vm_handler(
                    source,
                    current_artifact,
                    max_steps,
                    max_memory_slots=max_memory_slots,  # type: ignore[call-arg]
                )
            else:
                execution = self._vm_handler(source, current_artifact, max_steps)
        else:
            execution = ExecutionResult(
                executed=False,
                status="skipped",
                output="",
                exit_code=None,
                steps_executed=0,
                duration_ms=0.0,
                runtime_error=None,
            )

        total_duration_ms = round((time.perf_counter() - pipeline_start) * 1000.0, 3)
        return CompileResult(
            success=success,
            failed_phase=failed_phase,
            total_duration_ms=total_duration_ms,
            phases=phases,
            diagnostics=all_diagnostics,
            execution=execution,
        )
