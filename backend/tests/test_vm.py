"""Comprehensive audit and end-to-end execution tests for LensVM, Codegen, and FastAPI."""

from fastapi.testclient import TestClient

from app.main import app
from compiler.codegen import CodeGenerator, CodegenResult, FunctionMetadata, TargetInstruction, run_codegen_phase
from compiler.diagnostics import PhaseName, SourceSpan, make_diagnostic
from compiler.ir_generator import run_ir_generation_phase
from compiler.lexer import run_lexical_phase
from compiler.optimizer import run_optimization_phase
from compiler.parser import run_syntax_phase
from compiler.pipeline import CompilerPipeline, PhaseOutcome, PhaseStatus
from compiler.semantic import run_semantic_phase
from compiler.vm import LensVM, run_vm_execution


def _run_both(source: str, *, max_steps: int = 10_000, max_memory_slots: int = 1_024):
    pipeline = CompilerPipeline.create_default()
    opt_res = pipeline.compile(
        source, execute=True, optimization_enabled=True, max_steps=max_steps, max_memory_slots=max_memory_slots
    )
    unopt_res = pipeline.compile(
        source, execute=True, optimization_enabled=False, max_steps=max_steps, max_memory_slots=max_memory_slots
    )
    return opt_res, unopt_res


# ---------------------------------------------------------------------------
# End-to-End Execution Tests (Audit §3 Items 1–26)
# ---------------------------------------------------------------------------


def test_e2e_01_02_basic_and_nested_arithmetic() -> None:
    src = (
        "int main() {\n"
        "    int a = 10 + 5;\n"
        "    int b = (a - 3) * (2 + 4) / 3 - 7 % 3;\n"
        "    int c = -b + +2;\n"
        "    print(a, b, c);\n"
        "    return c;\n"
        "}\n"
    )
    # Independent calculation: a = 15; b = (12 * 6) / 3 - 1 = 24 - 1 = 23; c = -23 + 2 = -21
    opt_res, unopt_res = _run_both(src)
    for res in (opt_res, unopt_res):
        assert res.success is True
        assert res.execution.status == "completed"
        assert res.execution.output == "15 23 -21\n"
        assert res.execution.exit_code == -21


def test_e2e_03_04_05_06_conditionals_loops_break_and_continue() -> None:
    src = (
        "int main() {\n"
        "    int total = 0;\n"
        "    int k = 0;\n"
        "    while (k < 4) {\n"
        "        k = k + 1;\n"
        "        if (k == 2) { continue; }\n"
        "        total = total + k * 10;\n"
        "    }\n"
        "    for (int i = 1; i <= 6; i = i + 1) {\n"
        "        if (i % 2 == 0) { continue; }\n"
        "        if (i > 4) { break; }\n"
        "        total = total + i;\n"
        "    }\n"
        "    if (total > 80) {\n"
        "        print(total);\n"
        "    } else {\n"
        "        print(-1);\n"
        "    }\n"
        "    return total;\n"
        "}\n"
    )
    # While: k=1(+10), k=2(skip), k=3(+30), k=4(+40) => 80
    # For: i=1(+1), i=2(skip), i=3(+3), i=4(skip), i=5(break) => +4 => total=84
    opt_res, unopt_res = _run_both(src)
    for res in (opt_res, unopt_res):
        assert res.execution.status == "completed"
        assert res.execution.output == "84\n"
        assert res.execution.exit_code == 84


def test_e2e_07_08_short_circuit_and_and_or_skip_rhs() -> None:
    src = (
        "int rhsCall(int tag) {\n"
        "    print(tag);\n"
        "    return tag;\n"
        "}\n"
        "int main() {\n"
        "    int x = 0;\n"
        "    bool a = (x != 0) && (rhsCall(111) > 0);\n"
        "    bool b = (x == 0) || (rhsCall(222) > 0);\n"
        "    bool c = (x == 0) && (rhsCall(333) > 0);\n"
        "    bool d = (x != 0) || (rhsCall(444) > 0);\n"
        "    print(a, b, c, d);\n"
        "    return 0;\n"
        "}\n"
    )
    # 111 and 222 MUST NOT print; 333 and 444 MUST print.
    opt_res, unopt_res = _run_both(src)
    for res in (opt_res, unopt_res):
        assert res.execution.status == "completed"
        assert res.execution.output == "333\n444\nfalse true true true\n"


def test_e2e_09_10_11_12_params_nested_calls_and_recursive_locals() -> None:
    src = (
        "int ordered(int a, int b, int c, int d) {\n"
        "    return a * 1000 + b * 100 + c * 10 + d;\n"
        "}\n"
        "int fact(int n) {\n"
        "    if (n <= 1) { return 1; }\n"
        "    return n * fact(n - 1);\n"
        "}\n"
        "int fibWithLocals(int n) {\n"
        "    int selfVal = n;\n"
        "    if (selfVal <= 1) { return selfVal; }\n"
        "    int left = fibWithLocals(selfVal - 1);\n"
        "    int right = fibWithLocals(selfVal - 2);\n"
        "    return left + right + selfVal * 0;\n"
        "}\n"
        "int main() {\n"
        "    int ord = ordered(4, 3, 2, 1);\n"
        "    int nested = ordered(fact(3), fibWithLocals(5), 2 + 1, fact(2));\n"
        "    print(ord, nested);\n"
        "    return 0;\n"
        "}\n"
    )
    # ordered(4,3,2,1)=4321; fact(3)=6, fib(5)=5, 3, fact(2)=2 => ordered(6,5,3,2)=6532
    opt_res, unopt_res = _run_both(src)
    for res in (opt_res, unopt_res):
        assert res.execution.status == "completed"
        assert res.execution.output == "4321 6532\n"


def test_e2e_13_14_15_16_shadowed_globals_constants_and_widening() -> None:
    src = (
        "const int BASE = 2 + 3;\n"
        "int g = 10;\n"
        "void addGlobal(int d) { g = g + d; }\n"
        "int main() {\n"
        "    int x = 100;\n"
        "    {\n"
        "        int x = 20;\n"
        "        {\n"
        "            float x = 2.5;\n"
        "            addGlobal(BASE);\n"
        "            print(x);\n"
        "        }\n"
        "        print(x);\n"
        "    }\n"
        "    float widened = x + 0.5;\n"
        "    print(x, g, widened);\n"
        "    return g;\n"
        "}\n"
    )
    opt_res, unopt_res = _run_both(src)
    for res in (opt_res, unopt_res):
        assert res.execution.status == "completed"
        assert res.execution.output == "2.5\n20\n100 15 100.5\n"
        assert res.execution.exit_code == 15


def test_e2e_17_18_19_runtime_arithmetic_traps() -> None:
    pipeline = CompilerPipeline.create_default()

    # 17a: Signed 64-bit overflow (RUN004)
    res_ovf = pipeline.compile(
        "int one() { return 1; }\n"
        "int main() {\n"
        "    int big = 9223372036854775807;\n"
        "    int bad = big + one();\n"
        "    return bad;\n"
        "}"
    )
    assert res_ovf.execution.status == "runtime_error"
    assert res_ovf.execution.runtime_error is not None
    assert res_ovf.execution.runtime_error.code == "RUN004"

    # 17b: Signed 64-bit underflow (RUN004)
    res_unf = pipeline.compile(
        "int one() { return 1; }\n"
        "int main() {\n"
        "    int minVal = -9223372036854775807 - one();\n"
        "    int under = minVal - one();\n"
        "    return under;\n"
        "}"
    )
    assert res_unf.execution.status == "runtime_error"
    assert res_unf.execution.runtime_error is not None
    assert res_unf.execution.runtime_error.code == "RUN004"

    # 18: Runtime division and modulo by zero (RUN001)
    res_div = pipeline.compile(
        "int zero() { return 0; }\nint main() { int d = zero(); return 10 / d; }"
    )
    assert res_div.execution.runtime_error is not None
    assert res_div.execution.runtime_error.code == "RUN001"

    res_mod = pipeline.compile(
        "int zero() { return 0; }\nint main() { int d = zero(); return 10 % d; }"
    )
    assert res_mod.execution.runtime_error is not None
    assert res_mod.execution.runtime_error.code == "RUN001"

    # 19: Non-finite float overflow (RUN005)
    res_inf = pipeline.compile(
        "int main() {\n"
        "    float x = 100000000000000000000.0;\n"
        "    int i = 0;\n"
        "    while (i < 10) { x = x * x; i = i + 1; }\n"
        "    return 0;\n"
        "}"
    )
    assert res_inf.execution.runtime_error is not None
    assert res_inf.execution.runtime_error.code == "RUN005"


def test_e2e_20_21_22_step_call_depth_and_memory_limits() -> None:
    pipeline = CompilerPipeline.create_default()

    # 20: Infinite loop -> RUN002
    res_loop = pipeline.compile(
        "int main() { while (true) { int x = 1; } return 0; }",
        max_steps=150,
    )
    assert res_loop.execution.status == "runtime_error"
    assert res_loop.execution.runtime_error is not None
    assert res_loop.execution.runtime_error.code == "RUN002"

    # 21: Excessive recursion -> RUN003
    res_rec = pipeline.compile(
        "int inf(int n) { return inf(n + 1); }\nint main() { return inf(1); }",
        max_steps=10_000,
    )
    assert res_rec.execution.status == "runtime_error"
    assert res_rec.execution.runtime_error is not None
    assert res_rec.execution.runtime_error.code == "RUN003"

    # 22a: Configurable memory slot limit -> RUN007
    res_mem = pipeline.compile(
        "int rec(int n) {\n"
        "    int a = n; int b = n + 1; int c = n + 2;\n"
        "    if (n <= 0) { return a + b + c; }\n"
        "    return rec(n - 1);\n"
        "}\n"
        "int main() { return rec(10); }\n",
        max_memory_slots=12,
    )
    assert res_mem.execution.status == "runtime_error"
    assert res_mem.execution.runtime_error is not None
    assert res_mem.execution.runtime_error.code == "RUN007"

    # 22b: String allocation growth limit -> RUN007
    res_str = pipeline.compile(
        'int main() {\n'
        '    string s = "0123456789abcdef";\n'
        "    int i = 0;\n"
        "    while (i < 16) {\n"
        "        s = s + s;\n"
        "        i = i + 1;\n"
        "    }\n"
        "    return 0;\n"
        "}\n"
    )
    assert res_str.execution.status == "runtime_error"
    assert res_str.execution.runtime_error is not None
    assert res_str.execution.runtime_error.code == "RUN007"


def test_e2e_23_24_25_26_phase_gating_across_all_error_phases() -> None:
    pipeline = CompilerPipeline.create_default()

    # 23: Lexical failure
    r_lex = pipeline.compile("int main() { int x = 1 @ 2; return 0; }")
    assert r_lex.failed_phase == PhaseName.LEXICAL
    assert [p.status for p in r_lex.phases] == [PhaseStatus.FAILED] + [PhaseStatus.SKIPPED] * 5
    assert r_lex.execution.status == "skipped"

    # 24: Syntax failure
    r_syn = pipeline.compile("int main() { int x = 1 return 0; }")
    assert r_syn.failed_phase == PhaseName.SYNTAX
    assert [p.status for p in r_syn.phases] == [
        PhaseStatus.PASSED, PhaseStatus.FAILED,
        PhaseStatus.SKIPPED, PhaseStatus.SKIPPED, PhaseStatus.SKIPPED, PhaseStatus.SKIPPED,
    ]
    assert r_syn.execution.status == "skipped"

    # 25: Semantic failure
    r_sem = pipeline.compile('int main() { int x = "bad"; return 0; }')
    assert r_sem.failed_phase == PhaseName.SEMANTIC
    assert [p.status for p in r_sem.phases] == [
        PhaseStatus.PASSED, PhaseStatus.PASSED, PhaseStatus.FAILED,
        PhaseStatus.SKIPPED, PhaseStatus.SKIPPED, PhaseStatus.SKIPPED,
    ]
    assert r_sem.execution.status == "skipped"

    # 26: Code-generation failure skips VM execution
    def fail_codegen(source: str, artifact: object, options: dict[str, object]) -> PhaseOutcome:
        diag = make_diagnostic(
            diag_id="cgn_test",
            phase=PhaseName.TARGET_CODEGEN,
            code="CGN001",
            category="Unresolved Branch Label",
            message="Simulated codegen failure",
            span=SourceSpan.point(1, 1, 0),
            source=source,
            explanation="Test gating.",
            suggestion="Fix.",
        )
        return PhaseOutcome(diagnostics=[diag], summary="Codegen failed")

    vm_called = False

    def vm_guard(source: str, artifact: object, max_steps: int) -> ExecutionResult:
        nonlocal vm_called
        vm_called = True
        return run_vm_execution(source, artifact, max_steps)

    gated = CompilerPipeline(
        phase_handlers={
            PhaseName.LEXICAL: run_lexical_phase,
            PhaseName.SYNTAX: run_syntax_phase,
            PhaseName.SEMANTIC: run_semantic_phase,
            PhaseName.IR_GENERATION: run_ir_generation_phase,
            PhaseName.OPTIMIZATION: run_optimization_phase,
            PhaseName.TARGET_CODEGEN: fail_codegen,
        },
        vm_handler=vm_guard,
    )
    r_cgn = gated.compile("int main() { return 0; }")
    assert r_cgn.success is False
    assert r_cgn.failed_phase == PhaseName.TARGET_CODEGEN
    assert r_cgn.phases[5].status == PhaseStatus.FAILED
    assert r_cgn.execution.status == "skipped"
    assert vm_called is False


# ---------------------------------------------------------------------------
# LensVM Structural & Safety Integrity Tests (Audit §2)
# ---------------------------------------------------------------------------


def _run_synthetic_asm(instrs: list[TargetInstruction], entry: int = 0) -> str | None:
    cg = CodegenResult(
        instructions=instrs,
        function_table={"main": FunctionMetadata("main", 0, [], [])},
        label_table={},
        global_slots=[],
        registers_used=["R0"],
        entry_address=entry,
        main_address=0,
    )
    res = LensVM(cg, "").run()
    assert res.status == "runtime_error"
    assert res.runtime_error is not None
    return res.runtime_error.code


def test_vm_rejects_invalid_opcodes_registers_slots_jumps_and_call_metadata() -> None:
    def ins(addr: int, opcode: str, operands: list[str], target: int | None = None) -> TargetInstruction:
        return TargetInstruction(
            address=addr,
            opcode=opcode,
            operands=operands,
            formatted=f"{addr:04d}: {opcode}",
            comment="",
            source_line=1,
            function_context="main",
            target_address=target,
        )

    # Invalid opcode
    assert _run_synthetic_asm([ins(0, "SYS_EXEC", [])]) == "RUN006"
    # Invalid register
    assert _run_synthetic_asm([ins(0, "LOAD_CONST", ["R99", "1"])]) == "RUN006"
    # Missing operands
    assert _run_synthetic_asm([ins(0, "ADD", ["R0", "R1"])]) == "RUN006"
    # Invalid storage slot
    assert _run_synthetic_asm([ins(0, "LOAD", ["R0", "[HEAP:bad]"])]) == "RUN006"
    # Uninitialized slot read
    assert _run_synthetic_asm([ins(0, "LOAD", ["R0", "[GLOBAL:missing]"])]) == "RUN006"
    # Invalid jump destinations (None and out-of-bounds)
    assert _run_synthetic_asm([ins(0, "JMP", ["L_nowhere"], target=None)]) == "RUN006"
    assert _run_synthetic_asm([ins(0, "JMP", ["L_oob"], target=99)]) == "RUN006"
    # Invalid CALL target (not ENTER)
    assert _run_synthetic_asm([ins(0, "CALL", ["main", "0"], target=1), ins(1, "HALT", [])]) == "RUN006"
    # RET on empty call stack
    assert _run_synthetic_asm([ins(0, "RET", [])]) == "RUN006"
    # Missing HALT (falls off instruction stream)
    assert _run_synthetic_asm([ins(0, "LABEL", ["L0"])]) == "RUN006"
    # Invalid entry address
    assert _run_synthetic_asm([ins(0, "HALT", [])], entry=99) == "RUN006"


# ---------------------------------------------------------------------------
# FastAPI Contract Verification (Audit §4)
# ---------------------------------------------------------------------------


def test_api_contract_health_compile_diagnostics_and_gating() -> None:
    client = TestClient(app)

    # 1. GET /api/health
    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    # 2. POST /api/compile — full 6-phase success + execution
    ok_resp = client.post(
        "/api/compile",
        json={
            "source": (
                "const int BASE = 2 + 3;\n"
                "int main() {\n"
                "    int x = BASE * 2;\n"
                "    int dead = 99;\n"
                "    print(x);\n"
                "    return 0;\n"
                "}\n"
            ),
            "execute": True,
            "optimization_enabled": True,
        },
    )
    assert ok_resp.status_code == 200
    data = ok_resp.json()
    assert data["success"] is True
    assert data["failed_phase"] is None
    assert [p["status"] for p in data["phases"]] == ["passed"] * 6
    assert data["diagnostics"] == []

    # Check Phase 4 & 5 & 6 payloads
    ir_data = data["phases"][3]["data"]
    opt_data = data["phases"][4]["data"]
    asm_data = data["phases"][5]["data"]
    assert ir_data["instruction_count"] > opt_data["after_count"]
    assert len(opt_data["original_instructions"]) == opt_data["before_count"]
    assert len(opt_data["instructions"]) == opt_data["after_count"]
    assert len(opt_data["pass_history"]) == opt_data["passes_run"]
    assert "main" in asm_data["function_table"]
    assert asm_data["instruction_count"] == len(asm_data["instructions"])
    assert data["execution"]["status"] == "completed"
    assert data["execution"]["output"] == "10\n"
    assert data["execution"]["exit_code"] == 0
    assert data["execution"]["runtime_error"] is None

    # 3. Runtime failure preserves all 6 passed compile phases and separates runtime_error from compile diagnostics
    rt_resp = client.post(
        "/api/compile",
        json={
            "source": "int z() { return 0; }\nint main() { int d = z(); return 5 / d; }",
            "execute": True,
        },
    )
    assert rt_resp.status_code == 200
    rt_data = rt_resp.json()
    assert rt_data["success"] is True
    assert [p["status"] for p in rt_data["phases"]] == ["passed"] * 6
    assert rt_data["diagnostics"] == []
    assert rt_data["execution"]["status"] == "runtime_error"
    assert rt_data["execution"]["runtime_error"]["phase"] == "runtime"
    assert rt_data["execution"]["runtime_error"]["code"] == "RUN001"

    # 4. Semantic error gates Phases 4..6 and VM execution
    sem_resp = client.post(
        "/api/compile",
        json={"source": 'int main() { int x = "bad"; return 0; }', "execute": True},
    )
    assert sem_resp.status_code == 200
    sem_data = sem_resp.json()
    assert sem_data["success"] is False
    assert sem_data["failed_phase"] == "semantic"
    assert [p["status"] for p in sem_data["phases"]] == [
        "passed", "passed", "failed", "skipped", "skipped", "skipped",
    ]
    assert sem_data["execution"]["status"] == "skipped"
    assert sem_data["diagnostics"][0]["code"] == "SEM003"


def test_int64_min_and_numeric_literal_hardening_e2e() -> None:
    pipeline = CompilerPipeline.create_default()

    # 1. Valid INT64_MIN and INT64_MAX compile & execute under both opt=True and opt=False
    src_bounds = (
        "const int MIN64 = -9223372036854775808;\n"
        "int main() {\n"
        "    int minVar = -9223372036854775808;\n"
        "    int maxVar = 9223372036854775807;\n"
        "    print(MIN64, minVar, maxVar);\n"
        "    return 0;\n"
        "}\n"
    )
    for opt in (True, False):
        r_ok = pipeline.compile(src_bounds, optimization_enabled=opt)
        assert r_ok.success is True
        assert r_ok.execution.status == "completed"
        assert r_ok.execution.exit_code == 0
        assert r_ok.execution.output == "-9223372036854775808 -9223372036854775808 9223372036854775807\n"

    # 2. Spec examples INT64_MIN / -1 and unary -INT64_MIN trap cleanly with RUN004
    for ovf_expr in ("-9223372036854775808 / -1", "--9223372036854775808"):
        for opt in (True, False):
            r_trap = pipeline.compile(
                f"int main() {{ int x = {ovf_expr}; return x; }}",
                optimization_enabled=opt,
            )
            assert r_trap.success is True
            assert r_trap.execution.status == "runtime_error"
            assert r_trap.execution.runtime_error is not None
            assert r_trap.execution.runtime_error.code == "RUN004"

    # 3. Positive 9223372036854775808, below INT64_MIN, binary minus + 9223372036854775808,
    #    5000-digit int, and 400-digit float overflow must all halt before TAC/Codegen/VM
    invalid_cases = [
        ("int main() { int x = 9223372036854775808; return 0; }", PhaseName.LEXICAL, "LEX006"),
        ("int main() { int x = -9223372036854775809; return 0; }", PhaseName.LEXICAL, "LEX006"),
        ("int main() { int x = 10 - 9223372036854775808; return 0; }", PhaseName.SYNTAX, "SYN006"),
        ("int main() { int x = " + ("9" * 5000) + "; return 0; }", PhaseName.LEXICAL, "LEX006"),
        ("int main() { float f = " + ("9" * 400) + ".0; return 0; }", PhaseName.LEXICAL, "LEX006"),
    ]
    for src, expected_phase, expected_code in invalid_cases:
        res = pipeline.compile(src)
        assert res.success is False
        assert res.failed_phase == expected_phase
        assert res.diagnostics[0].code == expected_code
        assert res.execution.status == "skipped"
