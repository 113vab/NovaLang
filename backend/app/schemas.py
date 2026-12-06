"""Pydantic DTO schemas for the NovaLang REST API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.samples import SampleProgram
from compiler.diagnostics import PhaseName, Severity
from compiler.pipeline import PhaseStatus


class HealthResponse(BaseModel):
    """Health check response matching docs/COMPILER_ARCHITECTURE.md."""

    status: Literal["ok"] = "ok"
    engine: str = "NovaLang"
    language: str = "LensC"
    version: str = "0.1.0"


class SourceSpanDTO(BaseModel):
    line: int
    column: int
    end_line: int
    end_column: int
    offset: int
    length: int


class CompilerDiagnosticDTO(BaseModel):
    id: str
    phase: PhaseName
    severity: Severity
    code: str
    category: str
    message: str
    line: int
    column: int
    end_line: int
    end_column: int
    source_snippet: str
    explanation: str
    suggestion: str


class PhaseResultDTO(BaseModel):
    phase: PhaseName
    order: int
    title: str
    status: PhaseStatus
    duration_ms: float
    summary: str
    errors: list[CompilerDiagnosticDTO] = Field(default_factory=list)
    data: dict[str, Any] | None = None


class ExecutionResultDTO(BaseModel):
    executed: bool
    status: Literal["completed", "runtime_error", "skipped"]
    output: str = ""
    exit_code: int | None = None
    steps_executed: int = 0
    duration_ms: float = 0.0
    runtime_error: CompilerDiagnosticDTO | None = None


class CompileRequest(BaseModel):
    source: str
    execute: bool = True
    optimization_enabled: bool = True
    max_steps: int = Field(default=10_000, ge=1, le=50_000)
    max_memory_slots: int = Field(default=1_024, ge=1, le=100_000)


class CompileResponse(BaseModel):
    success: bool
    failed_phase: PhaseName | None
    total_duration_ms: float
    phases: list[PhaseResultDTO]
    diagnostics: list[CompilerDiagnosticDTO]
    execution: ExecutionResultDTO


class SampleListResponse(BaseModel):
    total: int
    samples: list[SampleProgram]


class SampleRunRequest(BaseModel):
    execute: bool = True
    optimization_enabled: bool = True
    max_steps: int = Field(default=10_000, ge=1, le=50_000)
    max_memory_slots: int = Field(default=1_024, ge=1, le=100_000)


class TestCaseMetadataDTO(BaseModel):
    id: str
    suite_id: str
    suite_title: str
    phase: PhaseName
    title: str
    description: str
    category: str
    source: str | None = None


class TestSuiteMetadataDTO(BaseModel):
    id: str
    code: str
    title: str
    description: str
    phase: PhaseName
    test_count: int
    tests: list[TestCaseMetadataDTO]


class TestSuitesResponse(BaseModel):
    total_suites: int
    total_tests: int
    suites: list[TestSuiteMetadataDTO]


class TestCaseResultDTO(BaseModel):
    id: str
    suite_id: str
    suite_title: str
    phase: PhaseName
    title: str
    description: str
    category: str
    status: Literal["passed", "failed"]
    duration_ms: float
    expected: str
    actual: str
    assertions_summary: str
    failed_phase: PhaseName | None = None
    diagnostic_code: str | None = None
    output: str | None = None
    exit_code: int | None = None
    error_message: str | None = None
    source: str | None = None


class TestSuiteSummaryDTO(BaseModel):
    suite_id: str
    code: str
    title: str
    phase: PhaseName
    total: int
    passed: int
    failed: int
    duration_ms: float


class TestRunRequest(BaseModel):
    suite_ids: list[str] | None = None
    test_ids: list[str] | None = None


class TestRunResponse(BaseModel):
    success: bool
    total: int
    passed: int
    failed: int
    duration_ms: float
    suite_summaries: list[TestSuiteSummaryDTO]
    results: list[TestCaseResultDTO]
