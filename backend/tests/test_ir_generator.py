"""Comprehensive automated tests for Phase 4: Intermediate Code Generation (TAC)."""

import json

from compiler.ir_generator import IRGenerator, IRResult, TACOp
from compiler.lexer import Lexer
from compiler.parser import Parser
from compiler.pipeline import CompilerPipeline, PhaseStatus
from compiler.semantic import SemanticAnalyzer


def _generate_ir(source: str) -> IRResult:
    lex = Lexer(source).tokenize()
    assert lex.ok, f"Unexpected lex error: {lex.diagnostics}"
    syn = Parser(lex.tokens, source).parse()
    assert syn.ok and syn.ast is not None, f"Unexpected syntax error: {syn.diagnostics}"
    sem = SemanticAnalyzer(syn.ast, source).analyze()
    assert sem.ok, f"Unexpected semantic error: {sem.diagnostics}"
    return IRGenerator(sem.ast, sem.symbol_table, source).generate()


def test_global_const_local_vars_and_nested_arithmetic_precedence() -> None:
    src = (
        "const int LIMIT = 10;\n"
        "int g = 1 + 2 * 3;\n"
        "int main() {\n"
        "    int x = LIMIT - g;\n"
        "    x = -x + 4;\n"
        "    return x;\n"
        "}\n"
    )
    ir = _generate_ir(src)
    assert ir.ok is True
    formatted = [i.formatted for i in ir.instructions]

    # Global init emitted in <global> context before main
    global_instrs = [i for i in ir.instructions if i.function_context == "<global>"]
    assert [i.op for i in global_instrs] == [
        TACOp.ASSIGN,  # LIMIT = 10
        TACOp.MUL,     # t1 = 2 * 3
        TACOp.ADD,     # t2 = 1 + t1
        TACOp.ASSIGN,  # g = t2
    ]
    assert formatted[0] == "LIMIT = 10"
    assert formatted[1] == "t1 = 2 * 3"
    assert formatted[2] == "t2 = 1 + t1"
    assert formatted[3] == "g = t2"

    main_instrs = [i for i in ir.instructions if i.function_context == "main"]
    assert main_instrs[0].op == TACOp.FUNC_BEGIN
    assert main_instrs[-1].op == TACOp.FUNC_END
    assert any(i.op == TACOp.NEG and i.operator == "-" for i in main_instrs)


def test_int_to_float_widening_and_comparisons() -> None:
    src = (
        "float scale(float v) {\n"
        "    return v * 2;\n"
        "}\n"
        "int main() {\n"
        "    float f = 5;\n"
        "    bool ok = f >= 3;\n"
        "    float r = scale(4);\n"
        "    if (ok) { print(r); }\n"
        "    return 0;\n"
        "}\n"
    )
    ir = _generate_ir(src)
    ops = [i.op for i in ir.instructions]
    # Widening occurs in: v * 2, float f = 5, f >= 3, scale(4)
    assert ops.count(TACOp.INT_TO_FLOAT) == 4
    assert TACOp.GTE in ops
    assert TACOp.PRINT in ops
    assert TACOp.PRINT_NEWLINE in ops


def test_short_circuit_logical_and_and_or() -> None:
    src = (
        "int main() {\n"
        "    int x = 0;\n"
        "    bool a = (x != 0) && (10 / x > 1);\n"
        "    bool b = (x == 0) || (10 / x > 1);\n"
        "    bool c = !a;\n"
        "    print(a, b, c);\n"
        "    return 0;\n"
        "}\n"
    )
    ir = _generate_ir(src)
    # Short-circuit && and || must emit conditional branches before evaluating RHS DIV
    if_falses = [i for i in ir.instructions if i.op == TACOp.IF_FALSE_GOTO]
    divs = [i for i in ir.instructions if i.op == TACOp.DIV]
    assert len(if_falses) == 2
    assert len(divs) == 2
    assert if_falses[0].index < divs[0].index
    assert if_falses[1].index < divs[1].index
    assert any(i.op == TACOp.NOT for i in ir.instructions)


def test_if_else_and_else_if_control_flow() -> None:
    src = (
        "int sign(int n) {\n"
        "    if (n < 0) {\n"
        "        return -1;\n"
        "    } else if (n == 0) {\n"
        "        return 0;\n"
        "    } else {\n"
        "        return 1;\n"
        "    }\n"
        "}\n"
        "int main() { return sign(5); }\n"
    )
    ir = _generate_ir(src)
    sign_instrs = [i for i in ir.instructions if i.function_context == "sign"]
    labels = {i.arg1 for i in sign_instrs if i.op == TACOp.LABEL}
    branch_targets = {
        i.result for i in sign_instrs if i.op == TACOp.IF_FALSE_GOTO
    } | {
        i.arg1 for i in sign_instrs if i.op == TACOp.GOTO
    }
    assert branch_targets.issubset(labels)
    assert len(labels) == 4  # else1, else2, end2, end1


def test_while_and_for_loops_with_nested_break_and_continue() -> None:
    src = (
        "int main() {\n"
        "    int total = 0;\n"
        "    for (int i = 0; i < 4; i = i + 1) {\n"
        "        if (i == 1) { continue; }\n"
        "        int j = 0;\n"
        "        while (j < 3) {\n"
        "            j = j + 1;\n"
        "            if (j == 2) { break; }\n"
        "            total = total + 1;\n"
        "        }\n"
        "    }\n"
        "    return total;\n"
        "}\n"
    )
    ir = _generate_ir(src)
    main_instrs = [i for i in ir.instructions if i.function_context == "main"]

    # Every label must be unique
    label_names = [i.arg1 for i in main_instrs if i.op == TACOp.LABEL]
    assert len(label_names) == len(set(label_names))

    # Continue inside `for` (line 4) must jump to the for-loop update label, which precedes i = i + 1
    cont_goto = next(i for i in main_instrs if i.op == TACOp.GOTO and i.source_line == 4)
    update_label_idx = next(
        i.index for i in main_instrs if i.op == TACOp.LABEL and i.arg1 == cont_goto.arg1
    )
    # Next assignment after update_label must be `i = t...` (for-loop update), not cond check
    next_assign = next(
        i for i in main_instrs if i.index > update_label_idx and i.op == TACOp.ASSIGN
    )
    assert next_assign.result == "i"

    # Break inside inner `while` (line 8) must jump to inner while's end label (distinct from outer for's end label)
    break_goto = next(i for i in main_instrs if i.op == TACOp.GOTO and i.source_line == 8)
    assert break_goto.arg1 != cont_goto.arg1
    break_label_idx = next(
        i.index for i in main_instrs if i.op == TACOp.LABEL and i.arg1 == break_goto.arg1
    )
    assert break_label_idx < update_label_idx


def test_shadowed_nested_block_variables_disambiguated() -> None:
    src = (
        "int main() {\n"
        "    int x = 10;\n"
        "    {\n"
        "        int x = 20;\n"
        "        print(x);\n"
        "    }\n"
        "    print(x);\n"
        "    return x;\n"
        "}\n"
    )
    ir = _generate_ir(src)
    assigns = [i for i in ir.instructions if i.op == TACOp.ASSIGN]
    assert len(assigns) == 2
    outer_name = assigns[0].result
    inner_name = assigns[1].result
    assert outer_name == "x"
    assert inner_name != outer_name

    prints = [i for i in ir.instructions if i.op == TACOp.PRINT]
    assert prints[0].arg1 == inner_name
    assert prints[1].arg1 == outer_name


def test_recursive_function_calls_and_void_return() -> None:
    src = (
        "void logNum(int v) {\n"
        "    print(v);\n"
        "}\n"
        "int fact(int n) {\n"
        "    if (n <= 1) { return 1; }\n"
        "    return n * fact(n - 1);\n"
        "}\n"
        "int main() {\n"
        "    int f = fact(5);\n"
        "    logNum(f);\n"
        "    return 0;\n"
        "}\n"
    )
    ir = _generate_ir(src)
    assert ir.functions == ["logNum", "fact", "main"]

    log_instrs = [i for i in ir.instructions if i.function_context == "logNum"]
    assert log_instrs[1].op == TACOp.FUNC_PARAM
    assert log_instrs[1].arg1 == "v"
    assert log_instrs[-2].op == TACOp.RETURN
    assert log_instrs[-2].arg1 is None

    # Void call `logNum(f)` has result=None, value-producing `fact(5)` has temp result
    calls = [i for i in ir.instructions if i.op == TACOp.CALL]
    fact_calls = [c for c in calls if c.arg1 == "fact"]
    log_calls = [c for c in calls if c.arg1 == "logNum"]
    assert all(c.result is not None for c in fact_calls)
    assert all(c.result is None for c in log_calls)


def test_tac_json_serialization_and_metadata() -> None:
    src = "int main() {\n    int a = 2 + 3;\n    return a;\n}"
    ir = _generate_ir(src)
    serialized = [i.to_dict() for i in ir.instructions]
    roundtrip = json.loads(json.dumps(serialized))

    add_instr = next(i for i in roundtrip if i["op"] == "ADD")
    assert add_instr["id"].startswith("tac_")
    assert add_instr["arg1"] == "2"
    assert add_instr["arg2"] == "3"
    assert add_instr["result"] == "t1"
    assert add_instr["operator"] == "+"
    assert add_instr["function_context"] == "main"
    assert add_instr["ast_node_id"] is not None
    assert add_instr["source_line"] == 2
    assert add_instr["span"]["line"] == 2
    assert add_instr["formatted"] == "t1 = 2 + 3"


def test_pipeline_integration_and_upstream_error_gating() -> None:
    from compiler.diagnostics import PhaseName
    from compiler.ir_generator import run_ir_generation_phase
    from compiler.lexer import run_lexical_phase
    from compiler.parser import run_syntax_phase
    from compiler.semantic import run_semantic_phase

    pipeline = CompilerPipeline(
        phase_handlers={
            PhaseName.LEXICAL: run_lexical_phase,
            PhaseName.SYNTAX: run_syntax_phase,
            PhaseName.SEMANTIC: run_semantic_phase,
            PhaseName.IR_GENERATION: run_ir_generation_phase,
        },
        allow_partial=True,
    )

    ok_res = pipeline.compile("int main() { int x = 2 + 3; print(x); return 0; }")
    assert ok_res.failed_phase is None
    assert [p.status for p in ok_res.phases[:4]] == [
        PhaseStatus.PASSED,
        PhaseStatus.PASSED,
        PhaseStatus.PASSED,
        PhaseStatus.PASSED,
    ]
    assert [p.status for p in ok_res.phases[4:]] == [PhaseStatus.SKIPPED, PhaseStatus.SKIPPED]
    assert ok_res.phases[3].data is not None
    assert ok_res.phases[3].data["instruction_count"] > 0
    assert ok_res.execution.status == "skipped"

    # Semantic error skips Phase 4..6
    bad_res = pipeline.compile('int main() { int x = "bad"; return 0; }')
    assert bad_res.success is False
    assert [p.status for p in bad_res.phases] == [
        PhaseStatus.PASSED,
        PhaseStatus.PASSED,
        PhaseStatus.FAILED,
        PhaseStatus.SKIPPED,
        PhaseStatus.SKIPPED,
        PhaseStatus.SKIPPED,
    ]
    assert bad_res.phases[3].data is None
    assert bad_res.phases[3].summary == "Stopped: Semantic Analysis failed"
