"""Comprehensive automated tests for Phase 3: Semantic Analysis & Symbol Table."""

import json

from compiler.ast_nodes import BinaryExpr, CallExpr, FunctionDecl, IdentifierExpr, VarDecl
from compiler.diagnostics import PhaseName, Severity
from compiler.lexer import Lexer, run_lexical_phase
from compiler.parser import Parser, run_syntax_phase
from compiler.pipeline import CompilerPipeline, ExecutionResult, PhaseOutcome, PhaseStatus
from compiler.semantic import SemanticAnalyzer, SemanticResult, run_semantic_phase


def _analyze(source: str) -> SemanticResult:
    lex = Lexer(source).tokenize()
    assert lex.ok, f"Unexpected lex error: {lex.diagnostics}"
    syn = Parser(lex.tokens, source).parse()
    assert syn.ok and syn.ast is not None, f"Unexpected syntax error: {syn.diagnostics}"
    return SemanticAnalyzer(syn.ast, source).analyze()


def test_valid_program_widening_recursion_and_annotations() -> None:
    src = (
        "const int BASE = 2 + 3;\n"
        "int factorial(int n) {\n"
        "    if (n <= 1) {\n"
        "        return 1;\n"
        "    }\n"
        "    return n * factorial(n - 1);\n"
        "}\n"
        "int main() {\n"
        "    float ratio = BASE / 2.0;\n"
        "    float widened = BASE;\n"
        "    int f = factorial(BASE);\n"
        '    string label = "ok" + "!";\n'
        "    print(label, ratio, widened, f);\n"
        "    return 0;\n"
        "}\n"
    )
    res = _analyze(src)
    assert res.ok is True
    assert res.diagnostics == []

    # Check SymbolTable const_value tracking & serialization
    sym_dict = res.symbol_table.to_dict()
    assert json.loads(json.dumps(sym_dict))["scope_count"] >= 4
    base_entry = res.symbol_table.global_scope.symbols["BASE"]
    assert base_entry.kind == "constant"
    assert base_entry.const_value == 5

    # Check AST annotations (inferred_type and symbol_id)
    fn_fact = res.ast.declarations[1]
    assert isinstance(fn_fact, FunctionDecl)
    assert fn_fact.inferred_type == "int"
    assert fn_fact.symbol_id is not None

    fn_main = res.ast.declarations[2]
    assert isinstance(fn_main, FunctionDecl)
    ratio_decl = fn_main.body.statements[0]
    assert isinstance(ratio_decl, VarDecl)
    assert ratio_decl.inferred_type == "float"
    assert isinstance(ratio_decl.initializer, BinaryExpr)
    assert ratio_decl.initializer.inferred_type == "float"

    f_decl = fn_main.body.statements[2]
    assert isinstance(f_decl, VarDecl)
    assert isinstance(f_decl.initializer, CallExpr)
    assert f_decl.initializer.inferred_type == "int"
    assert f_decl.initializer.symbol_id == fn_fact.symbol_id


def test_nested_scope_lookup_and_variable_shadowing() -> None:
    src = (
        "int main() {\n"
        "    int x = 10;\n"
        "    float result = 0.0;\n"
        "    {\n"
        "        float x = 2.5;\n"
        "        result = x;\n"
        "    }\n"
        "    int y = x + 1;\n"
        "    for (int i = 0; i < 3; i = i + 1) {\n"
        "        int x = i;\n"
        "        y = y + x;\n"
        "    }\n"
        "    return y;\n"
        "}\n"
    )
    res = _analyze(src)
    assert res.ok is True
    assert res.diagnostics == []

    # Outer x must be int; inner block x must be float; for-body x must be int
    scopes = res.symbol_table.scopes
    x_entries = [s.symbols["x"] for s in scopes if "x" in s.symbols]
    assert len(x_entries) == 3
    assert [e.data_type for e in x_entries] == ["int", "float", "int"]
    assert len({e.symbol_id for e in x_entries}) == 3


def test_duplicate_declarations_same_scope() -> None:
    src = (
        "int g = 1;\n"
        "int g = 2;\n"
        "int foo(int a, int a) { return a; }\n"
        "int main() {\n"
        "    int x = 1;\n"
        "    int x = 2;\n"
        "    return x;\n"
        "}\n"
    )
    res = _analyze(src)
    assert res.ok is False
    assert [d.code for d in res.diagnostics] == ["SEM001", "SEM001", "SEM001"]
    assert all(d.phase == PhaseName.SEMANTIC for d in res.diagnostics)


def test_undeclared_identifiers_in_expr_assign_and_call() -> None:
    src = (
        "int main() {\n"
        "    z = 5;\n"
        "    int a = unknownVar + 1;\n"
        "    missingFn();\n"
        "    return 0;\n"
        "}\n"
    )
    res = _analyze(src)
    assert res.ok is False
    assert [d.code for d in res.diagnostics] == ["SEM002", "SEM002", "SEM002"]


def test_initialization_tracking_and_branch_flow() -> None:
    # Uninitialized variable read directly
    r1 = _analyze("int main() {\n    int x;\n    return x;\n}")
    assert r1.ok is False
    assert [d.code for d in r1.diagnostics] == ["SEM005"]

    # Assigned only in `if` without `else` is still unsafe after `if`
    r2 = _analyze(
        "int main() {\n"
        "    int x;\n"
        "    if (true) { x = 5; }\n"
        "    return x;\n"
        "}"
    )
    assert r2.ok is False
    assert [d.code for d in r2.diagnostics] == ["SEM005"]

    # Assigned in BOTH `if` and `else` is safely initialized afterwards
    r3 = _analyze(
        "int main() {\n"
        "    int x;\n"
        "    if (true) { x = 5; } else { x = 10; }\n"
        "    return x;\n"
        "}"
    )
    assert r3.ok is True


def test_constant_reassignment_rejected() -> None:
    src = "int main() {\n    const int MAX = 10;\n    MAX = 20;\n    return MAX;\n}"
    res = _analyze(src)
    assert res.ok is False
    assert [d.code for d in res.diagnostics] == ["SEM004"]


def test_type_mismatch_and_operator_rules() -> None:
    src = (
        "void logMsg() { return; }\n"
        "int main() {\n"
        '    int x = "hello";\n'
        "    int narrow = 3.14;\n"
        "    if (1) { print(1); }\n"
        "    while (2.5) { print(2); }\n"
        "    float m = 5.0 % 2;\n"
        "    bool b = !1;\n"
        "    int neg = -true;\n"
        '    string bad = "a" + 1;\n'
        "    bool cmp = true < false;\n"
        "    int v = logMsg();\n"
        "    return 0;\n"
        "}\n"
    )
    res = _analyze(src)
    assert res.ok is False
    assert len(res.diagnostics) == 10
    assert all(d.code == "SEM003" for d in res.diagnostics)


def test_function_call_validation_errors() -> None:
    src = (
        "int add(int a, float b) { return a; }\n"
        "int main() {\n"
        "    int x = 5;\n"
        "    int r1 = x(1);\n"
        "    int r2 = add(1);\n"
        '    int r3 = add(1, "bad");\n'
        "    return 0;\n"
        "}\n"
    )
    res = _analyze(src)
    assert res.ok is False
    assert [d.code for d in res.diagnostics] == ["SEM006", "SEM006", "SEM006"]


def test_return_type_and_missing_return_path_checks() -> None:
    # Return value in void function & wrong return type
    r1 = _analyze(
        "void f1() { return 5; }\n"
        "int f2() { return; }\n"
        'int f3() { return "nope"; }\n'
        "int main() { return 0; }\n"
    )
    assert r1.ok is False
    assert [d.code for d in r1.diagnostics] == ["SEM007", "SEM007", "SEM007"]

    # Missing return along else-less path
    r2 = _analyze(
        "int maybe(int x) {\n"
        "    if (x > 0) { return 1; }\n"
        "}\n"
        "int main() { return maybe(1); }\n"
    )
    assert r2.ok is False
    assert [d.code for d in r2.diagnostics] == ["SEM010"]


def test_loop_control_break_and_continue_rules() -> None:
    bad = _analyze("int main() {\n    break;\n    continue;\n    return 0;\n}")
    assert bad.ok is False
    assert [d.code for d in bad.diagnostics] == ["SEM008", "SEM008"]

    good = _analyze(
        "int main() {\n"
        "    int i = 0;\n"
        "    while (i < 5) {\n"
        "        i = i + 1;\n"
        "        if (i == 2) { continue; }\n"
        "        break;\n"
        "    }\n"
        "    return 0;\n"
        "}"
    )
    assert good.ok is True


def test_missing_and_invalid_main_entry_point() -> None:
    r_empty = _analyze("")
    assert r_empty.ok is False
    assert [d.code for d in r_empty.diagnostics] == ["SEM009"]

    r_no_main = _analyze("int helper() { return 1; }")
    assert r_no_main.ok is False
    assert [d.code for d in r_no_main.diagnostics] == ["SEM009"]

    r_void_main = _analyze("void main() { return; }")
    assert r_void_main.ok is False
    assert [d.code for d in r_void_main.diagnostics] == ["SEM009"]

    r_param_main = _analyze("int main(int argc) { return argc; }")
    assert r_param_main.ok is False
    assert [d.code for d in r_param_main.diagnostics] == ["SEM009"]

    r_var_main = _analyze("int main = 10;")
    assert r_var_main.ok is False
    assert [d.code for d in r_var_main.diagnostics] == ["SEM009"]


def test_compile_time_division_by_zero() -> None:
    src = "int main() {\n    int a = 10 / 0;\n    int b = 10 % (2 - 2);\n    return a + b;\n}"
    res = _analyze(src)
    assert res.ok is False
    assert [d.code for d in res.diagnostics] == ["SEM011", "SEM011"]


def test_pipeline_phase_gating_after_semantic_failure() -> None:
    downstream_called = False
    vm_called = False

    def fail_if_called(source: str, artifact: object, options: dict[str, object]) -> PhaseOutcome:
        nonlocal downstream_called
        downstream_called = True
        return PhaseOutcome()

    def vm_fail_if_called(source: str, target: object, max_steps: int) -> ExecutionResult:
        nonlocal vm_called
        vm_called = True
        return ExecutionResult(executed=True, status="completed")

    pipeline = CompilerPipeline(
        phase_handlers={
            PhaseName.LEXICAL: run_lexical_phase,
            PhaseName.SYNTAX: run_syntax_phase,
            PhaseName.SEMANTIC: run_semantic_phase,
            PhaseName.IR_GENERATION: fail_if_called,
            PhaseName.OPTIMIZATION: fail_if_called,
            PhaseName.TARGET_CODEGEN: fail_if_called,
        },
        vm_handler=vm_fail_if_called,
    )

    res = pipeline.compile('int main() {\n    int x = "oops";\n    return 0;\n}')
    assert res.success is False
    assert res.failed_phase == PhaseName.SEMANTIC
    assert downstream_called is False
    assert vm_called is False
    assert res.execution.status == "skipped"
    assert [p.status for p in res.phases] == [
        PhaseStatus.PASSED,
        PhaseStatus.PASSED,
        PhaseStatus.FAILED,
        PhaseStatus.SKIPPED,
        PhaseStatus.SKIPPED,
        PhaseStatus.SKIPPED,
    ]
    assert res.phases[3].summary == "Stopped: Semantic Analysis failed"
    assert all(p.data is None for p in res.phases[3:])
    assert res.diagnostics[0].code == "SEM003"


def test_pipeline_default_valid_program_passes_phases_1_to_3() -> None:
    pipeline = CompilerPipeline(
        phase_handlers={
            PhaseName.LEXICAL: run_lexical_phase,
            PhaseName.SYNTAX: run_syntax_phase,
            PhaseName.SEMANTIC: run_semantic_phase,
        },
        allow_partial=True,
    )
    res = pipeline.compile("int main() { int x = 1 + 2; return x; }")

    assert res.failed_phase is None
    assert [p.status for p in res.phases[:3]] == [
        PhaseStatus.PASSED,
        PhaseStatus.PASSED,
        PhaseStatus.PASSED,
    ]
    assert [p.status for p in res.phases[3:]] == [PhaseStatus.SKIPPED] * 3
    assert res.phases[2].data is not None
    assert res.phases[2].data["symbol_count"] == 2
    assert res.phases[2].data["annotated_ast"]["node_type"] == "Program"
    assert res.execution.status == "skipped"


def test_exact_const_eval_precision_overflow_and_int64_min() -> None:
    # Exact 64-bit integer division detects 9223372036854775807 / 3 == 3074457345618258602
    div_zero_res = _analyze(
        "const int Q = 9223372036854775807 / 3;\n"
        "int main() {\n"
        "    int y = 10 / (Q - 3074457345618258602);\n"
        "    return y;\n"
        "}\n"
    )
    assert div_zero_res.ok is False
    assert [d.code for d in div_zero_res.diagnostics] == ["SEM011"]
    assert div_zero_res.symbol_table.global_scope.symbols["Q"].const_value == 3_074_457_345_618_258_602

    # Negative C-style division & modulo truncation toward zero + INT64_MIN const
    valid_consts = _analyze(
        "const int MIN64 = -9223372036854775808;\n"
        "const int MAX64 = 9223372036854775807;\n"
        "const int D1 = -7 / 2;\n"
        "const int M1 = -7 % 2;\n"
        "const int D2 = 7 / -2;\n"
        "const int M2 = 7 % -2;\n"
        "int main() { return 0; }\n"
    )
    assert valid_consts.ok is True
    g = valid_consts.symbol_table.global_scope.symbols
    assert g["MIN64"].const_value == -9_223_372_036_854_775_808
    assert g["MAX64"].const_value == 9_223_372_036_854_775_807
    assert g["D1"].const_value == -3
    assert g["M1"].const_value == -1
    assert g["D2"].const_value == -3
    assert g["M2"].const_value == 1

    # Overflow/underflow constant expressions must NOT store invalid int64 values in symbol table
    ovf_consts = _analyze(
        "const int OVF_ADD = 9223372036854775807 + 1;\n"
        "const int UNF_SUB = -9223372036854775808 - 1;\n"
        "const int OVF_DIV = -9223372036854775808 / -1;\n"
        "const int OVF_NEG = -(-9223372036854775808);\n"
        "int main() { return 0; }\n"
    )
    assert ovf_consts.ok is True
    go = ovf_consts.symbol_table.global_scope.symbols
    assert go["OVF_ADD"].const_value is None
    assert go["UNF_SUB"].const_value is None
    assert go["OVF_DIV"].const_value is None
    assert go["OVF_NEG"].const_value is None
