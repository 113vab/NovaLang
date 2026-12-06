"""Comprehensive automated tests and semantic equivalence checks for Phase 5: Code Optimization."""

from __future__ import annotations

import json
from typing import Any

import pytest

from compiler.diagnostics import PhaseName, SourceSpan
from compiler.ir_generator import IRGenerator, IRResult, TACInstruction, TACOp, format_tac_instruction
from compiler.lexer import Lexer, run_lexical_phase
from compiler.optimizer import (
    INT64_MAX,
    INT64_MIN,
    OptimizationResult,
    TACOptimizer,
    _c_int_div,
    _c_int_mod,
    parse_tac_literal,
    run_optimization_phase,
)
from compiler.parser import Parser, run_syntax_phase
from compiler.pipeline import CompilerPipeline, ExecutionResult, PhaseOutcome, PhaseStatus
from compiler.semantic import SemanticAnalyzer, run_semantic_phase


def _compile_to_ir(source: str) -> IRResult:
    lex = Lexer(source).tokenize()
    assert lex.ok, lex.diagnostics
    syn = Parser(lex.tokens, source).parse()
    assert syn.ok and syn.ast is not None, syn.diagnostics
    sem = SemanticAnalyzer(syn.ast, source).analyze()
    assert sem.ok, sem.diagnostics
    return IRGenerator(sem.ast, sem.symbol_table, source).generate()


def _optimize(source: str, *, enabled: bool = True) -> OptimizationResult:
    ir = _compile_to_ir(source)
    return TACOptimizer(ir).optimize(enabled=enabled)


def _eval_tac(
    instructions: list[TACInstruction],
    global_symbols: set[str],
    max_steps: int = 5000,
) -> tuple[Any, str, dict[str, Any]]:
    """Test-only reference TAC interpreter to compare unoptimized vs optimized behavior.

    Supports `<global>` preamble and function slices with full arithmetic, comparisons,
    `INT_TO_FLOAT`, `NEG`, `NOT`, `GOTO`, `IF_FALSE_GOTO`, `PARAM`, `CALL` (including recursion),
    `PRINT`, `PRINT_NEWLINE`, `RETURN`, step-limit guard, and runtime ZeroDivisionError.
    Does not model register allocation, memory addresses, or target assembly instructions.
    """
    globals_mem: dict[str, Any] = {}
    fn_bounds: dict[str, tuple[int, int]] = {}
    fn_labels: dict[str, dict[str, int]] = {}
    global_labels: dict[str, int] = {}

    first_fn_idx = len(instructions)
    cur_fn: str | None = None
    cur_start = 0
    for idx, ins in enumerate(instructions):
        if ins.op == TACOp.FUNC_BEGIN and ins.arg1:
            if first_fn_idx == len(instructions):
                first_fn_idx = idx
            cur_fn = ins.arg1
            cur_start = idx
            fn_labels[cur_fn] = {}
        elif ins.op == TACOp.LABEL and ins.arg1:
            if cur_fn is None:
                global_labels[ins.arg1] = idx
            else:
                fn_labels[cur_fn][ins.arg1] = idx
        elif ins.op == TACOp.FUNC_END and cur_fn:
            fn_bounds[cur_fn] = (cur_start, idx)
            cur_fn = None

    output_parts: list[str] = []
    steps = 0

    def resolve(opnd: str | None, locals_mem: dict[str, Any]) -> Any:
        lit = parse_tac_literal(opnd)
        if lit is not None:
            return lit[0]
        assert opnd is not None
        if opnd in locals_mem:
            return locals_mem[opnd]
        return globals_mem[opnd]

    def store(name: str, val: Any, locals_mem: dict[str, Any]) -> None:
        if name in global_symbols:
            globals_mem[name] = val
        else:
            locals_mem[name] = val

    def exec_range(
        start_pc: int,
        end_pc: int,
        labels: dict[str, int],
        args: list[Any],
        locals_mem: dict[str, Any],
    ) -> Any:
        nonlocal steps
        param_queue = list(args)
        pending_params: list[Any] = []
        pc = start_pc
        while pc <= end_pc:
            steps += 1
            if steps > max_steps:
                raise RuntimeError("Step limit exceeded in TAC evaluator")
            ins = instructions[pc]
            if ins.op == TACOp.FUNC_PARAM and ins.arg1:
                locals_mem[ins.arg1] = param_queue.pop(0)
            elif ins.op == TACOp.ASSIGN and ins.result:
                store(ins.result, resolve(ins.arg1, locals_mem), locals_mem)
            elif ins.op == TACOp.INT_TO_FLOAT and ins.result:
                store(ins.result, float(resolve(ins.arg1, locals_mem)), locals_mem)
            elif ins.op == TACOp.NEG and ins.result:
                store(ins.result, -resolve(ins.arg1, locals_mem), locals_mem)
            elif ins.op == TACOp.NOT and ins.result:
                store(ins.result, not resolve(ins.arg1, locals_mem), locals_mem)
            elif ins.op in (
                TACOp.ADD, TACOp.SUB, TACOp.MUL, TACOp.DIV, TACOp.MOD,
                TACOp.EQ, TACOp.NEQ, TACOp.LT, TACOp.LTE, TACOp.GT, TACOp.GTE,
            ) and ins.result:
                a, b = resolve(ins.arg1, locals_mem), resolve(ins.arg2, locals_mem)
                if ins.op == TACOp.ADD:
                    v = a + b
                elif ins.op == TACOp.SUB:
                    v = a - b
                elif ins.op == TACOp.MUL:
                    v = a * b
                elif ins.op == TACOp.DIV:
                    if b == 0:
                        raise ZeroDivisionError("runtime division by zero")
                    v = _c_int_div(a, b) if (isinstance(a, int) and not isinstance(a, bool) and isinstance(b, int) and not isinstance(b, bool)) else a / b
                elif ins.op == TACOp.MOD:
                    if b == 0:
                        raise ZeroDivisionError("runtime modulo by zero")
                    v = _c_int_mod(a, b)
                elif ins.op == TACOp.EQ:
                    v = a == b
                elif ins.op == TACOp.NEQ:
                    v = a != b
                elif ins.op == TACOp.LT:
                    v = a < b
                elif ins.op == TACOp.LTE:
                    v = a <= b
                elif ins.op == TACOp.GT:
                    v = a > b
                else:
                    v = a >= b
                store(ins.result, v, locals_mem)
            elif ins.op == TACOp.GOTO and ins.arg1:
                pc = labels[ins.arg1]
                continue
            elif ins.op == TACOp.IF_FALSE_GOTO and ins.result:
                if not resolve(ins.arg1, locals_mem):
                    pc = labels[ins.result]
                    continue
            elif ins.op == TACOp.PARAM:
                pending_params.append(resolve(ins.arg1, locals_mem))
            elif ins.op == TACOp.CALL and ins.arg1:
                argc = int(ins.arg2 or "0")
                call_args = pending_params[-argc:] if argc else []
                if argc:
                    del pending_params[-argc:]
                ret_val = run_fn(ins.arg1, call_args)
                if ins.result:
                    store(ins.result, ret_val, locals_mem)
            elif ins.op == TACOp.PRINT:
                val = resolve(ins.arg1, locals_mem)
                if isinstance(val, bool):
                    output_parts.append("true" if val else "false")
                else:
                    output_parts.append(str(val))
                output_parts.append(" ")
            elif ins.op == TACOp.PRINT_NEWLINE:
                if output_parts and output_parts[-1] == " ":
                    output_parts.pop()
                output_parts.append("\n")
            elif ins.op == TACOp.RETURN:
                return resolve(ins.arg1, locals_mem) if ins.arg1 is not None else None
            pc += 1
        return None

    def run_fn(name: str, args: list[Any]) -> Any:
        start, end = fn_bounds[name]
        return exec_range(start + 1, end, fn_labels[name], args, {})

    if first_fn_idx > 0:
        exec_range(0, first_fn_idx - 1, global_labels, [], globals_mem)

    exit_code = run_fn("main", [])
    return exit_code, "".join(output_parts), dict(globals_mem)


def test_constant_arithmetic_and_nested_folding() -> None:
    src = (
        "int main() {\n"
        "    int x = (2 + 3) * 4 - 6 / 2;\n"
        "    float f = 1.5 + 2;\n"
        "    int neg = -5;\n"
        "    print(x, f, neg);\n"
        "    return 0;\n"
        "}\n"
    )
    opt = _optimize(src)
    assert opt.after_count < opt.before_count
    assert any(c.technique == "constant_folding" for c in opt.changes)
    # After folding + propagation + DCE, arithmetic ops are gone and PRINT uses constants
    assert not any(i.op in (TACOp.ADD, TACOp.MUL, TACOp.SUB, TACOp.DIV, TACOp.INT_TO_FLOAT, TACOp.NEG) for i in opt.instructions)
    prints = [i.arg1 for i in opt.instructions if i.op == TACOp.PRINT]
    assert prints == ["17", "3.5", "-5"]


def test_constant_comparison_and_logical_folding() -> None:
    src = (
        "int main() {\n"
        "    bool a = 5 > 2;\n"
        "    bool b = !false;\n"
        "    bool c = a && b;\n"
        "    print(c);\n"
        "    return 0;\n"
        "}\n"
    )
    opt = _optimize(src)
    prints = [i.arg1 for i in opt.instructions if i.op == TACOp.PRINT]
    assert prints == ["true"]
    assert _eval_tac(opt.original_instructions, opt.global_symbols) == _eval_tac(opt.instructions, opt.global_symbols)


def test_constant_propagation_and_reassignment_invalidation() -> None:
    src = (
        "int main() {\n"
        "    int x = 10;\n"
        "    int y = x + 5;\n"
        "    x = y + 1;\n"
        "    return x;\n"
        "}\n"
    )
    opt = _optimize(src)
    assert _eval_tac(opt.original_instructions, opt.global_symbols)[:2] == (16, "")
    assert _eval_tac(opt.instructions, opt.global_symbols)[:2] == (16, "")
    # Reassignment invalidates old x=10; final return must be 16
    ret = next(i for i in opt.instructions if i.op == TACOp.RETURN)
    assert ret.arg1 == "16"


def test_branch_constant_folding_and_unreachable_code_elimination() -> None:
    src = (
        "int main() {\n"
        "    if (false) {\n"
        "        print(111);\n"
        "    } else {\n"
        "        print(222);\n"
        "    }\n"
        "    return 0;\n"
        "    print(999);\n"
        "}\n"
    )
    opt = _optimize(src)
    assert any(c.technique == "unreachable_code_elimination" for c in opt.changes)
    printed = [i.arg1 for i in opt.instructions if i.op == TACOp.PRINT]
    assert printed == ["222"]
    assert "111" not in printed and "999" not in printed
    assert _eval_tac(opt.original_instructions, opt.global_symbols) == _eval_tac(opt.instructions, opt.global_symbols)


def test_dead_temporary_and_dead_variable_elimination_preserves_side_effects() -> None:
    src = (
        "int sideEffect(int v) {\n"
        "    print(v);\n"
        "    return v + 1;\n"
        "}\n"
        "int main() {\n"
        "    int dead1 = 123;\n"
        "    int dead2 = 4 + 5;\n"
        "    int ignored = sideEffect(7);\n"
        "    print(99);\n"
        "    return 0;\n"
        "}\n"
    )
    opt = _optimize(src)
    assert any(c.technique == "dead_code_elimination" for c in opt.changes)
    # Dead stores gone
    assert all(i.result not in ("dead1", "dead2") for i in opt.instructions)
    # CALL sideEffect and PRINT 99 and RETURN preserved
    assert any(i.op == TACOp.CALL and i.arg1 == "sideEffect" for i in opt.instructions)
    assert any(i.op == TACOp.PRINT and i.arg1 == "99" for i in opt.instructions)
    assert any(i.op == TACOp.RETURN for i in opt.instructions)
    assert _eval_tac(opt.original_instructions, opt.global_symbols) == _eval_tac(opt.instructions, opt.global_symbols)


def test_loop_control_flow_and_shadowed_variables_semantic_equivalence() -> None:
    src = (
        "int g = 1;\n"
        "void bumpGlobal() {\n"
        "    g = g + 2;\n"
        "}\n"
        "int main() {\n"
        "    int x = 100;\n"
        "    int sum = 0;\n"
        "    for (int i = 0; i < 6; i = i + 1) {\n"
        "        if (i == 2) { continue; }\n"
        "        int j = 0;\n"
        "        while (j < 2) {\n"
        "            j = j + 1;\n"
        "            sum = sum + i + j;\n"
        "            if (i == 4 && j == 1) { break; }\n"
        "        }\n"
        "    }\n"
        "    {\n"
        "        int x = 5;\n"
        "        bumpGlobal();\n"
        "        print(x, g);\n"
        "    }\n"
        "    print(x, sum, g);\n"
        "    return sum + g;\n"
        "}\n"
    )
    opt = _optimize(src)
    orig_out = _eval_tac(opt.original_instructions, opt.global_symbols)
    opt_out = _eval_tac(opt.instructions, opt.global_symbols)
    assert orig_out == opt_out
    assert orig_out[1] == "5 3\n100 35 3\n"


def test_global_mutation_across_call_not_wrongly_propagated() -> None:
    src = (
        "int g = 10;\n"
        "void mutate() { g = 99; }\n"
        "int main() {\n"
        "    g = 10;\n"
        "    mutate();\n"
        "    return g;\n"
        "}\n"
    )
    opt = _optimize(src)
    assert _eval_tac(opt.original_instructions, opt.global_symbols)[:2] == (99, "")
    assert _eval_tac(opt.instructions, opt.global_symbols)[:2] == (99, "")


def test_runtime_division_and_modulo_by_zero_not_eliminated_or_folded() -> None:
    src = (
        "int main() {\n"
        "    int d = 0;\n"
        "    int q = 10 / d;\n"
        "    return 0;\n"
        "}\n"
    )
    opt = _optimize(src)
    # DIV must NOT be folded or eliminated because divisor evaluates to 0 at runtime
    assert any(i.op == TACOp.DIV for i in opt.instructions)


def test_function_boundary_isolation() -> None:
    src = (
        "int f1() { int a = 7; return a; }\n"
        "int f2(int a) { return a + 1; }\n"
        "int main() { return f1() + f2(3); }\n"
    )
    opt = _optimize(src)
    assert _eval_tac(opt.original_instructions, opt.global_symbols)[:2] == (11, "")
    assert _eval_tac(opt.instructions, opt.global_symbols)[:2] == (11, "")


def test_optimization_disabled_and_json_serialization() -> None:
    src = "const int BASE = 2 + 3;\nint main() { int x = BASE * 2; int dead = 9; print(x); return 0; }\n"
    disabled = _optimize(src, enabled=False)
    assert disabled.enabled is False
    assert disabled.passes_run == 0
    assert disabled.changes == []
    assert disabled.before_count == disabled.after_count
    assert [i.formatted for i in disabled.instructions] == [
        i.formatted for i in disabled.original_instructions
    ]

    enabled = _optimize(src, enabled=True)
    payload = json.loads(json.dumps(enabled.to_dict()))
    assert payload["enabled"] is True
    assert payload["after_count"] < payload["before_count"]
    assert payload["passes_run"] >= 1
    assert len(payload["original_instructions"]) == payload["before_count"]
    assert len(payload["instructions"]) == payload["after_count"]
    assert len(payload["pass_history"]) == payload["passes_run"]


def test_pipeline_integration_and_gating() -> None:
    pipeline = CompilerPipeline(
        phase_handlers={
            PhaseName.LEXICAL: run_lexical_phase,
            PhaseName.SYNTAX: run_syntax_phase,
            PhaseName.SEMANTIC: run_semantic_phase,
            PhaseName.IR_GENERATION: lambda s, a, o: PhaseOutcome(artifact=_compile_to_ir(s)),
            PhaseName.OPTIMIZATION: run_optimization_phase,
        },
        allow_partial=True,
    )
    res = pipeline.compile(
        "const int BASE = 2 + 3;\nint main() { int x = BASE * 2; int unused = 99; print(x); return 0; }"
    )
    assert res.failed_phase is None
    assert [p.status for p in res.phases[:5]] == [
        PhaseStatus.PASSED,
        PhaseStatus.PASSED,
        PhaseStatus.PASSED,
        PhaseStatus.PASSED,
        PhaseStatus.PASSED,
    ]
    assert res.phases[5].status == PhaseStatus.SKIPPED
    assert res.phases[5].data is None
    assert res.execution.status == "skipped"
    opt_data = res.phases[4].data
    assert opt_data is not None
    assert opt_data["after_count"] < opt_data["before_count"]

    # Phase 5 failure skips Phase 6 and VM
    def fail_opt(source: str, artifact: object, options: dict[str, object]) -> PhaseOutcome:
        from compiler.diagnostics import SourceSpan, make_diagnostic
        diag = make_diagnostic(
            diag_id="opt_1",
            phase=PhaseName.OPTIMIZATION,
            code="OPT001",
            category="Optimization Error",
            message="Simulated optimization failure",
            span=SourceSpan.point(1, 1, 0),
            source=source,
            explanation="Test gating.",
            suggestion="Fix.",
        )
        return PhaseOutcome(diagnostics=[diag], summary="Optimization failed")

    vm_called = False

    def vm_guard(source: str, target: object, max_steps: int) -> ExecutionResult:
        nonlocal vm_called
        vm_called = True
        return ExecutionResult(executed=True, status="completed")

    gated_pipeline = CompilerPipeline(
        phase_handlers={
            PhaseName.LEXICAL: run_lexical_phase,
            PhaseName.SYNTAX: run_syntax_phase,
            PhaseName.SEMANTIC: run_semantic_phase,
            PhaseName.IR_GENERATION: lambda s, a, o: PhaseOutcome(artifact=_compile_to_ir(s)),
            PhaseName.OPTIMIZATION: fail_opt,
            PhaseName.TARGET_CODEGEN: lambda s, a, o: (_ for _ in ()).throw(AssertionError("Phase 6 ran!")),
        },
        vm_handler=vm_guard,
    )
    gated_res = gated_pipeline.compile("int main() { return 0; }")
    assert gated_res.success is False
    assert gated_res.failed_phase == PhaseName.OPTIMIZATION
    assert gated_res.phases[5].status == PhaseStatus.SKIPPED
    assert vm_called is False


# ---------------------------------------------------------------------------
# Audit Regression Tests (Sections 1–5)
# ---------------------------------------------------------------------------


def _mk_tac(
    idx: int,
    op: TACOp,
    *,
    arg1: str | None = None,
    arg2: str | None = None,
    result: str | None = None,
    operator: str | None = None,
    ctx: str = "main",
    vtype: str | None = None,
) -> TACInstruction:
    return TACInstruction(
        index=idx,
        id=f"tac_{idx + 1:04d}",
        op=op,
        arg1=arg1,
        arg2=arg2,
        result=result,
        operator=operator,
        function_context=ctx,
        ast_node_id=None,
        span=SourceSpan.point(1, 1, 0),
        source_line=1,
        value_type=vtype,
        formatted=format_tac_instruction(op, arg1, arg2, result, operator),
    )


def test_uce_cfg_reachability_eliminates_unreachable_loops_and_islands() -> None:
    """Audit §1: Unreachable blocks containing internal loops/jumps must be removed by CFG reachability."""
    src = (
        "int helper(int k) {\n"
        "    return k + 1;\n"
        "}\n"
        "int classify(int a, int b) {\n"
        "    if (a > 0) {\n"
        "        if (b > 0) {\n"
        "            return 1;\n"
        "        } else {\n"
        "            return 2;\n"
        "        }\n"
        "    } else {\n"
        "        return 3;\n"
        "    }\n"
        "}\n"
        "int main() {\n"
        "    int c = classify(1, -1);\n"
        "    print(c);\n"
        "    if (true) {\n"
        "        return 1;\n"
        "    }\n"
        "    while (true) {\n"
        "        print(777);\n"
        "    }\n"
        "    return 0;\n"
        "}\n"
    )
    opt = _optimize(src)
    # The unreachable `while (true) { print(777); }` loop has internal GOTO back-edge;
    # CFG reachability must eliminate the entire unreachable loop and dead return 0.
    assert not any(i.op == TACOp.PRINT and i.arg1 == "777" for i in opt.instructions)
    main_returns = [i for i in opt.instructions if i.function_context == "main" and i.op == TACOp.RETURN]
    assert [r.arg1 for r in main_returns] == ["1"]
    # Nested conditional destinations in classify() and uncalled helper() must remain intact
    classify_returns = [
        i.arg1 for i in opt.instructions if i.function_context == "classify" and i.op == TACOp.RETURN
    ]
    assert classify_returns == ["1", "2", "3"]
    assert any(i.op == TACOp.FUNC_BEGIN and i.arg1 == "helper" for i in opt.instructions)
    assert any(i.op == TACOp.FUNC_END and i.arg1 == "helper" for i in opt.instructions)
    assert _eval_tac(opt.original_instructions, opt.global_symbols) == _eval_tac(
        opt.instructions, opt.global_symbols
    )


def test_uce_cfg_direct_synthetic_unreachable_island_and_label_integrity() -> None:
    """Audit §1 Cases 1, 2, 3, 7, 8: Unreachable label islands and GOTO -> dead label chains."""
    instrs = [
        _mk_tac(0, TACOp.FUNC_BEGIN, arg1="f1", ctx="f1"),
        _mk_tac(1, TACOp.GOTO, arg1="L_live", ctx="f1"),
        _mk_tac(2, TACOp.LABEL, arg1="L_dead1", ctx="f1"),
        _mk_tac(3, TACOp.IF_FALSE_GOTO, arg1="true", result="L_dead2", ctx="f1"),
        _mk_tac(4, TACOp.GOTO, arg1="L_dead1", ctx="f1"),
        _mk_tac(5, TACOp.LABEL, arg1="L_dead2", ctx="f1"),
        _mk_tac(6, TACOp.PRINT, arg1="999", ctx="f1"),
        _mk_tac(7, TACOp.LABEL, arg1="L_live", ctx="f1"),
        _mk_tac(8, TACOp.RETURN, arg1="5", ctx="f1"),
        _mk_tac(9, TACOp.LABEL, arg1="L_after_ret", ctx="f1"),
        _mk_tac(10, TACOp.PRINT, arg1="888", ctx="f1"),
        _mk_tac(11, TACOp.FUNC_END, arg1="f1", ctx="f1"),
        _mk_tac(12, TACOp.FUNC_BEGIN, arg1="main", ctx="main"),
        _mk_tac(13, TACOp.CALL, arg1="f1", arg2="0", result="t1", ctx="main"),
        _mk_tac(14, TACOp.RETURN, arg1="t1", ctx="main"),
        _mk_tac(15, TACOp.FUNC_END, arg1="main", ctx="main"),
    ]
    ir = IRResult(instructions=instrs, functions=["f1", "main"])
    opt = TACOptimizer(ir).optimize(enabled=True)

    f1_ops = [i.formatted for i in opt.instructions if i.function_context == "f1"]
    assert f1_ops == ["FUNC_BEGIN f1", "RETURN 5", "FUNC_END f1"]

    # Every remaining jump target in any function must resolve to a label in the same function
    for fn in opt.functions:
        fn_instrs = [i for i in opt.instructions if i.function_context == fn]
        labels = {i.arg1 for i in fn_instrs if i.op == TACOp.LABEL}
        for i in fn_instrs:
            if i.op == TACOp.GOTO:
                assert i.arg1 in labels
            elif i.op == TACOp.IF_FALSE_GOTO:
                assert i.result in labels

    assert _eval_tac(opt.original_instructions, opt.global_symbols) == _eval_tac(
        opt.instructions, opt.global_symbols
    )


def test_constant_propagation_sound_across_branches_loops_and_recursion() -> None:
    """Audit §2: Conservative propagation across branch joins, loop back-edges, and recursion."""
    src = (
        "const int C = 4;\n"
        "int g = 1;\n"
        "int rec(int n) {\n"
        "    if (n <= 0) { return 0; }\n"
        "    g = g + 1;\n"
        "    return n + rec(n - 1);\n"
        "}\n"
        "int main() {\n"
        "    int x = 10;\n"
        "    int y = 0;\n"
        "    if (rec(2) > 1) {\n"
        "        x = 20;\n"
        "    } else {\n"
        "        x = 30;\n"
        "    }\n"
        "    int i = 0;\n"
        "    while (i < C) {\n"
        "        y = y + x + i;\n"
        "        i = i + 1;\n"
        "    }\n"
        "    print(x, y, g);\n"
        "    return y;\n"
        "}\n"
    )
    opt = _optimize(src)
    orig = _eval_tac(opt.original_instructions, opt.global_symbols)
    after = _eval_tac(opt.instructions, opt.global_symbols)
    assert orig[:2] == after[:2]
    assert orig[0] == 86
    assert orig[1] == "20 86 3\n"
    assert orig[2]["g"] == after[2]["g"] == 3


def test_constant_folding_exact_64bit_boundaries_and_c_div_mod() -> None:
    """Audit §3: Exact 64-bit integer division/modulo, overflow guard, and float/string folding."""
    assert _c_int_div(9_223_372_036_854_775_807, 3) == 3_074_457_345_618_258_602
    assert _c_int_div(-7, 2) == -3
    assert _c_int_mod(-7, 2) == -1
    assert _c_int_div(7, -2) == -3
    assert _c_int_mod(7, -2) == 1

    instrs = [
        _mk_tac(0, TACOp.FUNC_BEGIN, arg1="main"),
        _mk_tac(1, TACOp.ADD, arg1=str(INT64_MAX), arg2="1", result="t_ovf", operator="+", vtype="int"),
        _mk_tac(2, TACOp.NEG, arg1=str(INT64_MIN), result="t_neg_min", operator="-", vtype="int"),
        _mk_tac(3, TACOp.DIV, arg1=str(INT64_MAX), arg2="3", result="t_div64", operator="/", vtype="int"),
        _mk_tac(4, TACOp.DIV, arg1="-7", arg2="2", result="t_neg_div", operator="/", vtype="int"),
        _mk_tac(5, TACOp.MOD, arg1="-7", arg2="2", result="t_neg_mod", operator="%", vtype="int"),
        _mk_tac(6, TACOp.ADD, arg1='"hi"', arg2='"!"', result="t_str", operator="+", vtype="string"),
        _mk_tac(7, TACOp.DIV, arg1="1.0", arg2="0.0", result="t_fzero", operator="/", vtype="float"),
        _mk_tac(8, TACOp.PRINT, arg1="t_ovf"),
        _mk_tac(9, TACOp.PRINT, arg1="t_neg_min"),
        _mk_tac(10, TACOp.PRINT, arg1="t_div64"),
        _mk_tac(11, TACOp.PRINT, arg1="t_neg_div"),
        _mk_tac(12, TACOp.PRINT, arg1="t_neg_mod"),
        _mk_tac(13, TACOp.PRINT, arg1="t_str"),
        _mk_tac(14, TACOp.PRINT, arg1="t_fzero"),
        _mk_tac(15, TACOp.PRINT_NEWLINE),
        _mk_tac(16, TACOp.RETURN, arg1="0"),
        _mk_tac(17, TACOp.FUNC_END, arg1="main"),
    ]
    ir = IRResult(instructions=instrs, functions=["main"])
    opt = TACOptimizer(ir).optimize(enabled=True)

    ops = [i.op for i in opt.instructions]
    assert TACOp.ADD in ops  # t_ovf kept
    assert TACOp.NEG in ops  # t_neg_min kept
    assert TACOp.DIV in ops  # t_fzero kept

    prints = [i.arg1 for i in opt.instructions if i.op == TACOp.PRINT]
    assert "3074457345618258602" in prints
    assert "-3" in prints
    assert "-1" in prints
    assert '"hi!"' in prints


def test_global_short_circuit_dce_and_runtime_equivalence() -> None:
    """Audit §4 & §5: Global short-circuit &&/|| preserved under CFG DCE, and runtime trap preserved."""
    src_global = (
        "int seed() { return 5; }\n"
        "int a = seed();\n"
        "bool ok = (a > 0) && (a < 10);\n"
        "int main() {\n"
        "    print(ok);\n"
        "    return 0;\n"
        "}\n"
    )
    opt_g = _optimize(src_global)
    assert _eval_tac(opt_g.original_instructions, opt_g.global_symbols) == _eval_tac(
        opt_g.instructions, opt_g.global_symbols
    )
    assert _eval_tac(opt_g.instructions, opt_g.global_symbols)[1] == "true\n"

    src_short_circuit = (
        "int main() {\n"
        "    int x = 0;\n"
        "    bool safe = (x != 0) && (10 / x > 1);\n"
        "    print(safe);\n"
        "    return 0;\n"
        "}\n"
    )
    opt_sc = _optimize(src_short_circuit)
    assert _eval_tac(opt_sc.original_instructions, opt_sc.global_symbols) == _eval_tac(
        opt_sc.instructions, opt_sc.global_symbols
    )

    src_trap = (
        "int denom() { return 0; }\n"
        "int main() {\n"
        "    int d = denom();\n"
        "    int q = 10 / d;\n"
        "    return 0;\n"
        "}\n"
    )
    opt_trap = _optimize(src_trap)
    with pytest.raises(ZeroDivisionError):
        _eval_tac(opt_trap.original_instructions, opt_trap.global_symbols)
    with pytest.raises(ZeroDivisionError):
        _eval_tac(opt_trap.instructions, opt_trap.global_symbols)
