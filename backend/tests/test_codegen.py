"""Comprehensive automated tests for Phase 6: LensASM Target Code Generation."""

import json

from compiler.codegen import CodeGenerator, CodegenResult
from compiler.diagnostics import PhaseName, SourceSpan
from compiler.ir_generator import IRGenerator, TACInstruction, TACOp
from compiler.lexer import Lexer
from compiler.optimizer import OptimizationResult, TACOptimizer
from compiler.parser import Parser
from compiler.semantic import SemanticAnalyzer


def _compile_to_codegen(source: str, *, optimize: bool = True) -> CodegenResult:
    lex = Lexer(source).tokenize()
    assert lex.ok, lex.diagnostics
    syn = Parser(lex.tokens, source).parse()
    assert syn.ok and syn.ast is not None, syn.diagnostics
    sem = SemanticAnalyzer(syn.ast, source).analyze()
    assert sem.ok, sem.diagnostics
    ir = IRGenerator(sem.ast, sem.symbol_table, source).generate()
    opt = TACOptimizer(ir).optimize(enabled=optimize)
    return CodeGenerator(opt, source).generate()


def test_codegen_lowers_globals_bootstrap_and_functions() -> None:
    src = (
        "int g = 4;\n"
        "int add(int a, int b) {\n"
        "    return a + b;\n"
        "}\n"
        "int main() {\n"
        "    int r = add(g, 6);\n"
        "    print(r);\n"
        "    return r;\n"
        "}\n"
    )
    cg = _compile_to_codegen(src, optimize=True)
    assert cg.ok is True
    assert cg.entry_address == 0
    assert cg.main_address is not None
    assert "add" in cg.function_table and "main" in cg.function_table
    assert cg.function_table["add"].params == ["a", "b"]

    opcodes = [ins.opcode for ins in cg.instructions]
    assert "CALL" in opcodes
    assert "HALT" in opcodes
    halt_idx = opcodes.index("HALT")
    assert cg.instructions[halt_idx - 1].opcode == "CALL"
    assert cg.instructions[halt_idx - 1].target_address == cg.main_address
    assert "g" in cg.global_slots


def test_codegen_covers_all_operators_widening_and_control_flow() -> None:
    src = (
        "int main() {\n"
        "    int a = 7;\n"
        "    int b = -a;\n"
        "    float f = b / 2.0;\n"
        "    int m = a % 3;\n"
        "    bool flag = !(a == m) && (f < 0.0);\n"
        "    if (flag) {\n"
        '        print("yes", f);\n'
        "    } else {\n"
        '        print("no");\n'
        "    }\n"
        "    return 0;\n"
        "}\n"
    )
    cg = _compile_to_codegen(src, optimize=False)
    assert cg.ok is True
    opcodes = {ins.opcode for ins in cg.instructions}
    assert {
        "LOAD_CONST", "LOAD", "STORE", "NEG", "NOT", "I2F",
        "DIV", "MOD", "CMP_EQ", "CMP_LT", "JZ", "JMP",
        "LABEL", "OUT", "OUT_NL", "ENTER", "LEAVE", "RET", "HALT",
    }.issubset(opcodes)

    for ins in cg.instructions:
        if ins.opcode in ("JMP", "JZ", "CALL"):
            assert ins.target_address is not None
            assert 0 <= ins.target_address < len(cg.instructions)


def test_codegen_nested_calls_multiple_params_recursion_and_shadowed_slots() -> None:
    src = (
        "int mix(int a, int b, int c) {\n"
        "    return a * 100 + b * 10 + c;\n"
        "}\n"
        "int fact(int n) {\n"
        "    int local = n;\n"
        "    if (local <= 1) { return 1; }\n"
        "    return local * fact(local - 1);\n"
        "}\n"
        "int main() {\n"
        "    int x = 1;\n"
        "    {\n"
        "        int x = 2;\n"
        "        {\n"
        "            int x = 3;\n"
        "            print(x);\n"
        "        }\n"
        "        print(x);\n"
        "    }\n"
        "    int r = mix(fact(3), mix(1, 2, 3), x);\n"
        "    print(r);\n"
        "    return 0;\n"
        "}\n"
    )
    cg = _compile_to_codegen(src, optimize=False)
    assert cg.ok is True
    assert cg.function_table["mix"].params == ["a", "b", "c"]

    # Shadowed variables in main must get three distinct FP slots
    main_slots = cg.function_table["main"].local_slots
    x_slots = [s for s in main_slots if s == "x" or s.startswith("x$")]
    assert len(x_slots) == 3

    # Source spans and TAC references preserved on non-bootstrap instructions
    non_boot = [i for i in cg.instructions if i.function_context != "<bootstrap>"]
    assert all(i.tac_id is not None for i in non_boot)
    assert all(i.source_line >= 1 for i in non_boot)
    assert all(i.span is not None for i in non_boot)


def test_codegen_json_serialization_preserves_metadata() -> None:
    src = "int main() { int x = 1 + 2; print(x); return 0; }"
    cg = _compile_to_codegen(src, optimize=False)
    payload = json.loads(json.dumps(cg.to_dict()))
    assert payload["instruction_count"] == len(cg.instructions)
    assert payload["main_address"] == cg.main_address
    assert "R0" in payload["registers_used"]
    assert "RET" in payload["registers_used"]
    assert payload["instructions"][0]["address"] == 0
    assert "formatted" in payload["instructions"][0]


def _mk_tac(
    idx: int,
    op: TACOp,
    *,
    arg1: str | None = None,
    arg2: str | None = None,
    result: str | None = None,
    ctx: str = "main",
) -> TACInstruction:
    return TACInstruction(
        index=idx,
        id=f"tac_{idx + 1:04d}",
        op=op,
        arg1=arg1,
        arg2=arg2,
        result=result,
        operator=None,
        function_context=ctx,
        ast_node_id=None,
        span=SourceSpan.point(1, 1, 0),
        source_line=1,
        value_type="int",
        formatted=f"{op.value}",
    )


def test_codegen_reports_unresolved_label_unknown_fn_duplicates_and_malformed_tac() -> None:
    bad_tac = [
        _mk_tac(0, TACOp.FUNC_BEGIN, arg1="main"),
        _mk_tac(1, TACOp.GOTO, arg1="L_missing"),
        _mk_tac(2, TACOp.CALL, arg1="noSuchFn", arg2="0", result="t1"),
        _mk_tac(3, TACOp.LABEL, arg1="L_dup"),
        _mk_tac(4, TACOp.LABEL, arg1="L_dup"),
        _mk_tac(5, TACOp.ASSIGN, arg1=None, result="x"),  # malformed TAC operands
        _mk_tac(6, TACOp.FUNC_END, arg1="main"),
        _mk_tac(7, TACOp.FUNC_BEGIN, arg1="main"),  # duplicate function
        _mk_tac(8, TACOp.FUNC_END, arg1="main"),
    ]
    opt_stub = OptimizationResult(
        enabled=True,
        original_instructions=bad_tac,
        instructions=bad_tac,
        functions=["main"],
        global_symbols=set(),
        const_symbols=set(),
        changes=[],
        pass_history=[],
        passes_run=0,
        before_count=len(bad_tac),
        after_count=len(bad_tac),
        reduction_percent=0.0,
    )
    cg = CodeGenerator(opt_stub, "int main() { return 0; }").generate()
    assert cg.ok is False
    codes = [d.code for d in cg.diagnostics]
    assert "CGN001" in codes
    assert "CGN002" in codes
    assert "CGN003" in codes
    assert "CGN004" in codes
    assert all(d.phase == PhaseName.TARGET_CODEGEN for d in cg.diagnostics)
