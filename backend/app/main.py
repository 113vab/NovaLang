"""FastAPI application entrypoint for NovaLang."""

from __future__ import annotations

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app.samples import (
    SampleCategory,
    SampleDifficulty,
    SampleProgram,
    get_all_samples,
    get_sample_by_id,
)
from app.schemas import (
    CompileRequest,
    CompileResponse,
    CompilerDiagnosticDTO,
    ExecutionResultDTO,
    HealthResponse,
    PhaseResultDTO,
    SampleListResponse,
    SampleRunRequest,
    TestCaseMetadataDTO,
    TestCaseResultDTO,
    TestRunRequest,
    TestRunResponse,
    TestSuiteMetadataDTO,
    TestSuiteSummaryDTO,
    TestSuitesResponse,
)
from app.test_lab import list_test_suites, run_test_lab
from compiler.diagnostics import CompilerDiagnostic
from compiler.pipeline import CompilerPipeline

app = FastAPI(
    title="NovaLang API",
    description="Six-Phase Visual Compiler and Error Detection System",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _to_diagnostic_dto(diag: CompilerDiagnostic) -> CompilerDiagnosticDTO:
    return CompilerDiagnosticDTO(
        id=diag.id,
        phase=diag.phase,
        severity=diag.severity,
        code=diag.code,
        category=diag.category,
        message=diag.message,
        line=diag.span.line,
        column=diag.span.column,
        end_line=diag.span.end_line,
        end_column=diag.span.end_column,
        source_snippet=diag.source_snippet,
        explanation=diag.explanation,
        suggestion=diag.suggestion,
    )


def _run_compilation(
    source: str,
    *,
    execute: bool,
    optimization_enabled: bool,
    max_steps: int,
    max_memory_slots: int,
) -> CompileResponse:
    pipeline = CompilerPipeline.create_default()
    result = pipeline.compile(
        source,
        execute=execute,
        optimization_enabled=optimization_enabled,
        max_steps=max_steps,
        max_memory_slots=max_memory_slots,
    )

    return CompileResponse(
        success=result.success,
        failed_phase=result.failed_phase,
        total_duration_ms=result.total_duration_ms,
        phases=[
            PhaseResultDTO(
                phase=p.phase,
                order=p.order,
                title=p.title,
                status=p.status,
                duration_ms=p.duration_ms,
                summary=p.summary,
                errors=[_to_diagnostic_dto(e) for e in p.errors],
                data=p.data,
            )
            for p in result.phases
        ],
        diagnostics=[_to_diagnostic_dto(d) for d in result.diagnostics],
        execution=ExecutionResultDTO(
            executed=result.execution.executed,
            status=result.execution.status,  # type: ignore[arg-type]
            output=result.execution.output,
            exit_code=result.execution.exit_code,
            steps_executed=result.execution.steps_executed,
            duration_ms=result.execution.duration_ms,
            runtime_error=(
                _to_diagnostic_dto(result.execution.runtime_error)
                if result.execution.runtime_error is not None
                else None
            ),
        ),
    )


def _get_sample_or_404(sample_id: str) -> SampleProgram:
    sample = get_sample_by_id(sample_id)
    if sample is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "SampleNotFound",
                "message": f"Curated sample '{sample_id}' was not found.",
                "sample_id": sample_id,
            },
        )
    return sample


@app.get("/api/health", response_model=HealthResponse, tags=["system"])
def health_check() -> HealthResponse:
    """Report backend readiness and engine metadata."""
    return HealthResponse()


@app.get("/api/samples", response_model=SampleListResponse, tags=["samples"])
def list_samples(
    category: SampleCategory | None = Query(default=None),
    difficulty: SampleDifficulty | None = Query(default=None),
    valid: bool | None = Query(default=None),
) -> SampleListResponse:
    """Return curated LensC sample programs without compiling or executing them."""
    samples = get_all_samples(category=category, difficulty=difficulty, valid=valid)
    return SampleListResponse(total=len(samples), samples=samples)


@app.get("/api/samples/{sample_id}", response_model=SampleProgram, tags=["samples"])
def get_sample(sample_id: str) -> SampleProgram:
    """Retrieve a single curated LensC sample by ID."""
    return _get_sample_or_404(sample_id)


@app.post("/api/samples/{sample_id}/run", response_model=CompileResponse, tags=["samples"])
def run_sample(
    sample_id: str,
    options: SampleRunRequest | None = Body(default=None),
) -> CompileResponse:
    """Compile and optionally execute a curated sample via the standard CompilerPipeline."""
    sample = _get_sample_or_404(sample_id)
    opts = options or SampleRunRequest()
    return _run_compilation(
        sample.source,
        execute=opts.execute,
        optimization_enabled=opts.optimization_enabled,
        max_steps=opts.max_steps,
        max_memory_slots=opts.max_memory_slots,
    )


@app.post("/api/compile", response_model=CompileResponse, tags=["compiler"])
def compile_source(payload: CompileRequest) -> CompileResponse:
    """Run all six compiler phases (halting downstream on error) and optional LensVM execution."""
    return _run_compilation(
        payload.source,
        execute=payload.execute,
        optimization_enabled=payload.optimization_enabled,
        max_steps=payload.max_steps,
        max_memory_slots=payload.max_memory_slots,
    )


@app.get("/api/test-lab/suites", response_model=TestSuitesResponse, tags=["test-lab"])
def get_test_lab_suites() -> TestSuitesResponse:
    """List all automated Test Lab suites and test case metadata without executing them."""
    suites, grouped = list_test_suites()
    suite_dtos = [
        TestSuiteMetadataDTO(
            id=s.id,
            code=s.code,
            title=s.title,
            description=s.description,
            phase=s.phase,
            test_count=len(grouped[s.id]),
            tests=[
                TestCaseMetadataDTO(
                    id=tc.id,
                    suite_id=tc.suite_id,
                    suite_title=f"{s.code}: {s.title}",
                    phase=tc.phase,
                    title=tc.title,
                    description=tc.description,
                    category=tc.category,
                    source=tc.source,
                )
                for tc in grouped[s.id]
            ],
        )
        for s in suites
    ]
    total_tests = sum(s.test_count for s in suite_dtos)
    return TestSuitesResponse(
        total_suites=len(suite_dtos),
        total_tests=total_tests,
        suites=suite_dtos,
    )


@app.post("/api/test-lab/run", response_model=TestRunResponse, tags=["test-lab"])
def run_test_lab_endpoint(
    payload: TestRunRequest | None = Body(default=None),
) -> TestRunResponse:
    """Execute selected or all Compiler Test Lab suites against the real NovaLang engine."""
    req = payload or TestRunRequest()
    try:
        raw_results, raw_summaries, duration_ms = run_test_lab(
            suite_ids=req.suite_ids,
            test_ids=req.test_ids,
        )
    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "TestTargetNotFound",
                "message": str(exc.args[0]),
            },
        ) from exc

    results = [TestCaseResultDTO(**item) for item in raw_results]
    summaries = [TestSuiteSummaryDTO(**item) for item in raw_summaries]
    passed = sum(1 for r in results if r.status == "passed")
    failed = len(results) - passed
    return TestRunResponse(
        success=failed == 0,
        total=len(results),
        passed=passed,
        failed=failed,
        duration_ms=duration_ms,
        suite_summaries=summaries,
        results=results,
    )
