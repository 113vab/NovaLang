"""Comprehensive automated tests for Phase 2: Syntax Analysis & AST."""

import json

from compiler.ast_nodes import (
    AssignStmt,
    BinaryExpr,
    BlockStmt,
    BreakStmt,
    CallExpr,
    ContinueStmt,
    ExprStmt,
    ForStmt,
    FunctionDecl,
    IdentifierExpr,
    IfStmt,
    LiteralExpr,
    PrintStmt,
    Program,
    ReturnStmt,
    UnaryExpr,
    VarDecl,
    WhileStmt,
    count_ast_nodes,
)
from compiler.diagnostics import PhaseName, Severity
from compiler.lexer import Lexer, run_lexical_phase
from compiler.parser import DEFAULT_MAX_NESTING_DEPTH, ParseResult, Parser, run_syntax_phase
from compiler.pipeline import CompilerPipeline, ExecutionResult, PhaseOutcome, PhaseStatus


def _parse_source(source: str) -> ParseResult:
    lex_res = Lexer(source).tokenize()
    assert lex_res.ok, f"Unexpected lexical error in parser test: {lex_res.diagnostics}"
    return Parser(lex_res.tokens, source).parse()


def test_valid_variable_declarations_all_types() -> None:
    src = (
        "int a = 10;\n"
        "float b;\n"
        "bool flag = true;\n"
        "char ch = 'x';\n"
        'string msg = "hello";\n'
    )
    res = _parse_source(src)
    assert res.ok is True
    assert isinstance(res.ast, Program)
    assert len(res.ast.declarations) == 5

    decls = res.ast.declarations
    assert all(isinstance(d, VarDecl) for d in decls)
    assert [(d.var_type, d.name, d.is_const) for d in decls] == [  # type: ignore[attr-defined]
        ("int", "a", False),
        ("float", "b", False),
        ("bool", "flag", False),
        ("char", "ch", False),
        ("string", "msg", False),
    ]
    assert decls[1].initializer is None  # type: ignore[attr-defined]
    assert isinstance(decls[0].initializer, LiteralExpr)  # type: ignore[attr-defined]


def test_constant_declarations_and_missing_initializer_error() -> None:
    res = _parse_source("const int MAX = 100;\nconst float PI = 3.14;")
    assert res.ok is True
    assert res.ast is not None
    c1, c2 = res.ast.declarations
    assert isinstance(c1, VarDecl) and c1.is_const is True and c1.name == "MAX"
    assert isinstance(c2, VarDecl) and c2.is_const is True and c2.var_type == "float"

    bad = _parse_source("const int BAD;")
    assert bad.ok is False
    assert bad.ast is None
    assert bad.diagnostics[0].code == "SYN008"


def test_function_declarations_and_parameters() -> None:
    src = (
        "void logValue(string label, int val) {\n"
        "    print(label, val);\n"
        "    return;\n"
        "}\n"
        "int add(int a, int b) {\n"
        "    return a + b;\n"
        "}\n"
        "int zeroArgs() {\n"
        "    return 0;\n"
        "}\n"
    )
    res = _parse_source(src)
    assert res.ok is True
    assert res.ast is not None
    f1, f2, f3 = res.ast.declarations
    assert isinstance(f1, FunctionDecl)
    assert (f1.return_type, f1.name) == ("void", "logValue")
    assert [(p.param_type, p.name) for p in f1.params] == [("string", "label"), ("int", "val")]

    assert isinstance(f2, FunctionDecl)
    assert (f2.return_type, f2.name) == ("int", "add")
    assert len(f2.params) == 2

    assert isinstance(f3, FunctionDecl)
    assert f3.params == []


def test_if_else_and_else_if_chains() -> None:
    src = (
        "int classify(int n) {\n"
        "    if (n < 0) {\n"
        "        return -1;\n"
        "    } else if (n == 0) {\n"
        "        return 0;\n"
        "    } else {\n"
        "        return 1;\n"
        "    }\n"
        "}\n"
    )
    res = _parse_source(src)
    assert res.ok is True
    fn = res.ast.declarations[0]  # type: ignore[union-attr]
    assert isinstance(fn, FunctionDecl)
    if_stmt = fn.body.statements[0]
    assert isinstance(if_stmt, IfStmt)
    assert isinstance(if_stmt.then_branch, BlockStmt)
    assert isinstance(if_stmt.else_branch, IfStmt)
    assert isinstance(if_stmt.else_branch.else_branch, BlockStmt)


def test_while_and_for_loops_including_optional_clauses() -> None:
    src = (
        "int main() {\n"
        "    int i = 0;\n"
        "    while (i < 5) {\n"
        "        i = i + 1;\n"
        "    }\n"
        "    for (int k = 0; k < 10; k = k + 1) {\n"
        "        if (k == 3) { continue; }\n"
        "        if (k == 8) { break; }\n"
        "    }\n"
        "    for (i = 0; ; ) {\n"
        "        break;\n"
        "    }\n"
        "    for (;;) {\n"
        "        break;\n"
        "    }\n"
        "    return 0;\n"
        "}\n"
    )
    res = _parse_source(src)
    assert res.ok is True
    fn = res.ast.declarations[0]  # type: ignore[union-attr]
    assert isinstance(fn, FunctionDecl)
    stmts = fn.body.statements
    assert isinstance(stmts[1], WhileStmt)
    for_full = stmts[2]
    assert isinstance(for_full, ForStmt)
    assert isinstance(for_full.init, VarDecl)
    assert isinstance(for_full.condition, BinaryExpr)
    assert isinstance(for_full.update, AssignStmt)
    assert isinstance(for_full.body.statements[0], IfStmt)
    inner_then_0 = for_full.body.statements[0].then_branch.statements[0]
    assert isinstance(inner_then_0, ContinueStmt)
    inner_then_1 = for_full.body.statements[1].then_branch.statements[0]
    assert isinstance(inner_then_1, BreakStmt)

    for_assign_init = stmts[3]
    assert isinstance(for_assign_init, ForStmt)
    assert isinstance(for_assign_init.init, AssignStmt)
    assert for_assign_init.condition is None
    assert for_assign_init.update is None

    for_empty = stmts[4]
    assert isinstance(for_empty, ForStmt)
    assert for_empty.init is None and for_empty.condition is None and for_empty.update is None


def test_return_print_assignment_and_expr_statements() -> None:
    src = (
        "void helper() {\n"
        "    print();\n"
        '    print("val:", 42, true);\n'
        "    return;\n"
        "}\n"
        "int main() {\n"
        "    int x = 1;\n"
        "    x = x + 2;\n"
        "    helper();\n"
        "    return x;\n"
        "}\n"
    )
    res = _parse_source(src)
    assert res.ok is True
    helper, main_fn = res.ast.declarations  # type: ignore[union-attr]
    assert isinstance(helper, FunctionDecl)
    p0, p1, ret0 = helper.body.statements
    assert isinstance(p0, PrintStmt) and p0.arguments == []
    assert isinstance(p1, PrintStmt) and len(p1.arguments) == 3
    assert isinstance(ret0, ReturnStmt) and ret0.value is None

    assert isinstance(main_fn, FunctionDecl)
    assert isinstance(main_fn.body.statements[1], AssignStmt)
    assert isinstance(main_fn.body.statements[2], ExprStmt)
    assert isinstance(main_fn.body.statements[2].expression, CallExpr)
    assert isinstance(main_fn.body.statements[3], ReturnStmt)


def test_operator_precedence_and_associativity() -> None:
    # Full precedence chain: || < && < ==/!= < </<=/>/>= < +/- < */% < unary < primary
    src = "bool b = !flag && 1 + 2 * 3 - 4 % 2 < 10 == true || false;"
    res = _parse_source(src)
    assert res.ok is True
    decl = res.ast.declarations[0]  # type: ignore[union-attr]
    assert isinstance(decl, VarDecl)
    root = decl.initializer
    # Top level must be ||
    assert isinstance(root, BinaryExpr) and root.op == "||"
    assert isinstance(root.right, LiteralExpr) and root.right.value is False
    # Left of || must be &&
    and_expr = root.left
    assert isinstance(and_expr, BinaryExpr) and and_expr.op == "&&"
    # Left of && must be UnaryExpr('!', IdentifierExpr('flag'))
    assert isinstance(and_expr.left, UnaryExpr) and and_expr.left.op == "!"
    # Right of && must be ==
    eq_expr = and_expr.right
    assert isinstance(eq_expr, BinaryExpr) and eq_expr.op == "=="
    # Left of == must be <
    lt_expr = eq_expr.left
    assert isinstance(lt_expr, BinaryExpr) and lt_expr.op == "<"
    # Left of < is (1 + (2 * 3)) - (4 % 2) (left-associative +/-)
    sub_expr = lt_expr.left
    assert isinstance(sub_expr, BinaryExpr) and sub_expr.op == "-"
    assert isinstance(sub_expr.right, BinaryExpr) and sub_expr.right.op == "%"
    add_expr = sub_expr.left
    assert isinstance(add_expr, BinaryExpr) and add_expr.op == "+"
    assert isinstance(add_expr.right, BinaryExpr) and add_expr.right.op == "*"


def test_parenthesized_and_unary_expressions() -> None:
    src = "int x = (1 + 2) * -(3 + +4);\nbool y = !!true;"
    res = _parse_source(src)
    assert res.ok is True
    d1, d2 = res.ast.declarations  # type: ignore[union-attr]
    assert isinstance(d1, VarDecl) and isinstance(d1.initializer, BinaryExpr)
    assert d1.initializer.op == "*"
    assert isinstance(d1.initializer.left, BinaryExpr) and d1.initializer.left.op == "+"
    assert isinstance(d1.initializer.right, UnaryExpr) and d1.initializer.right.op == "-"
    assert isinstance(d1.initializer.right.operand, BinaryExpr)
    assert isinstance(d1.initializer.right.operand.right, UnaryExpr)
    assert d1.initializer.right.operand.right.op == "+"

    assert isinstance(d2, VarDecl) and isinstance(d2.initializer, UnaryExpr)
    assert d2.initializer.op == "!"
    assert isinstance(d2.initializer.operand, UnaryExpr) and d2.initializer.operand.op == "!"


def test_function_calls_and_nested_blocks() -> None:
    src = (
        "int f(int x) { return x; }\n"
        "int main() {\n"
        "    int r = f(f(5));\n"
        "    {\n"
        "        int inner = r;\n"
        "        {\n"
        "            int deep = inner;\n"
        "        }\n"
        "    }\n"
        "    return r;\n"
        "}\n"
    )
    res = _parse_source(src)
    assert res.ok is True
    main_fn = res.ast.declarations[1]  # type: ignore[union-attr]
    assert isinstance(main_fn, FunctionDecl)
    r_decl = main_fn.body.statements[0]
    assert isinstance(r_decl, VarDecl)
    assert isinstance(r_decl.initializer, CallExpr)
    assert r_decl.initializer.callee == "f"
    assert isinstance(r_decl.initializer.arguments[0], CallExpr)

    outer_block = main_fn.body.statements[1]
    assert isinstance(outer_block, BlockStmt)
    inner_block = outer_block.statements[1]
    assert isinstance(inner_block, BlockStmt)
    assert isinstance(inner_block.statements[0], VarDecl)


def test_accurate_ast_source_spans_and_json_serialization() -> None:
    src = "int main() {\n    int x = 1 + 2;\n    return x;\n}"
    res = _parse_source(src)
    assert res.ok is True
    assert res.ast is not None

    # Root Program span covers line 1 col 1 through line 4 col 2
    assert (res.ast.span.line, res.ast.span.column, res.ast.span.end_line, res.ast.span.end_column) == (
        1, 1, 4, 2
    )
    main_fn = res.ast.declarations[0]
    assert isinstance(main_fn, FunctionDecl)
    var_x = main_fn.body.statements[0]
    assert isinstance(var_x, VarDecl)
    assert (var_x.span.line, var_x.span.column, var_x.span.end_line, var_x.span.end_column) == (
        2, 5, 2, 19
    )

    serialized = res.ast.to_dict()
    json_text = json.dumps(serialized)
    roundtrip = json.loads(json_text)
    assert roundtrip["node_type"] == "Program"
    assert roundtrip["children"][0]["node_type"] == "FunctionDecl"
    assert roundtrip["children"][0]["properties"]["name"] == "main"
    assert roundtrip["children"][0]["children"][0]["node_type"] == "BlockStmt"
    assert count_ast_nodes(res.ast) >= 8


def test_syntax_errors_missing_semicolon_paren_brace_and_unexpected_token() -> None:
    # Missing semicolon
    r_semi = _parse_source("int main() {\n    int x = 10\n    return 0;\n}")
    assert r_semi.ok is False
    assert r_semi.diagnostics[0].code == "SYN001"
    assert r_semi.diagnostics[0].phase == PhaseName.SYNTAX
    assert r_semi.diagnostics[0].span.line == 2
    assert "^" in r_semi.diagnostics[0].source_snippet

    # Missing closing parenthesis (recovers cleanly at '{' without cascading '}' error)
    r_paren = _parse_source("int main() {\n    if (x > 0 {\n        return 1;\n    }\n}")
    assert r_paren.ok is False
    assert [d.code for d in r_paren.diagnostics] == ["SYN002"]

    # Missing closing brace
    r_brace = _parse_source("int main() {\n    int x = 1;\n")
    assert r_brace.ok is False
    assert r_brace.diagnostics[0].code == "SYN003"

    # Unexpected token at top level and stray else
    r_top = _parse_source("return 0;")
    assert r_top.ok is False
    assert r_top.diagnostics[0].code == "SYN004"

    r_else = _parse_source("int main() {\n    else { return 0; }\n}")
    assert r_else.ok is False
    assert r_else.diagnostics[0].code == "SYN004"


def test_invalid_expressions_missing_operand_and_missing_identifier() -> None:
    r_op = _parse_source("int main() {\n    int x = 1 + ;\n}")
    assert r_op.ok is False
    assert r_op.diagnostics[0].code == "SYN006"

    r_ident = _parse_source("int main() {\n    int = 5;\n}")
    assert r_ident.ok is False
    assert r_ident.diagnostics[0].code == "SYN005"

    r_void_var = _parse_source("void x = 5;")
    assert r_void_var.ok is False
    assert r_void_var.diagnostics[0].code == "SYN007"

    r_no_block = _parse_source("int main() {\n    if (true) return 1;\n}")
    assert r_no_block.ok is False
    assert r_no_block.diagnostics[0].code == "SYN008"


def test_multiple_syntax_errors_and_recovery_no_infinite_loop() -> None:
    src = (
        "int main() {\n"
        "    int x = 10\n"
        "    int y = 1 + ;\n"
        "    int = 3;\n"
        "    return 0;\n"
        "}\n"
    )
    res = _parse_source(src)
    assert res.ok is False
    assert res.ast is None
    assert len(res.diagnostics) >= 3
    codes = [d.code for d in res.diagnostics]
    assert "SYN001" in codes
    assert "SYN006" in codes
    assert "SYN005" in codes
    assert all(d.phase == PhaseName.SYNTAX for d in res.diagnostics)
    assert all(d.explanation and d.suggestion for d in res.diagnostics)


def test_empty_input_behavior() -> None:
    res = _parse_source("")
    assert res.ok is True
    assert res.diagnostics == []
    assert isinstance(res.ast, Program)
    assert res.ast.declarations == []
    assert count_ast_nodes(res.ast) == 1


def test_pipeline_phase_gating_after_syntax_failure() -> None:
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
            PhaseName.SEMANTIC: fail_if_called,
            PhaseName.IR_GENERATION: fail_if_called,
            PhaseName.OPTIMIZATION: fail_if_called,
            PhaseName.TARGET_CODEGEN: fail_if_called,
        },
        vm_handler=vm_fail_if_called,
    )

    res = pipeline.compile("int main() {\n    int x = 10\n    return 0;\n}")
    assert res.success is False
    assert res.failed_phase == PhaseName.SYNTAX
    assert downstream_called is False
    assert vm_called is False
    assert res.execution.status == "skipped"
    assert [p.status for p in res.phases] == [
        PhaseStatus.PASSED,
        PhaseStatus.FAILED,
        PhaseStatus.SKIPPED,
        PhaseStatus.SKIPPED,
        PhaseStatus.SKIPPED,
        PhaseStatus.SKIPPED,
    ]
    # Phase 1 produced real tokens; Phase 2 & downstream have data=None
    assert res.phases[0].data is not None and res.phases[0].data["token_count"] > 0
    assert res.phases[1].data is None
    assert all(p.data is None for p in res.phases[2:])
    assert res.phases[2].summary == "Stopped: Syntax Analysis failed"


def test_pipeline_default_valid_source_passes_phases_1_and_2() -> None:
    pipeline = CompilerPipeline(
        phase_handlers={
            PhaseName.LEXICAL: run_lexical_phase,
            PhaseName.SYNTAX: run_syntax_phase,
        },
        allow_partial=True,
    )
    res = pipeline.compile("int main() { int x = 1 + 2; return 0; }")

    assert res.failed_phase is None
    assert res.phases[0].status == PhaseStatus.PASSED
    assert res.phases[1].status == PhaseStatus.PASSED
    assert res.phases[1].data is not None
    assert res.phases[1].data["ast"]["node_type"] == "Program"
    assert [p.status for p in res.phases[2:]] == [PhaseStatus.SKIPPED] * 4
    assert all(p.data is None for p in res.phases[2:])
    assert res.execution.status == "skipped"


def test_int64_min_boundary_parsing_and_positive_rejection() -> None:
    # Unary -9223372036854775808 folds directly into LiteralExpr(-9223372036854775808)
    ok_res = _parse_source("int main() { int a = -9223372036854775808; int b = --9223372036854775808; return 0; }")
    assert ok_res.ok is True and ok_res.ast is not None
    main_fn = ok_res.ast.declarations[0]
    assert isinstance(main_fn, FunctionDecl)
    decl_a, decl_b = main_fn.body.statements[0], main_fn.body.statements[1]
    assert isinstance(decl_a, VarDecl) and isinstance(decl_a.initializer, LiteralExpr)
    assert decl_a.initializer.value == -9_223_372_036_854_775_808
    assert isinstance(decl_b, VarDecl) and isinstance(decl_b.initializer, UnaryExpr)
    assert decl_b.initializer.op == "-"
    assert isinstance(decl_b.initializer.operand, LiteralExpr)
    assert decl_b.initializer.operand.value == -9_223_372_036_854_775_808

    # Binary subtraction before 9223372036854775808 must reject un-negated magnitude
    bad_sub = _parse_source("int main() { int x = 10 - 9223372036854775808; return 0; }")
    assert bad_sub.ok is False
    assert bad_sub.diagnostics[0].code == "SYN006"
    assert bad_sub.diagnostics[0].category == "Integer Literal Overflow"


def test_nesting_depth_limits_parentheses_blocks_unary_and_recovery() -> None:
    max_inner = DEFAULT_MAX_NESTING_DEPTH - 1  # main() body occupies 1 nesting level

    # 1. Valid cases close to DEFAULT_MAX_NESTING_DEPTH pass with full AST & zero leaked depth
    near_parens = f"int main() {{ int x = {'(' * max_inner}1{')' * max_inner}; return x; }}"
    near_blocks = f"int main() {{ {'{' * max_inner}int x = 1;{'}' * max_inner} return 0; }}"
    near_unary = f"int main() {{ int x = {'-' * max_inner}1; return x; }}"
    for src in (near_parens, near_blocks, near_unary):
        lex = Lexer(src).tokenize()
        parser = Parser(lex.tokens, src)
        res = parser.parse()
        assert res.ok is True, f"Expected near-limit valid parse, got {res.diagnostics}"
        assert res.ast is not None
        assert parser._nesting_depth == 0

    # 2. Boundary (+1 over limit) and extreme cases (600 parens, 500 blocks, 120 unary) fail with SYN009
    over_cases = [
        ("parens+1", f"int main() {{ int x = {'(' * (max_inner + 1)}1{')' * (max_inner + 1)}; return 0; }}"),
        ("parens600", f"int main() {{ int x = {'(' * 600}1{')' * 600}; return 0; }}"),
        ("blocks+1", f"int main() {{ {'{' * (max_inner + 1)}int x = 1;{'}' * (max_inner + 1)} return 0; }}"),
        ("blocks500", f"int main() {{ {'{' * 500}int x = 1;{'}' * 500} return 0; }}"),
        ("unary+1", f"int main() {{ int x = {'-' * (max_inner + 1)}1; return 0; }}"),
        ("unary120", f"int main() {{ int x = {'-' * 120}1; return 0; }}"),
        ("binary50", f"int main() {{ int x = {' + '.join(['1'] * 50)}; return x; }}"),
    ]
    for label, src in over_cases:
        res = _parse_source(src)
        assert res.ok is False, f"{label} should have failed"
        assert res.ast is None, f"{label} must not produce a partial AST"
        assert len(res.diagnostics) >= 1
        diag = res.diagnostics[-1]
        assert diag.code == "SYN009", f"{label} produced {diag.code}"
        assert diag.phase == PhaseName.SYNTAX
        assert diag.span.line >= 1 and diag.span.column >= 1

    # 3. Error recovery on normal syntax error restores _nesting_depth before subsequent statements
    recovery_src = (
        "int main() {\n"
        "    int bad = (((1 + ;\n"
        f"    int ok = {'(' * (max_inner - 1)}7{')' * (max_inner - 1)};\n"
        "    return 0;\n"
        "}\n"
    )
    lex_rec = Lexer(recovery_src).tokenize()
    p_rec = Parser(lex_rec.tokens, recovery_src)
    r_rec = p_rec.parse()
    assert r_rec.ok is False
    assert p_rec._nesting_depth == 0
    assert all(d.code != "SYN009" for d in r_rec.diagnostics)
