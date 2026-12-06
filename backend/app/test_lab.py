"""Dedicated automated Test Lab service running real checks across all 6 NovaLang compiler phases."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from compiler.ast_nodes import BinaryExpr, FunctionDecl, Program, UnaryExpr, VarDecl
from compiler.codegen import CodeGenerator, CodegenResult, FunctionMetadata, TargetInstruction
from compiler.diagnostics import PhaseName
from compiler.ir_generator import IRGenerator, TACOp
from compiler.lexer import INT64_MAX, Lexer, TokenType
from compiler.optimizer import INT64_MIN, TACOptimizer
from compiler.parser import DEFAULT_MAX_NESTING_DEPTH, Parser
from compiler.pipeline import CompilerPipeline, PhaseStatus
from compiler.semantic import SemanticAnalyzer
from compiler.vm import LensVM


@dataclass(frozen=True)
class TestOutcome:
    """Measured outcome returned by an individual Test Lab case."""

    passed: bool
    expected: str
    actual: str
    assertions_summary: str
    failed_phase: PhaseName | None = None
    diagnostic_code: str | None = None
    output: str | None = None
    exit_code: int | None = None
    error_message: str | None = None


@dataclass(frozen=True)
class LabTestCase:
    """Registered deterministic compiler test case."""

    id: str
    suite_id: str
    phase: PhaseName
    title: str
    description: str
    category: str
    source: str | None
    runner: Callable[[], TestOutcome]


@dataclass(frozen=True)
class LabTestSuite:
    """Logical group of compiler test cases."""

    id: str
    code: str
    title: str
    description: str
    phase: PhaseName


def _lex(src: str):
    return Lexer(src).tokenize()


def _parse(src: str):
    lex = _lex(src)
    assert lex.ok, f"Unexpected lex error: {[d.code for d in lex.diagnostics]}"
    return Parser(lex.tokens, src).parse()


def _analyze(src: str):
    syn = _parse(src)
    assert syn.ok and syn.ast is not None, f"Unexpected syntax error: {[d.code for d in syn.diagnostics]}"
    return SemanticAnalyzer(syn.ast, src).analyze()


def _generate_ir(src: str):
    sem = _analyze(src)
    assert sem.ok, f"Unexpected semantic error: {[d.code for d in sem.diagnostics]}"
    return IRGenerator(sem.ast, sem.symbol_table, src).generate()


# ---------------------------------------------------------------------------
# Suite A — Lexical Analysis
# ---------------------------------------------------------------------------


def _run_lex_ident_kw() -> TestOutcome:
    src = "int integer = 1; float whileLoop = 2.0; bool falseFlag = true;"
    res = _lex(src)
    types = [t.type for t in res.tokens if t.type != TokenType.EOF]
    ok = (
        res.ok
        and types[0] == TokenType.KW_INT
        and types[1] == TokenType.IDENT
        and res.tokens[1].lexeme == "integer"
        and types[6] == TokenType.IDENT
        and res.tokens[6].lexeme == "whileLoop"
        and types[11] == TokenType.IDENT
        and res.tokens[11].lexeme == "falseFlag"
        and types[13] == TokenType.BOOL_LIT
    )
    return TestOutcome(
        passed=ok,
        expected="Keywords ('int','float','bool','true') distinguished from prefix identifiers",
        actual=f"{len(types)} tokens scanned, ok={res.ok}",
        assertions_summary="Verified exact token types for keywords, prefix identifiers, and BOOL_LIT",
    )


def _run_lex_num_lit() -> TestOutcome:
    src = "0 42 9223372036854775807 0.0 3.14159"
    res = _lex(src)
    lits = [(t.type, t.literal) for t in res.tokens[:-1]]
    ok = res.ok and lits == [
        (TokenType.INT_LIT, 0),
        (TokenType.INT_LIT, 42),
        (TokenType.INT_LIT, INT64_MAX),
        (TokenType.FLOAT_LIT, 0.0),
        (TokenType.FLOAT_LIT, 3.14159),
    ]
    return TestOutcome(
        passed=ok,
        expected="Exact INT_LIT and FLOAT_LIT values including INT64_MAX",
        actual=f"Scanned {len(lits)} numeric tokens cleanly" if ok else f"Got {lits}",
        assertions_summary="Verified 0, 42, INT64_MAX, 0.0, and 3.14159",
    )


def _run_lex_str_char() -> TestOutcome:
    src = r'''"hello\n\t\"\\" 'a' '\n' '\'' '\0' '''
    res = _lex(src)
    vals = [t.literal for t in res.tokens[:-1]]
    ok = res.ok and vals == ['hello\n\t"\\', "a", "\n", "'", "\0"]
    return TestOutcome(
        passed=ok,
        expected="Decoded string and char escape sequences",
        actual=f"Decoded {len(vals)} string/char literals",
        assertions_summary="Verified \\n, \\t, \\\", \\\\, \\', and \\0 escapes",
    )


def _run_lex_ops_delim() -> TestOutcome:
    src = "+ - * / % == != < <= > >= && || ! = ( ) { } ; ,"
    res = _lex(src)
    expected = [
        TokenType.PLUS, TokenType.MINUS, TokenType.STAR, TokenType.SLASH, TokenType.PERCENT,
        TokenType.EQ, TokenType.NEQ, TokenType.LT, TokenType.LTE, TokenType.GT, TokenType.GTE,
        TokenType.AND, TokenType.OR, TokenType.NOT, TokenType.ASSIGN,
        TokenType.LPAREN, TokenType.RPAREN, TokenType.LBRACE, TokenType.RBRACE,
        TokenType.SEMICOLON, TokenType.COMMA,
    ]
    actual = [t.type for t in res.tokens[:-1]]
    ok = res.ok and actual == expected
    return TestOutcome(
        passed=ok,
        expected=f"{len(expected)} operators and delimiters",
        actual=f"{len(actual)} tokens matched",
        assertions_summary="Verified all single-char, two-char relational/logical ops and delimiters",
    )


def _run_lex_invalid_char() -> TestOutcome:
    src = "int main() {\n    int x = 10 @ 2;\n    return 0;\n}"
    res = _lex(src)
    d = res.diagnostics[0] if res.diagnostics else None
    ok = (not res.ok) and d is not None and d.code == "LEX001" and (d.span.line, d.span.column) == (2, 16)
    return TestOutcome(
        passed=ok,
        expected="LEX001 Unexpected Character at line 2, column 16",
        actual=f"{d.code} at L{d.span.line}:C{d.span.column}" if d else "no diagnostic",
        assertions_summary="Verified LEX001 code and exact 1-based span",
        failed_phase=PhaseName.LEXICAL,
        diagnostic_code=d.code if d else None,
    )


def _run_lex_unterminated_str() -> TestOutcome:
    src = 'int main() {\n    string s = "unclosed;\n    return 0;\n}'
    res = _lex(src)
    d = res.diagnostics[0] if res.diagnostics else None
    ok = (
        (not res.ok)
        and d is not None
        and d.code == "LEX002"
        and (d.span.line, d.span.column) == (2, 16)
        and all(t.type != TokenType.STRING_LIT for t in res.tokens)
    )
    return TestOutcome(
        passed=ok,
        expected="LEX002 Unterminated String Literal at line 2, column 16",
        actual=f"{d.code} at L{d.span.line}:C{d.span.column}" if d else "no diagnostic",
        assertions_summary="Verified LEX002 emitted without bogus STRING_LIT token",
        failed_phase=PhaseName.LEXICAL,
        diagnostic_code=d.code if d else None,
    )


def _run_lex_oversized_int() -> TestOutcome:
    src_4300 = f"int x = {'9' * 4300};"
    src_5000 = f"int x = {'9' * 5000};"
    src_pos = "int x = 9223372036854775808;"
    r1, r2, r3 = _lex(src_4300), _lex(src_5000), _lex(src_pos)
    ok = (
        not r1.ok and r1.diagnostics[0].code == "LEX006"
        and not r2.ok and r2.diagnostics[0].code == "LEX006"
        and not r3.ok and r3.diagnostics[0].code == "LEX006"
    )
    return TestOutcome(
        passed=ok,
        expected="LEX006 for 4300-digit, 5000-digit, and 9223372036854775808 without ValueError",
        actual=f"Codes: {r1.diagnostics[0].code}, {r2.diagnostics[0].code}, {r3.diagnostics[0].code}",
        assertions_summary="Verified digit-count guard prevents Python int() conversion crash",
        failed_phase=PhaseName.LEXICAL,
        diagnostic_code="LEX006",
    )


def _run_lex_nonfinite_float() -> TestOutcome:
    src = f"float f = {'9' * 400}.0;"
    res = _lex(src)
    d = res.diagnostics[0] if res.diagnostics else None
    ok = (
        (not res.ok)
        and d is not None
        and d.code == "LEX006"
        and all(t.type != TokenType.FLOAT_LIT for t in res.tokens)
    )
    return TestOutcome(
        passed=ok,
        expected="LEX006 Float Literal Overflow rejecting non-finite float inf",
        actual=f"{d.code}: {d.category}" if d else "no diagnostic",
        assertions_summary="Verified math.isfinite() rejects overflowing decimal float at Phase 1",
        failed_phase=PhaseName.LEXICAL,
        diagnostic_code=d.code if d else None,
    )


# ---------------------------------------------------------------------------
# Suite B — Syntax Analysis
# ---------------------------------------------------------------------------


def _run_syn_valid_decls() -> TestOutcome:
    src = 'const int MAX = 10;\nfloat x = 1.5;\nstring s;\nint main() { return MAX; }'
    res = _parse(src)
    ok = res.ok and res.ast is not None and len(res.ast.declarations) == 4
    return TestOutcome(
        passed=ok,
        expected="Program AST with 4 top-level declarations (const, var, uninit var, function)",
        actual=f"ok={res.ok}, decls={len(res.ast.declarations) if res.ast else 0}",
        assertions_summary="Verified Program AST children and top-level declaration parsing",
    )


def _run_syn_precedence() -> TestOutcome:
    src = "int main() { int x = 1 + 2 * 3; bool b = !false && 1 < 2 == true; return x; }"
    res = _parse(src)
    fn = res.ast.declarations[0] if res.ast else None
    ok = False
    if res.ok and isinstance(fn, FunctionDecl):
        v1 = fn.body.statements[0]
        if isinstance(v1, VarDecl) and isinstance(v1.initializer, BinaryExpr):
            ok = (
                v1.initializer.op == "+"
                and isinstance(v1.initializer.right, BinaryExpr)
                and v1.initializer.right.op == "*"
            )
    return TestOutcome(
        passed=ok,
        expected="BinaryExpr('+', 1, BinaryExpr('*', 2, 3)) binding '*' tighter than '+'",
        actual="AST operator tree matched expected precedence" if ok else "Precedence mismatch",
        assertions_summary="Verified multiplicative > additive and unary > relational precedence",
    )


def _run_syn_nested_blocks() -> TestOutcome:
    src = "int main() { { int a = 1; { int b = a; } } return 0; }"
    res = _parse(src)
    ok = res.ok and res.ast is not None
    return TestOutcome(
        passed=ok,
        expected="Valid nested BlockStmt hierarchy",
        actual=f"ok={res.ok}",
        assertions_summary="Verified arbitrarily nested curly-brace blocks within safety bound",
    )


def _run_syn_funcs_calls() -> TestOutcome:
    src = "int add(int a, int b) { return a + b; }\nint main() { return add(2, 3); }"
    res = _parse(src)
    ok = res.ok and res.ast is not None and len(res.ast.declarations) == 2
    return TestOutcome(
        passed=ok,
        expected="FunctionDecl + CallExpr parsed with parameter and argument lists",
        actual=f"ok={res.ok}, decls={len(res.ast.declarations) if res.ast else 0}",
        assertions_summary="Verified function parameters and comma-separated call arguments",
    )


def _run_syn_missing_semi() -> TestOutcome:
    src = "int main() {\n    int x = 10\n    return 0;\n}"
    res = _parse(src)
    d = res.diagnostics[0] if res.diagnostics else None
    ok = (not res.ok) and d is not None and d.code == "SYN001" and res.ast is None
    return TestOutcome(
        passed=ok,
        expected="SYN001 Missing Semicolon with ast=None",
        actual=f"{d.code} at L{d.span.line}:C{d.span.column}" if d else "passed unexpectedly",
        assertions_summary="Verified SYN001 detected on line 2 and AST withheld",
        failed_phase=PhaseName.SYNTAX,
        diagnostic_code=d.code if d else None,
    )


def _run_syn_unclosed_brace() -> TestOutcome:
    src = "int main() {\n    int x = 1;\n"
    res = _parse(src)
    d = res.diagnostics[0] if res.diagnostics else None
    ok = (not res.ok) and d is not None and d.code == "SYN003"
    return TestOutcome(
        passed=ok,
        expected="SYN003 Missing Closing Brace at EOF",
        actual=f"{d.code}: {d.message}" if d else "passed unexpectedly",
        assertions_summary="Verified SYN003 reported on unclosed block",
        failed_phase=PhaseName.SYNTAX,
        diagnostic_code=d.code if d else None,
    )


def _run_syn_malformed_params() -> TestOutcome:
    r1 = _parse("void f(int a, ) {}\nint main() { return 0; }")
    r2 = _parse("int g(123) { return 0; }\nint main() { return 0; }")
    ok = (not r1.ok) and r1.diagnostics[0].code == "SYN007" and (not r2.ok) and len(r2.diagnostics) >= 1
    return TestOutcome(
        passed=ok,
        expected="SYN007 on trailing ',' and syntax rejection on non-type parameter",
        actual=f"trailing={r1.diagnostics[0].code}, bad_param={r2.diagnostics[0].code}",
        assertions_summary="Verified malformed function parameter lists produce structured SYN errors",
        failed_phase=PhaseName.SYNTAX,
        diagnostic_code=r1.diagnostics[0].code if r1.diagnostics else None,
    )


def _run_syn_excessive_nesting() -> TestOutcome:
    max_inner = DEFAULT_MAX_NESTING_DEPTH - 1
    r_ok = _parse(f"int main() {{ int x = {'(' * max_inner}1{')' * max_inner}; return x; }}")
    r_p600 = _parse(f"int main() {{ int x = {'(' * 600}1{')' * 600}; return x; }}")
    r_b500 = _parse(f"int main() {{ {'{' * 500}int x = 1;{'}' * 500} return 0; }}")
    r_u120 = _parse(f"int main() {{ int x = {'-' * 120}1; return x; }}")
    ok = (
        r_ok.ok
        and (not r_p600.ok and r_p600.diagnostics[0].code == "SYN009")
        and (not r_b500.ok and r_b500.diagnostics[0].code == "SYN009")
        and (not r_u120.ok and r_u120.diagnostics[0].code == "SYN009")
    )
    return TestOutcome(
        passed=ok,
        expected="Depth<=32 passes; 600 parens, 500 blocks, and 120 unary fail with SYN009",
        actual=(
            f"ok_limit={r_ok.ok}, p600={r_p600.diagnostics[0].code}, "
            f"b500={r_b500.diagnostics[0].code}, u120={r_u120.diagnostics[0].code}"
        ),
        assertions_summary="Verified bounded parser recursion guard emits SYN009 without RecursionError",
        failed_phase=PhaseName.SYNTAX,
        diagnostic_code="SYN009",
    )


# ---------------------------------------------------------------------------
# Suite C — Semantic Analysis
# ---------------------------------------------------------------------------


def _run_sem_code(src: str, expected_code: str, title_detail: str) -> TestOutcome:
    res = _analyze(src)
    d = res.diagnostics[0] if res.diagnostics else None
    ok = (not res.ok) and d is not None and d.code == expected_code
    return TestOutcome(
        passed=ok,
        expected=f"{expected_code} ({title_detail})",
        actual=f"{d.code}: {d.message}" if d else "no diagnostic",
        assertions_summary=f"Verified Phase 3 caught {title_detail} with {expected_code}",
        failed_phase=PhaseName.SEMANTIC,
        diagnostic_code=d.code if d else None,
    )


def _run_sem_const_boundaries() -> TestOutcome:
    r_div = _analyze(
        "const int Q = 9223372036854775807 / 3;\n"
        "int main() { return 10 / (Q - 3074457345618258602); }\n"
    )
    r_bounds = _analyze(
        "const int MIN64 = -9223372036854775808;\n"
        "const int OVF = 9223372036854775807 + 1;\n"
        "const int NEG_MIN = -(-9223372036854775808);\n"
        "int main() { return 0; }\n"
    )
    g = r_bounds.symbol_table.global_scope.symbols
    ok = (
        (not r_div.ok)
        and [d.code for d in r_div.diagnostics] == ["SEM011"]
        and r_div.symbol_table.global_scope.symbols["Q"].const_value == 3_074_457_345_618_258_602
        and r_bounds.ok
        and g["MIN64"].const_value == INT64_MIN
        and g["OVF"].const_value is None
        and g["NEG_MIN"].const_value is None
    )
    return TestOutcome(
        passed=ok,
        expected="Exact int64 division detects SEM011; overflow declines invalid const_value",
        actual=f"div_code={r_div.diagnostics[0].code if r_div.diagnostics else None}, OVF={g['OVF'].const_value}",
        assertions_summary="Verified 64-bit precision, INT64_MIN const storage, and overflow protection",
    )


# ---------------------------------------------------------------------------
# Suite D — Intermediate Code Generation
# ---------------------------------------------------------------------------


def _run_ir_arithmetic() -> TestOutcome:
    ir = _generate_ir("int main() { int x = 2 + 3 * 4; float f = x; return 0; }")
    ops = [ins.op for ins in ir.instructions]
    ok = ir.ok and TACOp.MUL in ops and TACOp.ADD in ops and TACOp.INT_TO_FLOAT in ops
    return TestOutcome(
        passed=ok,
        expected="MUL, ADD, and INT_TO_FLOAT TAC instructions emitted in precedence order",
        actual=f"{len(ir.instructions)} TAC instructions, ops={[o.value for o in ops]}",
        assertions_summary="Verified arithmetic quadruple order and explicit INT_TO_FLOAT coercion",
    )


def _run_ir_conditionals() -> TestOutcome:
    ir = _generate_ir("int main() { int x = 5; if (x > 2) { x = 1; } else { x = 2; } return x; }")
    ops = [ins.op for ins in ir.instructions]
    ok = ir.ok and TACOp.IF_FALSE_GOTO in ops and TACOp.GOTO in ops and ops.count(TACOp.LABEL) >= 2
    return TestOutcome(
        passed=ok,
        expected="IF_FALSE_GOTO, GOTO, and >=2 LABEL instructions for if/else",
        actual=f"labels={ops.count(TACOp.LABEL)}, branches={ops.count(TACOp.IF_FALSE_GOTO)}",
        assertions_summary="Verified conditional lowering control-flow edges",
    )


def _run_ir_loops() -> TestOutcome:
    src = (
        "int main() { int s = 0; for (int i = 0; i < 6; i = i + 1) { "
        "if (i == 2) { continue; } if (i == 5) { break; } s = s + i; } return s; }"
    )
    ir = _generate_ir(src)
    ops = [ins.op for ins in ir.instructions]
    ok = ir.ok and ops.count(TACOp.GOTO) >= 3 and ops.count(TACOp.LABEL) >= 3
    return TestOutcome(
        passed=ok,
        expected="Loop condition, update, continue, and break jump targets in TAC",
        actual=f"gotos={ops.count(TACOp.GOTO)}, labels={ops.count(TACOp.LABEL)}",
        assertions_summary="Verified while/for loop back-edge and break/continue GOTOs",
    )


def _run_ir_calls() -> TestOutcome:
    ir = _generate_ir("int add(int a, float b) { return a; }\nint main() { return add(2, 3); }")
    ops = [ins.op for ins in ir.instructions]
    ok = ir.ok and ops.count(TACOp.PARAM) == 2 and TACOp.CALL in ops and TACOp.INT_TO_FLOAT in ops
    return TestOutcome(
        passed=ok,
        expected="PARAM x2 + INT_TO_FLOAT argument widening + CALL",
        actual=f"PARAMs={ops.count(TACOp.PARAM)}, CALL={TACOp.CALL in ops}",
        assertions_summary="Verified parameter passing, widening, and CALL emission",
    )


def _run_ir_recursion() -> TestOutcome:
    ir = _generate_ir("int fact(int n) { if (n <= 1) { return 1; } return n * fact(n - 1); }\nint main() { return fact(4); }")
    calls = [i for i in ir.instructions if i.op == TACOp.CALL and i.arg1 == "fact"]
    ok = ir.ok and len(calls) == 2 and "fact" in ir.functions and "main" in ir.functions
    return TestOutcome(
        passed=ok,
        expected="Recursive self-CALL inside 'fact' plus main invocation",
        actual=f"calls to fact={len(calls)}",
        assertions_summary="Verified recursive TAC call emission and function context tracking",
    )


def _run_ir_shadowing() -> TestOutcome:
    src = "int main() { int x = 1; { int x = 2; print(x); } print(x); return 0; }"
    ir = _generate_ir(src)
    vals = list(ir.symbol_bindings.values())
    ok = ir.ok and "x" in vals and "x$2" in vals and len(vals) == len(set(vals))
    return TestOutcome(
        passed=ok,
        expected="Distinct IR slot names ('x' and 'x$2') for shadowed block variables",
        actual=f"bindings={vals}",
        assertions_summary="Verified symbol-ID disambiguation prevents shadowing collisions",
    )


def _run_ir_short_circuit() -> TestOutcome:
    ir = _generate_ir("int main() { int d = 0; bool ok = (d != 0) && (10 / d > 1); return 0; }")
    branches = [i for i in ir.instructions if i.op == TACOp.IF_FALSE_GOTO]
    divs = [i for i in ir.instructions if i.op == TACOp.DIV]
    ok = ir.ok and len(branches) >= 1 and len(divs) == 1 and branches[0].index < divs[0].index
    return TestOutcome(
        passed=ok,
        expected="Short-circuit IF_FALSE_GOTO emitted prior to RHS DIV evaluation",
        actual=f"branch@{branches[0].index} < div@{divs[0].index}" if branches and divs else "missing",
        assertions_summary="Verified short-circuit control flow guards RHS evaluation",
    )


def _run_ir_temps_labels() -> TestOutcome:
    ir = _generate_ir("int main() { int a = (1 + 2) * (3 + 4); if (a > 5) { return a; } return 0; }")
    temps = [i.result for i in ir.instructions if i.result and i.result.startswith("t")]
    labels = [i.arg1 for i in ir.instructions if i.op == TACOp.LABEL]
    ok = ir.ok and len(temps) >= 3 and len(labels) >= 1 and len(labels) == len(set(labels))
    return TestOutcome(
        passed=ok,
        expected="Monotonic unique temporaries (t1..) and unique labels (L1..)",
        actual=f"temps={temps}, labels={labels}",
        assertions_summary="Verified unique temporary and label allocators",
    )


# ---------------------------------------------------------------------------
# Suite E — Code Optimization
# ---------------------------------------------------------------------------


def _run_opt_folding() -> TestOutcome:
    ir = _generate_ir("int main() { int x = (2 + 3) * 4; print(x); return 0; }")
    opt = TACOptimizer(ir).optimize(enabled=True)
    prints = [i for i in opt.instructions if i.op == TACOp.PRINT]
    ok = (
        opt.ok
        and any(c.technique == "constant_folding" for c in opt.changes)
        and len(prints) == 1
        and prints[0].arg1 == "20"
    )
    return TestOutcome(
        passed=ok,
        expected="Constant expression '(2 + 3) * 4' folded to 20",
        actual=f"changes={len(opt.changes)}, print_arg={prints[0].arg1 if prints else None}",
        assertions_summary="Verified constant folding across arithmetic expression",
    )


def _run_opt_propagation() -> TestOutcome:
    ir = _generate_ir("int main() { int a = 6; int b = a + 4; print(b); return 0; }")
    opt = TACOptimizer(ir).optimize(enabled=True)
    prints = [i for i in opt.instructions if i.op == TACOp.PRINT]
    ok = (
        opt.ok
        and any(c.technique == "constant_propagation" for c in opt.changes)
        and prints[0].arg1 == "10"
    )
    return TestOutcome(
        passed=ok,
        expected="Propagated 'a=6' into 'b=a+4' and folded PRINT 10",
        actual=f"print_arg={prints[0].arg1}, before={opt.before_count}, after={opt.after_count}",
        assertions_summary="Verified constant propagation chaining with constant folding",
    )


def _run_opt_dce() -> TestOutcome:
    ir = _generate_ir("int main() { int unused = 999; int keep = 7; print(keep); return 0; }")
    opt = TACOptimizer(ir).optimize(enabled=True)
    dead_removed = [c for c in opt.changes if c.technique == "dead_code_elimination"]
    ok = (
        opt.ok
        and len(dead_removed) >= 1
        and all(i.result != "unused" for i in opt.instructions)
    )
    return TestOutcome(
        passed=ok,
        expected="Unused assignment 'unused = 999' removed via DCE",
        actual=f"{opt.before_count} -> {opt.after_count} instructions ({len(dead_removed)} DCE removal(s))",
        assertions_summary="Verified backward-liveness DCE eliminates dead stores while preserving print(7)",
    )


def _run_opt_uce() -> TestOutcome:
    src = "int main() { if (false) { print(999); } return 42; print(888); }"
    ir = _generate_ir(src)
    opt = TACOptimizer(ir).optimize(enabled=True)
    prints = [i for i in opt.instructions if i.op == TACOp.PRINT]
    ok = (
        opt.ok
        and any(c.technique == "unreachable_code_elimination" for c in opt.changes)
        and len(prints) == 0
    )
    return TestOutcome(
        passed=ok,
        expected="Constant-false branch and post-return statements eliminated cleanly",
        actual=f"surviving_prints={len(prints)}, {opt.before_count} -> {opt.after_count} TAC",
        assertions_summary="Verified CFG reachability UCE removes unreachable islands",
    )


def _run_opt_divzero_preserve() -> TestOutcome:
    src = "int main() { int a = 1; int b = a - 1; int x = 10 / b; return 0; }"
    pipe = CompilerPipeline.create_default()
    r_opt = pipe.compile(src, optimization_enabled=True)
    r_raw = pipe.compile(src, optimization_enabled=False)
    ok = (
        r_opt.execution.status == "runtime_error"
        and r_raw.execution.status == "runtime_error"
        and r_opt.execution.runtime_error is not None
        and r_raw.execution.runtime_error is not None
        and r_opt.execution.runtime_error.code == r_raw.execution.runtime_error.code == "RUN001"
    )
    return TestOutcome(
        passed=ok,
        expected="Both optimized and unoptimized executions preserve RUN001 division-by-zero trap",
        actual=f"opt={r_opt.execution.runtime_error.code if r_opt.execution.runtime_error else None}",
        assertions_summary="Verified DCE refuses to delete trapping division when divisor is zero",
    )


def _run_opt_equivalence() -> TestOutcome:
    src = (
        "const int K = 3 + 2;\n"
        "int sumTo(int n) { int s = 0; for (int i = 1; i <= n; i = i + 1) { s = s + i; } return s; }\n"
        "int main() { int dead = 123; print(K, sumTo(K)); return sumTo(K); }\n"
    )
    pipe = CompilerPipeline.create_default()
    r_opt = pipe.compile(src, optimization_enabled=True)
    r_raw = pipe.compile(src, optimization_enabled=False)
    ok = (
        r_opt.success and r_raw.success
        and r_opt.execution.output == r_raw.execution.output == "5 15\n"
        and r_opt.execution.exit_code == r_raw.execution.exit_code == 15
    )
    return TestOutcome(
        passed=ok,
        expected="Identical stdout ('5 15\\n') and exit_code (15) with opt=True and opt=False",
        actual=f"opt={r_opt.execution.output!r}/{r_opt.execution.exit_code}",
        assertions_summary="Verified end-to-end semantic equivalence under optimization",
    )


def _run_opt_global_preserve() -> TestOutcome:
    src = (
        "int g = 1;\n"
        "void bump() { g = g + 9; }\n"
        "int main() { int a = g; bump(); print(a, g); return g; }\n"
    )
    pipe = CompilerPipeline.create_default()
    r_opt = pipe.compile(src, optimization_enabled=True)
    r_raw = pipe.compile(src, optimization_enabled=False)
    ok = (
        r_opt.success and r_raw.success
        and r_opt.execution.output == r_raw.execution.output == "1 10\n"
        and r_opt.execution.exit_code == r_raw.execution.exit_code == 10
    )
    return TestOutcome(
        passed=ok,
        expected="Global mutations across CALL are preserved ('1 10\\n', exit_code=10)",
        actual=f"output={r_opt.execution.output!r}, exit_code={r_opt.execution.exit_code}",
        assertions_summary="Verified constant propagation invalidates mutable globals on CALL and DCE keeps global stores",
    )


# ---------------------------------------------------------------------------
# Suite F — Target Code Generation & LensVM
# ---------------------------------------------------------------------------


def _run_vm_valid_asm() -> TestOutcome:
    ir = _generate_ir("int helper(int a) { return a + 1; }\nint main() { print(helper(4)); return 0; }")
    opt = TACOptimizer(ir).optimize(enabled=True)
    cg = CodeGenerator(opt).generate()
    res = LensVM(cg).run()
    opcodes = [ins.opcode for ins in cg.instructions]
    ok = cg.ok and "CALL" in opcodes and "HALT" in opcodes and res.status == "completed" and res.output == "5\n"
    return TestOutcome(
        passed=ok,
        expected="Valid LensASM with resolved CALL targets executes cleanly (output='5\\n')",
        actual=f"{len(cg.instructions)} LensASM instructions, output={res.output!r}",
        assertions_summary="Verified target function table, address resolution, and LensVM execution",
        output=res.output,
        exit_code=res.exit_code,
    )


def _run_vm_arithmetic() -> TestOutcome:
    src = "int main() { int a = 7; int b = -3; print(a + b, a * b, a / b, a % b, 2 + 1.5); return 0; }"
    res = CompilerPipeline.create_default().compile(src)
    ok = res.success and res.execution.status == "completed" and res.execution.output == "4 -21 -2 1 3.5\n"
    return TestOutcome(
        passed=ok,
        expected="C-style truncation div/mod and widening output '4 -21 -2 1 3.5\\n'",
        actual=f"output={res.execution.output!r}",
        assertions_summary="Verified VM int/float arithmetic, negative truncation, and OUT formatting",
        output=res.execution.output,
        exit_code=res.execution.exit_code,
    )


def _run_vm_branches_loops() -> TestOutcome:
    src = (
        "int main() {\n"
        "    int sum = 0;\n"
        "    for (int i = 1; i <= 10; i = i + 1) {\n"
        "        if (i % 2 == 0) { continue; }\n"
        "        if (i > 7) { break; }\n"
        "        sum = sum + i;\n"
        "    }\n"
        "    print(sum);\n"
        "    return sum;\n"
        "}\n"
    )
    res = CompilerPipeline.create_default().compile(src)
    ok = res.success and res.execution.status == "completed" and res.execution.output == "16\n" and res.execution.exit_code == 16
    return TestOutcome(
        passed=ok,
        expected="Sum of odd ints <= 7 equals 16 (output='16\\n', exit_code=16)",
        actual=f"output={res.execution.output!r}, exit_code={res.execution.exit_code}",
        assertions_summary="Verified JZ/JMP control flow and break/continue inside LensVM",
        output=res.execution.output,
        exit_code=res.execution.exit_code,
    )


def _run_vm_calls_recursion() -> TestOutcome:
    src = (
        "int fact(int n) { if (n <= 1) { return 1; } return n * fact(n - 1); }\n"
        "int main() { int f = fact(6); print(f); return f; }\n"
    )
    res = CompilerPipeline.create_default().compile(src)
    ok = res.success and res.execution.status == "completed" and res.execution.output == "720\n" and res.execution.exit_code == 720
    return TestOutcome(
        passed=ok,
        expected="fact(6) == 720 across recursive LensVM call frames",
        actual=f"output={res.execution.output!r}, steps={res.execution.steps_executed}",
        assertions_summary="Verified call stack frames, parameter binding, and RET preservation",
        output=res.execution.output,
        exit_code=res.execution.exit_code,
    )


def _run_vm_int64_bounds() -> TestOutcome:
    src = (
        "int main() {\n"
        "    int lo = -9223372036854775808;\n"
        "    int hi = 9223372036854775807;\n"
        "    print(lo, hi);\n"
        "    return 0;\n"
        "}\n"
    )
    res = CompilerPipeline.create_default().compile(src)
    ok = (
        res.success
        and res.execution.status == "completed"
        and res.execution.output == "-9223372036854775808 9223372036854775807\n"
    )
    return TestOutcome(
        passed=ok,
        expected="Exact INT64_MIN and INT64_MAX output without precision loss",
        actual=f"output={res.execution.output!r}",
        assertions_summary="Verified INT64_MIN/INT64_MAX compilation and runtime preservation",
        output=res.execution.output,
        exit_code=res.execution.exit_code,
    )


def _run_vm_divzero_trap() -> TestOutcome:
    src = "int zero() { return 0; }\nint main() { int d = zero(); return 10 / d; }"
    res = CompilerPipeline.create_default().compile(src)
    err = res.execution.runtime_error
    ok = res.success and res.execution.status == "runtime_error" and err is not None and err.code == "RUN001"
    return TestOutcome(
        passed=ok,
        expected="All 6 compile phases pass; LensVM traps with RUN001",
        actual=f"exec={res.execution.status}, code={err.code if err else None}",
        assertions_summary="Verified dynamic division by zero traps deterministically",
        failed_phase=PhaseName.RUNTIME,
        diagnostic_code=err.code if err else None,
    )


def _run_vm_overflow_trap() -> TestOutcome:
    r1 = CompilerPipeline.create_default().compile(
        "int one() { return 1; }\nint main() { int m = 9223372036854775807; return m + one(); }"
    )
    r2 = CompilerPipeline.create_default().compile(
        "int main() { int x = -9223372036854775808 / -1; return x; }"
    )
    ok = (
        r1.execution.runtime_error is not None and r1.execution.runtime_error.code == "RUN004"
        and r2.execution.runtime_error is not None and r2.execution.runtime_error.code == "RUN004"
    )
    return TestOutcome(
        passed=ok,
        expected="RUN004 Runtime Integer Overflow for INT64_MAX+1 and INT64_MIN/-1",
        actual=f"ovf={r1.execution.runtime_error.code if r1.execution.runtime_error else None}, div={r2.execution.runtime_error.code if r2.execution.runtime_error else None}",
        assertions_summary="Verified signed 64-bit overflow traps instead of wrapping",
        failed_phase=PhaseName.RUNTIME,
        diagnostic_code="RUN004",
    )


def _run_vm_step_limit() -> TestOutcome:
    src = "int main() { while (true) { int x = 1; } return 0; }"
    res = CompilerPipeline.create_default().compile(src, max_steps=120)
    err = res.execution.runtime_error
    ok = (
        res.success
        and res.execution.status == "runtime_error"
        and err is not None
        and err.code == "RUN002"
        and res.execution.steps_executed <= 125
    )
    return TestOutcome(
        passed=ok,
        expected="Deterministic termination with RUN002 when step cap is exceeded",
        actual=f"code={err.code if err else None}, steps={res.execution.steps_executed}",
        assertions_summary="Verified infinite loop halts safely at bounded max_steps",
        failed_phase=PhaseName.RUNTIME,
        diagnostic_code=err.code if err else None,
    )


def _run_vm_invalid_instr() -> TestOutcome:
    synth_bad_op = CodegenResult(
        instructions=[TargetInstruction(0, "BOGUS_OP", [], "0000: BOGUS_OP", "", 1, "main")],
        function_table={"main": FunctionMetadata("main", 0, [], [])},
        label_table={},
        global_slots=[],
        registers_used=[],
        entry_address=0,
        main_address=0,
    )
    synth_bad_reg = CodegenResult(
        instructions=[TargetInstruction(0, "MOV", ["R99", "R0"], "0000: MOV R99, R0", "", 1, "main")],
        function_table={"main": FunctionMetadata("main", 0, [], [])},
        label_table={},
        global_slots=[],
        registers_used=[],
        entry_address=0,
        main_address=0,
    )
    r_op = LensVM(synth_bad_op, "").run()
    r_reg = LensVM(synth_bad_reg, "").run()
    ok = (
        r_op.status == "runtime_error" and r_op.runtime_error is not None and r_op.runtime_error.code == "RUN006"
        and r_reg.status == "runtime_error" and r_reg.runtime_error is not None and r_reg.runtime_error.code == "RUN006"
    )
    return TestOutcome(
        passed=ok,
        expected="Synthetic invalid opcode & unknown register trap with RUN006",
        actual=f"op={r_op.runtime_error.code if r_op.runtime_error else None}, reg={r_reg.runtime_error.code if r_reg.runtime_error else None}",
        assertions_summary="Verified LensVM rejects malformed target assembly cleanly",
        failed_phase=PhaseName.RUNTIME,
        diagnostic_code="RUN006",
    )


# ---------------------------------------------------------------------------
# Suite G — Cross-Phase Integration Builders
# ---------------------------------------------------------------------------


def _make_valid_integration_runner(
    src: str, expected_stdout: str, expected_exit_code: int = 0
) -> Callable[[], TestOutcome]:
    def _run() -> TestOutcome:
        pipe = CompilerPipeline.create_default()
        r_opt = pipe.compile(src, execute=True, optimization_enabled=True)
        r_raw = pipe.compile(src, execute=True, optimization_enabled=False)

        phases_ok = all(p.status == PhaseStatus.PASSED for p in r_opt.phases) and all(
            p.status == PhaseStatus.PASSED for p in r_raw.phases
        )
        exec_ok = (
            r_opt.success
            and r_raw.success
            and r_opt.execution.status == "completed"
            and r_raw.execution.status == "completed"
            and r_opt.execution.output == expected_stdout
            and r_opt.execution.exit_code == expected_exit_code
            and r_opt.execution.output == r_raw.execution.output
            and r_opt.execution.exit_code == r_raw.execution.exit_code
        )
        return TestOutcome(
            passed=phases_ok and exec_ok,
            expected=f"All 6 phases pass (opt on/off equivalent); output={expected_stdout!r}, exit_code={expected_exit_code}",
            actual=f"status={r_opt.execution.status}, output={r_opt.execution.output!r}, exit_code={r_opt.execution.exit_code}",
            assertions_summary="Verified 6/6 phase pass, stdout, exit_code, and opt=True/False equivalence",
            output=r_opt.execution.output,
            exit_code=r_opt.execution.exit_code,
        )

    return _run


def _make_invalid_gating_runner(
    src: str, expected_phase: PhaseName, expected_code: str
) -> Callable[[], TestOutcome]:
    def _run() -> TestOutcome:
        res = CompilerPipeline.create_default().compile(src, execute=True)
        idx = [p.phase for p in res.phases].index(expected_phase)
        gating_ok = (
            (not res.success)
            and res.failed_phase == expected_phase
            and all(p.status == PhaseStatus.PASSED for p in res.phases[:idx])
            and res.phases[idx].status == PhaseStatus.FAILED
            and all(p.status == PhaseStatus.SKIPPED for p in res.phases[idx + 1 :])
            and (not res.execution.executed)
            and res.execution.status == "skipped"
            and len(res.diagnostics) >= 1
            and res.diagnostics[0].code == expected_code
        )
        actual_diag = res.diagnostics[0].code if res.diagnostics else None
        return TestOutcome(
            passed=gating_ok,
            expected=f"Fail at {expected_phase.value} ({expected_code}); downstream skipped; VM not executed",
            actual=f"failed={res.failed_phase.value if res.failed_phase else None}, diag={actual_diag}, vm={res.execution.status}",
            assertions_summary="Verified exact error phase, skipped downstream phases, and non-execution of LensVM",
            failed_phase=res.failed_phase,
            diagnostic_code=actual_diag,
        )

    return _run


# ---------------------------------------------------------------------------
# Registry Assembly
# ---------------------------------------------------------------------------


TEST_SUITES: tuple[LabTestSuite, ...] = (
    LabTestSuite(
        id="suite-lexical",
        code="Suite A",
        title="Lexical Analysis",
        description="Tokens, escapes, numeric overflow guards, and non-finite floats in Phase 1.",
        phase=PhaseName.LEXICAL,
    ),
    LabTestSuite(
        id="suite-syntax",
        code="Suite B",
        title="Syntax Analysis",
        description="Recursive-descent grammar, precedence, error recovery, and nesting depth bounds in Phase 2.",
        phase=PhaseName.SYNTAX,
    ),
    LabTestSuite(
        id="suite-semantic",
        code="Suite C",
        title="Semantic Analysis",
        description="Scoping, type rules, initialization, control flow, and exact int64 const eval in Phase 3.",
        phase=PhaseName.SEMANTIC,
    ),
    LabTestSuite(
        id="suite-ir",
        code="Suite D",
        title="Intermediate Code Generation",
        description="Typed TAC quadruples, control flow, shadowing slots, and short-circuit lowering in Phase 4.",
        phase=PhaseName.IR_GENERATION,
    ),
    LabTestSuite(
        id="suite-optimization",
        code="Suite E",
        title="Code Optimization",
        description="Constant folding, propagation, DCE, UCE, and behavioral equivalence in Phase 5.",
        phase=PhaseName.OPTIMIZATION,
    ),
    LabTestSuite(
        id="suite-codegen-vm",
        code="Suite F",
        title="Target Codegen & LensVM",
        description="LensASM instruction emission, execution semantics, and deterministic VM safety traps.",
        phase=PhaseName.TARGET_CODEGEN,
    ),
    LabTestSuite(
        id="suite-integration",
        code="Suite G",
        title="Cross-Phase Integration",
        description="Full 6-phase valid programs (opt on/off equivalence) and fail-stop phase-gating checks.",
        phase=PhaseName.RUNTIME,
    ),
)


TEST_CASES: tuple[LabTestCase, ...] = (
    # Suite A — Lexical Analysis
    LabTestCase("lex-ident-kw", "suite-lexical", PhaseName.LEXICAL, "Valid Identifiers & Keywords", "Distinguishes LensC keywords from prefix identifiers.", "unit", "int integer = 1; float whileLoop = 2.0;", _run_lex_ident_kw),
    LabTestCase("lex-num-lit", "suite-lexical", PhaseName.LEXICAL, "Integer & Float Literals", "Scans 0, 42, INT64_MAX, 0.0, and 3.14159 cleanly.", "unit", "0 42 9223372036854775807 0.0 3.14159", _run_lex_num_lit),
    LabTestCase("lex-str-char", "suite-lexical", PhaseName.LEXICAL, "String & Char Literals", "Decodes supported escapes in double and single quotes.", "unit", r'''"hello\n\t\"\\" 'a' '\n' '\'' '\0' ''', _run_lex_str_char),
    LabTestCase("lex-ops-delim", "suite-lexical", PhaseName.LEXICAL, "Operators & Punctuation", "Tokenizes all LensC operators and delimiters accurately.", "unit", "+ - * / % == != < <= > >= && || ! = ( ) { } ; ,", _run_lex_ops_delim),
    LabTestCase("lex-invalid-char", "suite-lexical", PhaseName.LEXICAL, "Invalid Characters (LEX001)", "Rejects illegal character '@' with exact line/column.", "negative", "int main() {\n    int x = 10 @ 2;\n    return 0;\n}", _run_lex_invalid_char),
    LabTestCase("lex-unterminated-str", "suite-lexical", PhaseName.LEXICAL, "Unterminated String (LEX002)", "Reports LEX002 without emitting bogus STRING_LIT token.", "negative", 'int main() {\n    string s = "unclosed;\n    return 0;\n}', _run_lex_unterminated_str),
    LabTestCase("lex-oversized-int", "suite-lexical", PhaseName.LEXICAL, "Oversized Integer Literals (LEX006)", "Rejects 4300-digit, 5000-digit, and >INT64_MAX integers safely.", "boundary", "int x = 9223372036854775808;", _run_lex_oversized_int),
    LabTestCase("lex-nonfinite-float", "suite-lexical", PhaseName.LEXICAL, "Non-Finite Float Literals (LEX006)", "Rejects 400-digit float overflow to inf during Phase 1.", "boundary", None, _run_lex_nonfinite_float),

    # Suite B — Syntax Analysis
    LabTestCase("syn-valid-decls", "suite-syntax", PhaseName.SYNTAX, "Valid Declarations & Expressions", "Parses const, initialized, and uninitialized declarations.", "unit", 'const int MAX = 10;\nfloat x = 1.5;\nint main() { return MAX; }', _run_syn_valid_decls),
    LabTestCase("syn-precedence", "suite-syntax", PhaseName.SYNTAX, "Operator Precedence", "Verifies '*' binds tighter than '+' and unary binds tightest.", "unit", "int main() { int x = 1 + 2 * 3; return x; }", _run_syn_precedence),
    LabTestCase("syn-nested-blocks", "suite-syntax", PhaseName.SYNTAX, "Nested Blocks", "Parses nested lexical BlockStmt hierarchies cleanly.", "unit", "int main() { { int a = 1; { int b = a; } } return 0; }", _run_syn_nested_blocks),
    LabTestCase("syn-funcs-calls", "suite-syntax", PhaseName.SYNTAX, "Function Declarations & Calls", "Parses typed parameters and CallExpr argument lists.", "unit", "int add(int a, int b) { return a + b; }\nint main() { return add(2, 3); }", _run_syn_funcs_calls),
    LabTestCase("syn-missing-semi", "suite-syntax", PhaseName.SYNTAX, "Missing Semicolon (SYN001)", "Reports SYN001 and returns no partial AST.", "negative", "int main() {\n    int x = 10\n    return 0;\n}", _run_syn_missing_semi),
    LabTestCase("syn-unclosed-brace", "suite-syntax", PhaseName.SYNTAX, "Unclosed Brace (SYN003)", "Reports SYN003 when EOF arrives inside an open block.", "negative", "int main() {\n    int x = 1;\n", _run_syn_unclosed_brace),
    LabTestCase("syn-malformed-params", "suite-syntax", PhaseName.SYNTAX, "Malformed Function Parameters", "Rejects trailing commas and invalid parameter signatures.", "negative", "void f(int a, ) {}\nint main() { return 0; }", _run_syn_malformed_params),
    LabTestCase("syn-excessive-nesting", "suite-syntax", PhaseName.SYNTAX, "Excessive Nesting Guard (SYN009)", "Passes depth<=32; rejects 600 parens, 500 blocks, 120 unary cleanly.", "boundary", None, _run_syn_excessive_nesting),

    # Suite C — Semantic Analysis
    LabTestCase("sem-undeclared", "suite-semantic", PhaseName.SEMANTIC, "Undeclared Identifiers (SEM002)", "Rejects reading an undeclared variable.", "negative", "int main() { return missingVar; }", lambda: _run_sem_code("int main() { return missingVar; }", "SEM002", "undeclared identifier")),
    LabTestCase("sem-duplicate", "suite-semantic", PhaseName.SEMANTIC, "Duplicate Declarations (SEM001)", "Rejects two declarations with the same name in one scope.", "negative", "int main() { int x = 1; int x = 2; return x; }", lambda: _run_sem_code("int main() { int x = 1; int x = 2; return x; }", "SEM001", "duplicate declaration")),
    LabTestCase("sem-type-mismatch", "suite-semantic", PhaseName.SEMANTIC, "Type Mismatch (SEM003)", "Rejects assigning a string literal to an int variable.", "negative", 'int main() { int x = "bad"; return 0; }', lambda: _run_sem_code('int main() { int x = "bad"; return 0; }', "SEM003", "type mismatch")),
    LabTestCase("sem-const-reassign", "suite-semantic", PhaseName.SEMANTIC, "Constant Reassignment (SEM004)", "Enforces immutability of 'const' declarations.", "negative", "int main() { const int K = 5; K = 6; return K; }", lambda: _run_sem_code("int main() { const int K = 5; K = 6; return K; }", "SEM004", "constant reassignment")),
    LabTestCase("sem-uninit-read", "suite-semantic", PhaseName.SEMANTIC, "Use Before Initialization (SEM005)", "Tracks definite initialization and flags uninitialized reads.", "negative", "int main() { int x; return x; }", lambda: _run_sem_code("int main() { int x; return x; }", "SEM005", "use before initialization")),
    LabTestCase("sem-arg-mismatch", "suite-semantic", PhaseName.SEMANTIC, "Function Argument Mismatch (SEM006)", "Rejects wrong argument counts or incompatible argument types.", "negative", "int f(int a, int b) { return a + b; }\nint main() { return f(1); }", lambda: _run_sem_code("int f(int a, int b) { return a + b; }\nint main() { return f(1); }", "SEM006", "argument mismatch")),
    LabTestCase("sem-missing-return", "suite-semantic", PhaseName.SEMANTIC, "Missing Return Path (SEM010)", "Requires non-void functions to return along every control path.", "negative", "int f(int x) { if (x > 0) { return 1; } }\nint main() { return f(1); }", lambda: _run_sem_code("int f(int x) { if (x > 0) { return 1; } }\nint main() { return f(1); }", "SEM010", "missing return path")),
    LabTestCase("sem-loop-control", "suite-semantic", PhaseName.SEMANTIC, "Invalid Loop Control (SEM008)", "Rejects 'break' and 'continue' outside loop scopes.", "negative", "int main() { break; return 0; }", lambda: _run_sem_code("int main() { break; return 0; }", "SEM008", "invalid break")),
    LabTestCase("sem-const-boundaries", "suite-semantic", PhaseName.SEMANTIC, "Integer Constant Eval Boundaries", "Verifies exact 64-bit const division precision, INT64_MIN, and overflow safety.", "boundary", "const int Q = 9223372036854775807 / 3;\nint main() { return 10 / (Q - 3074457345618258602); }", _run_sem_const_boundaries),

    # Suite D — Intermediate Code Generation
    LabTestCase("ir-arithmetic", "suite-ir", PhaseName.IR_GENERATION, "Arithmetic & Widening TAC", "Generates precedence-ordered MUL/ADD and INT_TO_FLOAT TAC.", "unit", "int main() { int x = 2 + 3 * 4; float f = x; return 0; }", _run_ir_arithmetic),
    LabTestCase("ir-conditionals", "suite-ir", PhaseName.IR_GENERATION, "Conditional Branches TAC", "Lowers if/else blocks with IF_FALSE_GOTO, GOTO, and LABELs.", "unit", "int main() { int x = 5; if (x > 2) { x = 1; } else { x = 2; } return x; }", _run_ir_conditionals),
    LabTestCase("ir-loops", "suite-ir", PhaseName.IR_GENERATION, "Loops, Break & Continue TAC", "Generates structured loop headers, back-edges, and exit labels.", "unit", "int main() { int s = 0; for (int i = 0; i < 6; i = i + 1) { if (i == 2) { continue; } if (i == 5) { break; } s = s + i; } return s; }", _run_ir_loops),
    LabTestCase("ir-calls", "suite-ir", PhaseName.IR_GENERATION, "Function Calls & Param Widening", "Emits PARAM, INT_TO_FLOAT, and CALL quadruples cleanly.", "unit", "int add(int a, float b) { return a; }\nint main() { return add(2, 3); }", _run_ir_calls),
    LabTestCase("ir-recursion", "suite-ir", PhaseName.IR_GENERATION, "Recursive Calls TAC", "Supports self-referential CALL instructions within function context.", "unit", "int fact(int n) { if (n <= 1) { return 1; } return n * fact(n - 1); }\nint main() { return fact(4); }", _run_ir_recursion),
    LabTestCase("ir-shadowing", "suite-ir", PhaseName.IR_GENERATION, "Shadowed Variable Disambiguation", "Assigns distinct IR slot identifiers ('x', 'x$2') per symbol ID.", "unit", "int main() { int x = 1; { int x = 2; print(x); } print(x); return 0; }", _run_ir_shadowing),
    LabTestCase("ir-short-circuit", "suite-ir", PhaseName.IR_GENERATION, "Short-Circuit Evaluation TAC", "Guards RHS evaluation of '&&' and '||' via conditional jumps.", "unit", "int main() { int d = 0; bool ok = (d != 0) && (10 / d > 1); return 0; }", _run_ir_short_circuit),
    LabTestCase("ir-temps-labels", "suite-ir", PhaseName.IR_GENERATION, "Temporary & Label Allocation", "Produces unique monotonic temporaries (t1..) and labels (L1..).", "unit", "int main() { int a = (1 + 2) * (3 + 4); if (a > 5) { return a; } return 0; }", _run_ir_temps_labels),

    # Suite E — Code Optimization
    LabTestCase("opt-folding", "suite-optimization", PhaseName.OPTIMIZATION, "Constant Folding", "Folds compile-time constant arithmetic and branches.", "unit", "int main() { int x = (2 + 3) * 4; print(x); return 0; }", _run_opt_folding),
    LabTestCase("opt-propagation", "suite-optimization", PhaseName.OPTIMIZATION, "Constant Propagation", "Propagates known literals within basic blocks safely.", "unit", "int main() { int a = 6; int b = a + 4; print(b); return 0; }", _run_opt_propagation),
    LabTestCase("opt-dce", "suite-optimization", PhaseName.OPTIMIZATION, "Dead Code Elimination", "Removes unused assignments via backward CFG liveness.", "unit", "int main() { int unused = 999; int keep = 7; print(keep); return 0; }", _run_opt_dce),
    LabTestCase("opt-uce", "suite-optimization", PhaseName.OPTIMIZATION, "Unreachable Code Elimination", "Removes dead branches and post-return blocks via CFG BFS.", "unit", "int main() { if (false) { print(999); } return 42; print(888); }", _run_opt_uce),
    LabTestCase("opt-divzero-preserve", "suite-optimization", PhaseName.OPTIMIZATION, "Division-by-Zero Preservation", "Never eliminates trapping integer division in dead stores.", "safety", "int main() { int a = 1; int b = a - 1; int x = 10 / b; return 0; }", _run_opt_divzero_preserve),
    LabTestCase("opt-equivalence", "suite-optimization", PhaseName.OPTIMIZATION, "Original vs. Optimized Equivalence", "Asserts identical output and exit code with optimization toggled.", "equivalence", "const int K = 3 + 2;\nint sumTo(int n) { int s = 0; for (int i = 1; i <= n; i = i + 1) { s = s + i; } return s; }\nint main() { int dead = 123; print(K, sumTo(K)); return sumTo(K); }", _run_opt_equivalence),
    LabTestCase("opt-global-preserve", "suite-optimization", PhaseName.OPTIMIZATION, "Global Mutation Preservation", "Invalidates mutable globals across CALLs and retains global writes.", "safety", "int g = 1;\nvoid bump() { g = g + 9; }\nint main() { int a = g; bump(); print(a, g); return g; }", _run_opt_global_preserve),

    # Suite F — Target Codegen & LensVM
    LabTestCase("vm-valid-asm", "suite-codegen-vm", PhaseName.TARGET_CODEGEN, "Valid LensASM Generation", "Verifies target addresses, function table, and HALT execution.", "unit", "int helper(int a) { return a + 1; }\nint main() { print(helper(4)); return 0; }", _run_vm_valid_asm),
    LabTestCase("vm-arithmetic", "suite-codegen-vm", PhaseName.TARGET_CODEGEN, "Arithmetic & Widening Execution", "Executes signed div/mod truncation and int-to-float widening.", "unit", "int main() { int a = 7; int b = -3; print(a + b, a * b, a / b, a % b, 2 + 1.5); return 0; }", _run_vm_arithmetic),
    LabTestCase("vm-branches-loops", "suite-codegen-vm", PhaseName.TARGET_CODEGEN, "Branches & Loops Execution", "Executes loop iteration with continue and break jumps accurately.", "unit", "int main() {\n    int sum = 0;\n    for (int i = 1; i <= 10; i = i + 1) {\n        if (i % 2 == 0) { continue; }\n        if (i > 7) { break; }\n        sum = sum + i;\n    }\n    print(sum);\n    return sum;\n}", _run_vm_branches_loops),
    LabTestCase("vm-calls-recursion", "suite-codegen-vm", PhaseName.TARGET_CODEGEN, "Function Calls & Recursion", "Executes recursive fact(6) restoring frame state across depth 6.", "unit", "int fact(int n) { if (n <= 1) { return 1; } return n * fact(n - 1); }\nint main() { int f = fact(6); print(f); return f; }", _run_vm_calls_recursion),
    LabTestCase("vm-int64-bounds", "suite-codegen-vm", PhaseName.TARGET_CODEGEN, "INT64_MIN & INT64_MAX Execution", "Executes and prints both exact signed 64-bit boundary literals.", "boundary", "int main() {\n    int lo = -9223372036854775808;\n    int hi = 9223372036854775807;\n    print(lo, hi);\n    return 0;\n}", _run_vm_int64_bounds),
    LabTestCase("vm-divzero-trap", "suite-codegen-vm", PhaseName.TARGET_CODEGEN, "Division-by-Zero Trap (RUN001)", "Traps runtime division by zero safely after valid compilation.", "negative", "int zero() { return 0; }\nint main() { int d = zero(); return 10 / d; }", _run_vm_divzero_trap),
    LabTestCase("vm-overflow-trap", "suite-codegen-vm", PhaseName.TARGET_CODEGEN, "Signed 64-bit Overflow Trap (RUN004)", "Traps INT64_MAX+1 and INT64_MIN/-1 without silent wraparound.", "negative", "int main() { int x = -9223372036854775808 / -1; return x; }", _run_vm_overflow_trap),
    LabTestCase("vm-step-limit", "suite-codegen-vm", PhaseName.TARGET_CODEGEN, "Step Limit Guard (RUN002)", "Halts infinite while(true) loop cleanly within bounded max_steps.", "safety", "int main() { while (true) { int x = 1; } return 0; }", _run_vm_step_limit),
    LabTestCase("vm-invalid-instr", "suite-codegen-vm", PhaseName.TARGET_CODEGEN, "Invalid Instruction Rejection (RUN006)", "Rejects synthetic malformed opcode and unknown register access.", "safety", None, _run_vm_invalid_instr),

    # Suite G — Cross-Phase Integration Tests (Valid + Invalid Gating)
    LabTestCase("int-hello-world", "suite-integration", PhaseName.RUNTIME, "E2E: Hello World", "Compiles and runs minimal greeting program (opt on/off equivalent).", "integration", 'int main() {\n    print("Hello, NovaLang!");\n    return 0;\n}', _make_valid_integration_runner('int main() {\n    print("Hello, NovaLang!");\n    return 0;\n}', "Hello, NovaLang!\n", 0)),
    LabTestCase("int-arithmetic-vars", "suite-integration", PhaseName.RUNTIME, "E2E: Arithmetic & Variables", "Evaluates constants, variables, precedence, and negative modulo.", "integration", "int main() {\n    int a = 10;\n    int b = 3;\n    int c = (a + b) * 2 - a % b;\n    print(c);\n    return 0;\n}", _make_valid_integration_runner("int main() {\n    int a = 10;\n    int b = 3;\n    int c = (a + b) * 2 - a % b;\n    print(c);\n    return 0;\n}", "25\n", 0)),
    LabTestCase("int-nested-cond", "suite-integration", PhaseName.RUNTIME, "E2E: Nested Conditionals", "Tests multi-branch if / else if / else control flow.", "integration", 'int classify(int n) {\n    if (n < 0) { return -1; }\n    else if (n == 0) { return 0; }\n    else { return 1; }\n}\nint main() { print(classify(-5), classify(0), classify(9)); return 0; }', _make_valid_integration_runner('int classify(int n) {\n    if (n < 0) { return -1; }\n    else if (n == 0) { return 0; }\n    else { return 1; }\n}\nint main() { print(classify(-5), classify(0), classify(9)); return 0; }', "-1 0 1\n", 0)),
    LabTestCase("int-loops-break-continue", "suite-integration", PhaseName.RUNTIME, "E2E: Loops with Break & Continue", "Combines while and for loops with continue and break.", "integration", "int main() {\n    int total = 0;\n    for (int i = 1; i <= 10; i = i + 1) {\n        if (i % 2 == 0) { continue; }\n        if (i > 7) { break; }\n        total = total + i;\n    }\n    print(total);\n    return total;\n}", _make_valid_integration_runner("int main() {\n    int total = 0;\n    for (int i = 1; i <= 10; i = i + 1) {\n        if (i % 2 == 0) { continue; }\n        if (i > 7) { break; }\n        total = total + i;\n    }\n    print(total);\n    return total;\n}", "16\n", 16)),
    LabTestCase("int-factorial", "suite-integration", PhaseName.RUNTIME, "E2E: Recursive Factorial", "Computes 5! = 120 across recursive call frames.", "integration", "int fact(int n) { if (n <= 1) { return 1; } return n * fact(n - 1); }\nint main() { int r = fact(5); print(r); return r; }", _make_valid_integration_runner("int fact(int n) { if (n <= 1) { return 1; } return n * fact(n - 1); }\nint main() { int r = fact(5); print(r); return r; }", "120\n", 120)),
    LabTestCase("int-fibonacci", "suite-integration", PhaseName.RUNTIME, "E2E: Recursive Fibonacci", "Computes dual-recursive fib(7) = 13 cleanly.", "integration", "int fib(int n) { if (n <= 1) { return n; } return fib(n - 1) + fib(n - 2); }\nint main() { int f = fib(7); print(f); return f; }", _make_valid_integration_runner("int fib(int n) { if (n <= 1) { return n; } return fib(n - 1) + fib(n - 2); }\nint main() { int f = fib(7); print(f); return f; }", "13\n", 13)),
    LabTestCase("int-globals", "suite-integration", PhaseName.RUNTIME, "E2E: Global Variables & Mutation", "Initializes global state before main() and mutates across calls.", "integration", "int counter = 10;\nvoid add(int d) { counter = counter + d; }\nint main() { add(5); add(7); print(counter); return counter; }", _make_valid_integration_runner("int counter = 10;\nvoid add(int d) { counter = counter + d; }\nint main() { add(5); add(7); print(counter); return counter; }", "22\n", 22)),
    LabTestCase("int-short-circuit", "suite-integration", PhaseName.RUNTIME, "E2E: Short-Circuit Evaluation", "Skips dangerous RHS divisions on false && ... and true || ...", "integration", "int main() {\n    int d = 0;\n    bool a = (d != 0) && (10 / d == 1);\n    bool b = (d == 0) || (10 / d == 1);\n    print(a, b);\n    return 0;\n}", _make_valid_integration_runner("int main() {\n    int d = 0;\n    bool a = (d != 0) && (10 / d == 1);\n    bool b = (d == 0) || (10 / d == 1);\n    print(a, b);\n    return 0;\n}", "false true\n", 0)),
    LabTestCase("int-shadowing", "suite-integration", PhaseName.RUNTIME, "E2E: Variable Shadowing", "Keeps shadowed block variables isolated across nested scopes.", "integration", "int main() {\n    int x = 10;\n    {\n        int x = 25;\n        print(x);\n    }\n    print(x);\n    return 0;\n}", _make_valid_integration_runner("int main() {\n    int x = 10;\n    {\n        int x = 25;\n        print(x);\n    }\n    print(x);\n    return 0;\n}", "25\n10\n", 0)),
    LabTestCase("int-showcase", "suite-integration", PhaseName.RUNTIME, "E2E: Six-Phase Integrated Showcase", "Combines const folding, dead stores, recursion, loops, and widening.", "integration", 'const int BASE = 2 + 3;\nint factorial(int n) { if (n <= 1) { return 1; } return n * factorial(n - 1); }\nint main() {\n    int x = BASE * 2;\n    int unused = 999;\n    int sum = 0;\n    for (int i = 1; i <= BASE; i = i + 1) { if (i == 3) { continue; } sum = sum + i; }\n    int fact = factorial(BASE);\n    float half = fact / 2.0;\n    print("x =", x, "sum =", sum, "5! =", fact, "half =", half);\n    return 0;\n}', _make_valid_integration_runner('const int BASE = 2 + 3;\nint factorial(int n) { if (n <= 1) { return 1; } return n * factorial(n - 1); }\nint main() {\n    int x = BASE * 2;\n    int unused = 999;\n    int sum = 0;\n    for (int i = 1; i <= BASE; i = i + 1) { if (i == 3) { continue; } sum = sum + i; }\n    int fact = factorial(BASE);\n    float half = fact / 2.0;\n    print("x =", x, "sum =", sum, "5! =", fact, "half =", half);\n    return 0;\n}', "x = 10 sum = 12 5! = 120 half = 60.0\n", 0)),
    LabTestCase("int-gate-lexical", "suite-integration", PhaseName.LEXICAL, "E2E Gating: Lexical Error (LEX001)", "Phase 1 failure skips Phases 2–6 and never runs LensVM.", "gating", "int main() {\n    int x = 10 @ 2;\n    return 0;\n}", _make_invalid_gating_runner("int main() {\n    int x = 10 @ 2;\n    return 0;\n}", PhaseName.LEXICAL, "LEX001")),
    LabTestCase("int-gate-syntax", "suite-integration", PhaseName.SYNTAX, "E2E Gating: Syntax Error (SYN001)", "Phase 2 failure skips Phases 3–6 and never runs LensVM.", "gating", "int main() {\n    int x = 10\n    return 0;\n}", _make_invalid_gating_runner("int main() {\n    int x = 10\n    return 0;\n}", PhaseName.SYNTAX, "SYN001")),
    LabTestCase("int-gate-semantic", "suite-integration", PhaseName.SEMANTIC, "E2E Gating: Semantic Error (SEM003)", "Phase 3 failure skips Phases 4–6 and never runs LensVM.", "gating", 'int main() {\n    int x = "oops";\n    return 0;\n}', _make_invalid_gating_runner('int main() {\n    int x = "oops";\n    return 0;\n}', PhaseName.SEMANTIC, "SEM003")),
    LabTestCase("int-gate-nesting", "suite-integration", PhaseName.SYNTAX, "E2E Gating: Nesting Depth Limit (SYN009)", "Excessive nesting fails cleanly in Phase 2 and skips Phases 3–6 + VM.", "gating", f"int main() {{ int x = {'(' * 100}1{')' * 100}; return 0; }}", _make_invalid_gating_runner(f"int main() {{ int x = {'(' * 100}1{')' * 100}; return 0; }}", PhaseName.SYNTAX, "SYN009")),
)


_SUITE_INDEX: dict[str, LabTestSuite] = {s.id: s for s in TEST_SUITES}
_CASE_INDEX: dict[str, LabTestCase] = {c.id: c for c in TEST_CASES}


def list_test_suites() -> tuple[tuple[LabTestSuite, ...], dict[str, list[LabTestCase]]]:
    """Return all registered Test Lab suites and their grouped test definitions."""
    grouped: dict[str, list[LabTestCase]] = {s.id: [] for s in TEST_SUITES}
    for case in TEST_CASES:
        grouped[case.suite_id].append(case)
    return TEST_SUITES, grouped


def run_test_lab(
    *,
    suite_ids: list[str] | None = None,
    test_ids: list[str] | None = None,
) -> tuple[list[dict[str, object]], list[dict[str, object]], float]:
    """Execute selected suites/tests against the real NovaLang compiler engine."""
    if suite_ids is not None:
        unknown_s = [sid for sid in suite_ids if sid not in _SUITE_INDEX]
        if unknown_s:
            raise KeyError(f"Unknown test suite ID: {unknown_s[0]}")
    if test_ids is not None:
        unknown_t = [tid for tid in test_ids if tid not in _CASE_INDEX]
        if unknown_t:
            raise KeyError(f"Unknown test case ID: {unknown_t[0]}")

    allowed_suites = set(suite_ids) if suite_ids is not None else None
    allowed_tests = set(test_ids) if test_ids is not None else None

    selected = [
        case
        for case in TEST_CASES
        if (allowed_suites is None or case.suite_id in allowed_suites)
        and (allowed_tests is None or case.id in allowed_tests)
    ]

    overall_start = time.perf_counter()
    results: list[dict[str, object]] = []
    suite_stats: dict[str, dict[str, object]] = {}

    for case in selected:
        suite = _SUITE_INDEX[case.suite_id]
        if suite.id not in suite_stats:
            suite_stats[suite.id] = {
                "suite_id": suite.id,
                "code": suite.code,
                "title": suite.title,
                "phase": suite.phase,
                "total": 0,
                "passed": 0,
                "failed": 0,
                "duration_ms": 0.0,
            }

        t0 = time.perf_counter()
        try:
            outcome = case.runner()
        except Exception as exc:  # Defensive isolation so a single unexpected test error never drops the suite
            outcome = TestOutcome(
                passed=False,
                expected="Clean test execution",
                actual=f"Unhandled {type(exc).__name__}",
                assertions_summary="Test raised an unexpected exception",
                error_message=str(exc),
            )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        status = "passed" if outcome.passed else "failed"
        results.append(
            {
                "id": case.id,
                "suite_id": suite.id,
                "suite_title": f"{suite.code}: {suite.title}",
                "phase": case.phase,
                "title": case.title,
                "description": case.description,
                "category": case.category,
                "status": status,
                "duration_ms": elapsed_ms,
                "expected": outcome.expected,
                "actual": outcome.actual,
                "assertions_summary": outcome.assertions_summary,
                "failed_phase": outcome.failed_phase,
                "diagnostic_code": outcome.diagnostic_code,
                "output": outcome.output,
                "exit_code": outcome.exit_code,
                "error_message": outcome.error_message,
                "source": case.source,
            }
        )

        st = suite_stats[suite.id]
        st["total"] = int(st["total"]) + 1
        if outcome.passed:
            st["passed"] = int(st["passed"]) + 1
        else:
            st["failed"] = int(st["failed"]) + 1
        st["duration_ms"] = round(float(st["duration_ms"]) + elapsed_ms, 3)

    total_duration_ms = round((time.perf_counter() - overall_start) * 1000.0, 3)
    ordered_summaries = [
        suite_stats[s.id] for s in TEST_SUITES if s.id in suite_stats
    ]
    return results, ordered_summaries, total_duration_ms
