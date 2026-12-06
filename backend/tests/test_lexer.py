"""Comprehensive automated tests for Phase 1: Lexical Analysis."""

from compiler.diagnostics import PhaseName, Severity
from compiler.lexer import Lexer, TokenType, run_lexical_phase
from compiler.pipeline import CompilerPipeline, ExecutionResult, PhaseOutcome, PhaseStatus


def test_valid_variable_declarations() -> None:
    src = 'const int MAX = 100;\nfloat rate = 2.5;\nbool ok = true;\nchar c = \'a\';\nstring s = "hi";'
    result = Lexer(src).tokenize()

    assert result.ok is True
    assert result.diagnostics == []

    types = [t.type for t in result.tokens]
    assert types == [
        TokenType.KW_CONST, TokenType.KW_INT, TokenType.IDENT, TokenType.ASSIGN, TokenType.INT_LIT, TokenType.SEMICOLON,
        TokenType.KW_FLOAT, TokenType.IDENT, TokenType.ASSIGN, TokenType.FLOAT_LIT, TokenType.SEMICOLON,
        TokenType.KW_BOOL, TokenType.IDENT, TokenType.ASSIGN, TokenType.BOOL_LIT, TokenType.SEMICOLON,
        TokenType.KW_CHAR, TokenType.IDENT, TokenType.ASSIGN, TokenType.CHAR_LIT, TokenType.SEMICOLON,
        TokenType.KW_STRING, TokenType.IDENT, TokenType.ASSIGN, TokenType.STRING_LIT, TokenType.SEMICOLON,
        TokenType.EOF,
    ]
    assert result.tokens[4].literal == 100
    assert result.tokens[9].literal == 2.5
    assert result.tokens[14].literal is True
    assert result.tokens[19].literal == "a"
    assert result.tokens[24].literal == "hi"


def test_all_supported_keywords() -> None:
    src = (
        "int float bool char string void const "
        "if else while for return break continue print true false"
    )
    result = Lexer(src).tokenize()
    assert result.ok is True

    expected = [
        TokenType.KW_INT,
        TokenType.KW_FLOAT,
        TokenType.KW_BOOL,
        TokenType.KW_CHAR,
        TokenType.KW_STRING,
        TokenType.KW_VOID,
        TokenType.KW_CONST,
        TokenType.KW_IF,
        TokenType.KW_ELSE,
        TokenType.KW_WHILE,
        TokenType.KW_FOR,
        TokenType.KW_RETURN,
        TokenType.KW_BREAK,
        TokenType.KW_CONTINUE,
        TokenType.KW_PRINT,
        TokenType.BOOL_LIT,
        TokenType.BOOL_LIT,
        TokenType.EOF,
    ]
    assert [t.type for t in result.tokens] == expected
    assert result.tokens[-3].literal is True
    assert result.tokens[-2].literal is False


def test_identifiers_and_keyword_prefix_distinction() -> None:
    src = "integer _temp count2 falseFlag TRUE Int"
    result = Lexer(src).tokenize()
    assert result.ok is True
    non_eof = result.tokens[:-1]
    assert [t.type for t in non_eof] == [TokenType.IDENT] * 6
    assert [t.lexeme for t in non_eof] == [
        "integer",
        "_temp",
        "count2",
        "falseFlag",
        "TRUE",
        "Int",
    ]


def test_integer_and_floating_point_literals() -> None:
    src = "0 42 9223372036854775807 0.0 3.14159 100.25"
    result = Lexer(src).tokenize()
    assert result.ok is True
    non_eof = result.tokens[:-1]
    assert [t.type for t in non_eof] == [
        TokenType.INT_LIT,
        TokenType.INT_LIT,
        TokenType.INT_LIT,
        TokenType.FLOAT_LIT,
        TokenType.FLOAT_LIT,
        TokenType.FLOAT_LIT,
    ]
    assert [t.literal for t in non_eof] == [
        0,
        42,
        9_223_372_036_854_775_807,
        0.0,
        3.14159,
        100.25,
    ]


def test_string_and_character_literals_with_valid_escapes() -> None:
    src = r'''"hello\n\t\\\"world\0" 'a' '\n' '\t' '\\' '\'' '\0' '''
    result = Lexer(src).tokenize()
    assert result.ok is True
    non_eof = result.tokens[:-1]
    assert non_eof[0].type == TokenType.STRING_LIT
    assert non_eof[0].literal == 'hello\n\t\\"world\0'
    assert [t.literal for t in non_eof[1:]] == ["a", "\n", "\t", "\\", "'", "\0"]


def test_arithmetic_and_logical_operators() -> None:
    src = "+ - * / % && || ! ="
    result = Lexer(src).tokenize()
    assert result.ok is True
    assert [t.type for t in result.tokens[:-1]] == [
        TokenType.PLUS,
        TokenType.MINUS,
        TokenType.STAR,
        TokenType.SLASH,
        TokenType.PERCENT,
        TokenType.AND,
        TokenType.OR,
        TokenType.NOT,
        TokenType.ASSIGN,
    ]


def test_relational_and_delimiter_tokens() -> None:
    src = "== != < <= > >= ( ) { } ; ,"
    result = Lexer(src).tokenize()
    assert result.ok is True
    assert [t.type for t in result.tokens[:-1]] == [
        TokenType.EQ,
        TokenType.NEQ,
        TokenType.LT,
        TokenType.LTE,
        TokenType.GT,
        TokenType.GTE,
        TokenType.LPAREN,
        TokenType.RPAREN,
        TokenType.LBRACE,
        TokenType.RBRACE,
        TokenType.SEMICOLON,
        TokenType.COMMA,
    ]


def test_single_line_comments_skipped_correctly() -> None:
    src = "int x = 1; // assign one\nint y = 2; // EOF comment"
    result = Lexer(src).tokenize()
    assert result.ok is True
    assert [t.lexeme for t in result.tokens[:-1]] == [
        "int", "x", "=", "1", ";",
        "int", "y", "=", "2", ";",
    ]
    # 'int' on line 2 must start at column 1
    assert result.tokens[5].line == 2
    assert result.tokens[5].column == 1


def test_multiline_comments_skipped_with_accurate_line_tracking() -> None:
    src = "int a;\n/* block\n   comment\n   end */ int b;"
    result = Lexer(src).tokenize()
    assert result.ok is True
    int_b = result.tokens[3]
    assert int_b.lexeme == "int"
    assert int_b.line == 4
    assert int_b.column == 11
    assert int_b.end_line == 4
    assert int_b.end_column == 14


def test_exact_line_column_and_crlf_tracking() -> None:
    src = "int main() {\r\n\treturn 42;\r\n}"
    result = Lexer(src).tokenize()
    assert result.ok is True

    tok_main = result.tokens[1]
    assert (tok_main.line, tok_main.column, tok_main.end_line, tok_main.end_column) == (1, 5, 1, 9)

    tok_ret = result.tokens[5]
    assert tok_ret.lexeme == "return"
    assert (tok_ret.line, tok_ret.column, tok_ret.end_line, tok_ret.end_column) == (2, 2, 2, 8)

    tok_42 = result.tokens[6]
    assert (tok_42.line, tok_42.column, tok_42.end_line, tok_42.end_column) == (2, 9, 2, 11)

    tok_rbrace = result.tokens[8]
    assert (tok_rbrace.line, tok_rbrace.column) == (3, 1)


def test_unexpected_characters_and_single_bitwise_hints() -> None:
    src = "int x = 10 @ 2;\nbool b = a & c | d;"
    result = Lexer(src).tokenize()
    assert result.ok is False
    assert len(result.diagnostics) == 3

    d0, d1, d2 = result.diagnostics
    assert all(d.phase == PhaseName.LEXICAL for d in result.diagnostics)
    assert all(d.code == "LEX001" for d in result.diagnostics)
    assert all(d.severity == Severity.ERROR for d in result.diagnostics)

    assert (d0.span.line, d0.span.column) == (1, 12)
    assert "^" in d0.source_snippet
    assert "&&" in d1.suggestion
    assert "||" in d2.suggestion


def test_unterminated_string_literal() -> None:
    src = 'int main() {\n    string s = "unclosed;\n    return 0;\n}'
    result = Lexer(src).tokenize()
    assert result.ok is False
    assert len(result.diagnostics) == 1
    diag = result.diagnostics[0]
    assert diag.code == "LEX002"
    assert diag.phase == PhaseName.LEXICAL
    assert (diag.span.line, diag.span.column) == (2, 16)
    assert "closing '\"'" in diag.suggestion
    # Ensure no bogus STRING_LIT token was emitted for the invalid string
    assert all(t.type != TokenType.STRING_LIT for t in result.tokens)
    # Recovery still scanned line 3
    assert any(t.type == TokenType.KW_RETURN and t.line == 3 for t in result.tokens)


def test_unterminated_block_comment() -> None:
    src = "int x = 1;\n/* comment never closed\nint y = 2;"
    result = Lexer(src).tokenize()
    assert result.ok is False
    assert len(result.diagnostics) == 1
    diag = result.diagnostics[0]
    assert diag.code == "LEX003"
    assert diag.category == "Unterminated Block Comment"
    assert (diag.span.line, diag.span.column, diag.span.end_column) == (2, 1, 3)
    assert "*/" in diag.suggestion


def test_invalid_escape_sequences_in_string_and_char() -> None:
    src = r'''string s = "bad\qescape"; char c = '\z';'''
    result = Lexer(src).tokenize()
    assert result.ok is False
    assert len(result.diagnostics) == 2
    assert all(d.code == "LEX005" for d in result.diagnostics)
    assert (result.diagnostics[0].span.line, result.diagnostics[0].span.column) == (1, 16)
    assert (result.diagnostics[1].span.line, result.diagnostics[1].span.column) == (1, 37)
    # Invalid escaped literals must not emit misleading STRING_LIT / CHAR_LIT tokens
    assert all(t.type not in (TokenType.STRING_LIT, TokenType.CHAR_LIT) for t in result.tokens)


def test_malformed_char_and_numeric_literals() -> None:
    src = "char e = ''; char m = 'ab'; char u = 'x\nfloat f1 = 12.; float f2 = 1.2.3; int n = 12abc; float f3 = .5;"
    result = Lexer(src).tokenize()
    assert result.ok is False
    codes = [d.code for d in result.diagnostics]
    assert codes == ["LEX004", "LEX004", "LEX004", "LEX006", "LEX006", "LEX006", "LEX001"]
    assert "0.5" in result.diagnostics[-1].suggestion


def test_integer_overflow_literal() -> None:
    src = "int big = 9223372036854775808;"
    result = Lexer(src).tokenize()
    assert result.ok is False
    assert len(result.diagnostics) == 1
    assert result.diagnostics[0].code == "LEX006"
    assert result.diagnostics[0].category == "Integer Literal Overflow"


def test_focused_edge_cases_regression() -> None:
    # 1 & 3: Valid escaped newline and escaped quotes
    r1 = Lexer(r'"hello\nworld" "say \"hello\""').tokenize()
    assert r1.ok is True
    assert [t.literal for t in r1.tokens[:-1]] == ["hello\nworld", 'say "hello"']

    # 2: Actual newline inside string literal
    r2 = Lexer('"hello\nworld"').tokenize()
    assert r2.ok is False
    assert [d.code for d in r2.diagnostics] == ["LEX002", "LEX002"]

    # 9a & 9b: Negated INT64_MAX vs unary MINUS + 2^63
    r_neg_max = Lexer("-9223372036854775807").tokenize()
    assert r_neg_max.ok is True
    assert [t.type for t in r_neg_max.tokens] == [TokenType.MINUS, TokenType.INT_LIT, TokenType.EOF]
    assert r_neg_max.tokens[1].literal == 9_223_372_036_854_775_807

    r_min64 = Lexer("-9223372036854775808").tokenize()
    assert r_min64.ok is True
    assert [t.type for t in r_min64.tokens] == [TokenType.MINUS, TokenType.INT_LIT, TokenType.EOF]
    assert r_min64.tokens[1].literal == 9_223_372_036_854_775_808

    r_below_min64 = Lexer("-9223372036854775809").tokenize()
    assert r_below_min64.ok is False
    assert r_below_min64.diagnostics[0].code == "LEX006"

    # 11: Consecutive operators
    r_ops = Lexer("=== && !=").tokenize()
    assert r_ops.ok is True
    assert [t.type for t in r_ops.tokens] == [
        TokenType.EQ,
        TokenType.ASSIGN,
        TokenType.AND,
        TokenType.NEQ,
        TokenType.EOF,
    ]


def test_multiple_lexical_errors_in_one_source_file() -> None:
    src = (
        "int a = 10 $ 2;\n"
        'string s = "oops\n'
        "float f = 1.2.3;\n"
        "/* unclosed"
    )
    result = Lexer(src).tokenize()
    assert result.ok is False
    assert [d.code for d in result.diagnostics] == ["LEX001", "LEX002", "LEX006", "LEX003"]
    assert [d.span.line for d in result.diagnostics] == [1, 2, 3, 4]


def test_empty_and_whitespace_only_source_input() -> None:
    for src in ("", "   \n\t\r\n  "):
        result = Lexer(src).tokenize()
        assert result.ok is True
        assert result.diagnostics == []
        assert len(result.tokens) == 1
        assert result.tokens[0].type == TokenType.EOF
        assert result.tokens[0].lexeme == ""


def test_pipeline_phase_gating_after_lexical_failure() -> None:
    downstream_invoked = False
    vm_invoked = False

    def fail_if_called(source: str, artifact: object, options: dict[str, object]) -> PhaseOutcome:
        nonlocal downstream_invoked
        downstream_invoked = True
        return PhaseOutcome()

    def vm_fail_if_called(source: str, target: object, max_steps: int) -> ExecutionResult:
        nonlocal vm_invoked
        vm_invoked = True
        return ExecutionResult(executed=True, status="completed")

    pipeline = CompilerPipeline(
        phase_handlers={
            PhaseName.LEXICAL: run_lexical_phase,
            PhaseName.SYNTAX: fail_if_called,
            PhaseName.SEMANTIC: fail_if_called,
            PhaseName.IR_GENERATION: fail_if_called,
            PhaseName.OPTIMIZATION: fail_if_called,
            PhaseName.TARGET_CODEGEN: fail_if_called,
        },
        vm_handler=vm_fail_if_called,
    )

    res = pipeline.compile("int main() {\n    int x = 10 @ 2;\n    return 0;\n}")
    assert res.success is False
    assert res.failed_phase == PhaseName.LEXICAL
    assert downstream_invoked is False
    assert vm_invoked is False
    assert res.execution.executed is False
    assert res.execution.status == "skipped"
    assert [p.status for p in res.phases] == [
        PhaseStatus.FAILED,
        PhaseStatus.SKIPPED,
        PhaseStatus.SKIPPED,
        PhaseStatus.SKIPPED,
        PhaseStatus.SKIPPED,
        PhaseStatus.SKIPPED,
    ]
    assert res.phases[0].data is None
    assert all(p.data is None for p in res.phases[1:])
    assert res.phases[1].summary == "Stopped: Lexical Analysis failed"
    assert len(res.diagnostics) == 1
    assert res.diagnostics[0].code == "LEX001"


def test_pipeline_default_valid_source_emits_real_tokens_without_fabricating_future_phases() -> None:
    pipeline = CompilerPipeline(
        phase_handlers={PhaseName.LEXICAL: run_lexical_phase},
        allow_partial=True,
    )
    res = pipeline.compile("int main() { return 0; }")

    assert res.failed_phase is None
    assert res.phases[0].status == PhaseStatus.PASSED
    assert res.phases[0].data is not None
    assert res.phases[0].data["token_count"] == 10
    assert [p.status for p in res.phases[1:]] == [PhaseStatus.SKIPPED] * 5
    assert all(p.data is None for p in res.phases[1:])
    assert res.execution.status == "skipped"


def test_oversized_integer_and_non_finite_float_literals() -> None:
    # 4,300-digit and 5,000-digit integer literals must emit LEX006 without crashing int()
    for digit_count in (4300, 5000):
        huge = "9" * digit_count
        src = f"int main() {{\n    int x = {huge};\n    return 0;\n}}"
        res = Lexer(src).tokenize()
        assert res.ok is False
        assert len(res.diagnostics) == 1
        d = res.diagnostics[0]
        assert d.code == "LEX006"
        assert d.category == "Integer Literal Overflow"
        assert (d.span.line, d.span.column, d.span.end_column) == (2, 13, 13 + digit_count)
        assert all(not (t.line == 2 and t.type == TokenType.INT_LIT) for t in res.tokens)

    # Leading zeros + oversized significant digits still emit LEX006 cleanly; padded 0 stays valid
    res_pad_over = Lexer("int x = " + ("0" * 5000) + ("9" * 20) + ";").tokenize()
    assert res_pad_over.ok is False
    assert res_pad_over.diagnostics[0].code == "LEX006"

    res_pad_zero = Lexer("int x = " + ("0" * 5000) + ";").tokenize()
    assert res_pad_zero.ok is True
    assert res_pad_zero.tokens[3].literal == 0

    # Positive 2^63 and unary +2^63 must still fail in lexer
    for bad_src in ("int a = 9223372036854775808;", "int a = +9223372036854775808;"):
        r_pos = Lexer(bad_src).tokenize()
        assert r_pos.ok is False
        assert r_pos.diagnostics[0].code == "LEX006"

    # Non-finite floating-point overflow (400 digits before decimal point -> float inf)
    big_float = ("9" * 400) + ".0"
    f_src = f"int main() {{\n    float f = {big_float};\n    return 0;\n}}"
    f_res = Lexer(f_src).tokenize()
    assert f_res.ok is False
    assert len(f_res.diagnostics) == 1
    fd = f_res.diagnostics[0]
    assert fd.code == "LEX006"
    assert fd.category == "Float Literal Overflow"
    assert (fd.span.line, fd.span.column, fd.span.end_column) == (2, 15, 15 + len(big_float))
    assert all(t.type != TokenType.FLOAT_LIT for t in f_res.tokens)

    # Valid finite large float continues to tokenize cleanly
    fin = Lexer("float ok = 123456789012345.5;").tokenize()
    assert fin.ok is True
    assert fin.tokens[3].type == TokenType.FLOAT_LIT
    assert fin.tokens[3].literal == 123456789012345.5
