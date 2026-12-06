"""Phase 1: Character-by-character Lexical Analyzer for LensC."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
from typing import Any

from compiler.diagnostics import (
    CompilerDiagnostic,
    PhaseName,
    Severity,
    SourceSpan,
    make_diagnostic,
)
from compiler.pipeline import PhaseOutcome


class TokenType(str, Enum):
    """All token types defined by the LensC Language Specification."""

    # Keywords
    KW_INT = "KW_INT"
    KW_FLOAT = "KW_FLOAT"
    KW_BOOL = "KW_BOOL"
    KW_CHAR = "KW_CHAR"
    KW_STRING = "KW_STRING"
    KW_VOID = "KW_VOID"
    KW_CONST = "KW_CONST"
    KW_IF = "KW_IF"
    KW_ELSE = "KW_ELSE"
    KW_WHILE = "KW_WHILE"
    KW_FOR = "KW_FOR"
    KW_RETURN = "KW_RETURN"
    KW_BREAK = "KW_BREAK"
    KW_CONTINUE = "KW_CONTINUE"
    KW_PRINT = "KW_PRINT"

    # Identifiers & Literals
    IDENT = "IDENT"
    INT_LIT = "INT_LIT"
    FLOAT_LIT = "FLOAT_LIT"
    BOOL_LIT = "BOOL_LIT"
    CHAR_LIT = "CHAR_LIT"
    STRING_LIT = "STRING_LIT"

    # Operators
    PLUS = "PLUS"
    MINUS = "MINUS"
    STAR = "STAR"
    SLASH = "SLASH"
    PERCENT = "PERCENT"
    EQ = "EQ"
    NEQ = "NEQ"
    LT = "LT"
    LTE = "LTE"
    GT = "GT"
    GTE = "GTE"
    AND = "AND"
    OR = "OR"
    NOT = "NOT"
    ASSIGN = "ASSIGN"

    # Delimiters / Punctuators
    LPAREN = "LPAREN"
    RPAREN = "RPAREN"
    LBRACE = "LBRACE"
    RBRACE = "RBRACE"
    SEMICOLON = "SEMICOLON"
    COMMA = "COMMA"

    # End of Input
    EOF = "EOF"


KEYWORDS: dict[str, TokenType] = {
    "int": TokenType.KW_INT,
    "float": TokenType.KW_FLOAT,
    "bool": TokenType.KW_BOOL,
    "char": TokenType.KW_CHAR,
    "string": TokenType.KW_STRING,
    "void": TokenType.KW_VOID,
    "const": TokenType.KW_CONST,
    "if": TokenType.KW_IF,
    "else": TokenType.KW_ELSE,
    "while": TokenType.KW_WHILE,
    "for": TokenType.KW_FOR,
    "return": TokenType.KW_RETURN,
    "break": TokenType.KW_BREAK,
    "continue": TokenType.KW_CONTINUE,
    "print": TokenType.KW_PRINT,
}

TWO_CHAR_OPERATORS: dict[str, TokenType] = {
    "==": TokenType.EQ,
    "!=": TokenType.NEQ,
    "<=": TokenType.LTE,
    ">=": TokenType.GTE,
    "&&": TokenType.AND,
    "||": TokenType.OR,
}

SINGLE_CHAR_TOKENS: dict[str, TokenType] = {
    "+": TokenType.PLUS,
    "-": TokenType.MINUS,
    "*": TokenType.STAR,
    "/": TokenType.SLASH,
    "%": TokenType.PERCENT,
    "<": TokenType.LT,
    ">": TokenType.GT,
    "!": TokenType.NOT,
    "=": TokenType.ASSIGN,
    "(": TokenType.LPAREN,
    ")": TokenType.RPAREN,
    "{": TokenType.LBRACE,
    "}": TokenType.RBRACE,
    ";": TokenType.SEMICOLON,
    ",": TokenType.COMMA,
}

CHAR_ESCAPES: dict[str, str] = {
    "n": "\n",
    "t": "\t",
    "\\": "\\",
    "'": "'",
    "0": "\0",
}

STRING_ESCAPES: dict[str, str] = {
    "n": "\n",
    "t": "\t",
    "\\": "\\",
    '"': '"',
    "0": "\0",
}

INT64_MAX = 9_223_372_036_854_775_807
INT64_MIN = -9_223_372_036_854_775_808


@dataclass(frozen=True)
class Token:
    """Single lexical token with exact source coordinates."""

    index: int
    type: TokenType
    lexeme: str
    literal: int | float | bool | str | None
    span: SourceSpan

    @property
    def line(self) -> int:
        return self.span.line

    @property
    def column(self) -> int:
        return self.span.column

    @property
    def end_line(self) -> int:
        return self.span.end_line

    @property
    def end_column(self) -> int:
        return self.span.end_column

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "type": self.type.value,
            "lexeme": self.lexeme,
            "literal": self.literal,
            "line": self.span.line,
            "column": self.span.column,
            "end_line": self.span.end_line,
            "end_column": self.span.end_column,
        }


@dataclass
class LexerResult:
    """Result returned by Lexer.tokenize()."""

    tokens: list[Token]
    diagnostics: list[CompilerDiagnostic]

    @property
    def ok(self) -> bool:
        return not any(d.severity == Severity.ERROR for d in self.diagnostics)


class Lexer:
    """Deterministic character-by-character scanner for LensC source code."""

    def __init__(self, source: str) -> None:
        self._source = source
        self._length = len(source)
        self._pos = 0
        self._line = 1
        self._column = 1
        self._tokens: list[Token] = []
        self._diagnostics: list[CompilerDiagnostic] = []
        self._diag_counter = 0

    def tokenize(self) -> LexerResult:
        """Scan the entire source string into tokens and structured diagnostics."""
        while not self._at_end():
            ch = self._peek()

            # Whitespace and newlines
            if ch in (" ", "\t"):
                self._advance_on_line()
                continue
            if ch in ("\n", "\r"):
                self._advance_newline()
                continue

            # Comments
            if ch == "/" and self._peek_next() == "/":
                self._skip_line_comment()
                continue
            if ch == "/" and self._peek_next() == "*":
                self._skip_block_comment()
                continue

            # Identifiers and keywords
            if ch.isascii() and (ch.isalpha() or ch == "_"):
                self._scan_identifier_or_keyword()
                continue

            # Numeric literals (int / float)
            if ch.isascii() and ch.isdigit():
                self._scan_number()
                continue

            # String literals
            if ch == '"':
                self._scan_string()
                continue

            # Character literals
            if ch == "'":
                self._scan_char()
                continue

            # Two-character operators
            two = self._source[self._pos : self._pos + 2]
            if two in TWO_CHAR_OPERATORS:
                self._scan_two_char_operator(two, TWO_CHAR_OPERATORS[two])
                continue

            # Single-character operators and delimiters
            if ch in SINGLE_CHAR_TOKENS:
                self._scan_single_char_token(ch, SINGLE_CHAR_TOKENS[ch])
                continue

            # Unexpected character
            self._report_unexpected_char(ch)

        eof_span = SourceSpan(
            line=self._line,
            column=self._column,
            end_line=self._line,
            end_column=self._column,
            offset=self._pos,
            length=0,
        )
        self._add_token(TokenType.EOF, "", None, eof_span)
        return LexerResult(tokens=self._tokens, diagnostics=self._diagnostics)

    # ------------------------------------------------------------------
    # Character movement helpers
    # ------------------------------------------------------------------

    def _at_end(self) -> bool:
        return self._pos >= self._length

    def _peek(self) -> str:
        if self._pos >= self._length:
            return "\0"
        return self._source[self._pos]

    def _peek_next(self) -> str:
        if self._pos + 1 >= self._length:
            return "\0"
        return self._source[self._pos + 1]

    def _advance_on_line(self) -> str:
        ch = self._source[self._pos]
        self._pos += 1
        self._column += 1
        return ch

    def _advance_newline(self) -> None:
        ch = self._source[self._pos]
        if ch == "\r" and self._peek_next() == "\n":
            self._pos += 2
        else:
            self._pos += 1
        self._line += 1
        self._column = 1

    def _add_token(
        self,
        token_type: TokenType,
        lexeme: str,
        literal: int | float | bool | str | None,
        span: SourceSpan,
    ) -> None:
        self._tokens.append(
            Token(
                index=len(self._tokens),
                type=token_type,
                lexeme=lexeme,
                literal=literal,
                span=span,
            )
        )

    def _emit_error(
        self,
        *,
        code: str,
        category: str,
        message: str,
        span: SourceSpan,
        explanation: str,
        suggestion: str,
    ) -> None:
        self._diag_counter += 1
        self._diagnostics.append(
            make_diagnostic(
                diag_id=f"lex_{self._diag_counter:04d}",
                phase=PhaseName.LEXICAL,
                code=code,
                category=category,
                message=message,
                span=span,
                source=self._source,
                explanation=explanation,
                suggestion=suggestion,
            )
        )

    # ------------------------------------------------------------------
    # Comment scanners
    # ------------------------------------------------------------------

    def _skip_line_comment(self) -> None:
        # Consume '//'
        self._advance_on_line()
        self._advance_on_line()
        while not self._at_end() and self._peek() not in ("\n", "\r"):
            self._advance_on_line()

    def _skip_block_comment(self) -> None:
        start_line, start_col, start_pos = self._line, self._column, self._pos
        # Consume '/*'
        self._advance_on_line()
        self._advance_on_line()

        while not self._at_end():
            if self._peek() == "*" and self._peek_next() == "/":
                self._advance_on_line()
                self._advance_on_line()
                return
            if self._peek() in ("\n", "\r"):
                self._advance_newline()
            else:
                self._advance_on_line()

        # Reached EOF before closing '*/'
        span = SourceSpan(
            line=start_line,
            column=start_col,
            end_line=start_line,
            end_column=start_col + 2,
            offset=start_pos,
            length=2,
        )
        self._emit_error(
            code="LEX003",
            category="Unterminated Block Comment",
            message="Unterminated multi-line comment starting with '/*'",
            span=span,
            explanation=(
                "A multi-line block comment started with '/*' reached the end of the file "
                "without a matching closing '*/'."
            ),
            suggestion="Add a closing '*/' to terminate the block comment.",
        )

    # ------------------------------------------------------------------
    # Token scanners
    # ------------------------------------------------------------------

    def _scan_identifier_or_keyword(self) -> None:
        start_line, start_col, start_pos = self._line, self._column, self._pos
        while not self._at_end():
            ch = self._peek()
            if ch.isascii() and (ch.isalnum() or ch == "_"):
                self._advance_on_line()
            else:
                break

        lexeme = self._source[start_pos : self._pos]
        span = SourceSpan(
            line=start_line,
            column=start_col,
            end_line=self._line,
            end_column=self._column,
            offset=start_pos,
            length=self._pos - start_pos,
        )

        if lexeme in KEYWORDS:
            self._add_token(KEYWORDS[lexeme], lexeme, None, span)
        elif lexeme == "true":
            self._add_token(TokenType.BOOL_LIT, lexeme, True, span)
        elif lexeme == "false":
            self._add_token(TokenType.BOOL_LIT, lexeme, False, span)
        else:
            self._add_token(TokenType.IDENT, lexeme, None, span)

    def _scan_number(self) -> None:
        start_line, start_col, start_pos = self._line, self._column, self._pos

        while not self._at_end() and self._peek().isascii() and self._peek().isdigit():
            self._advance_on_line()

        is_float = False
        malformed_reason: str | None = None
        malformed_suggestion: str | None = None

        if self._peek() == ".":
            is_float = True
            self._advance_on_line()  # consume '.'
            if not (self._peek().isascii() and self._peek().isdigit()):
                malformed_reason = (
                    "Float literals in LensC require at least one digit after the decimal point."
                )
                malformed_suggestion = (
                    "Add fractional digits after '.' (for example, '12.0') or remove the '.'."
                )
            else:
                while not self._at_end() and self._peek().isascii() and self._peek().isdigit():
                    self._advance_on_line()

        # Catch chained dots (e.g. 1.2.3) or trailing identifier characters (e.g. 12abc, 3.14f)
        if not self._at_end() and (
            self._peek() == "."
            or (self._peek().isascii() and (self._peek().isalpha() or self._peek() == "_"))
        ):
            while not self._at_end():
                ch = self._peek()
                if ch == "." or (ch.isascii() and (ch.isalnum() or ch == "_")):
                    self._advance_on_line()
                else:
                    break
            if malformed_reason is None:
                lex_preview = self._source[start_pos : self._pos]
                if lex_preview.count(".") > 1:
                    malformed_reason = (
                        f"Numeric literal '{lex_preview}' contains multiple decimal points."
                    )
                    malformed_suggestion = (
                        "Keep at most one decimal point in a float literal (e.g., '1.23')."
                    )
                else:
                    malformed_reason = (
                        f"Numeric literal '{lex_preview}' has invalid trailing identifier characters."
                    )
                    malformed_suggestion = (
                        "Separate numbers and identifiers with whitespace or an operator, "
                        "and note that LensC identifiers cannot start with a digit."
                    )

        lexeme = self._source[start_pos : self._pos]
        span = SourceSpan(
            line=start_line,
            column=start_col,
            end_line=self._line,
            end_column=self._column,
            offset=start_pos,
            length=self._pos - start_pos,
        )

        if malformed_reason is not None:
            self._emit_error(
                code="LEX006",
                category="Malformed Numeric Literal",
                message=f"Invalid numeric literal '{lexeme}'",
                span=span,
                explanation=malformed_reason,
                suggestion=malformed_suggestion or "Use a valid integer or float literal.",
            )
            return

        if is_float:
            try:
                fval = float(lexeme)
            except (ValueError, OverflowError):
                fval = float("inf")
            if not math.isfinite(fval):
                self._emit_error(
                    code="LEX006",
                    category="Float Literal Overflow",
                    message=f"Floating-point literal '{lexeme}' overflows 64-bit IEEE-754 range",
                    span=span,
                    explanation=(
                        "LensC 'float' literals must convert to a finite 64-bit IEEE-754 floating-point value."
                    ),
                    suggestion="Use a smaller finite floating-point literal.",
                )
                return
            self._add_token(TokenType.FLOAT_LIT, lexeme, fval, span)
            return

        # Guard digit count before calling int() so oversized literals never trigger ValueError
        # above Python's sys.get_int_max_str_digits() limit.
        sig = lexeme.lstrip("0") or "0"
        if len(sig) > 19:
            self._emit_error(
                code="LEX006",
                category="Integer Literal Overflow",
                message=f"Integer literal '{lexeme}' exceeds signed 64-bit integer range",
                span=span,
                explanation=(
                    f"LensC 'int' literals must fit within signed 64-bit bounds "
                    f"([{INT64_MIN}, {INT64_MAX}])."
                ),
                suggestion="Use a smaller integer value or store large values as 'float'.",
            )
            return

        int_value = int(sig)
        allow_min64_magnitude = (
            int_value == INT64_MAX + 1
            and bool(self._tokens)
            and self._tokens[-1].type == TokenType.MINUS
        )
        if int_value > INT64_MAX and not allow_min64_magnitude:
            self._emit_error(
                code="LEX006",
                category="Integer Literal Overflow",
                message=f"Integer literal '{lexeme}' exceeds signed 64-bit integer range",
                span=span,
                explanation=(
                    f"LensC 'int' literals must fit within signed 64-bit bounds "
                    f"([{INT64_MIN}, {INT64_MAX}])."
                ),
                suggestion="Use a smaller integer value or store large values as 'float'.",
            )
            return

        self._add_token(TokenType.INT_LIT, lexeme, int_value, span)

    def _scan_string(self) -> None:
        start_line, start_col, start_pos = self._line, self._column, self._pos
        self._advance_on_line()  # consume opening '"'

        chars: list[str] = []
        had_escape_error = False

        while not self._at_end():
            ch = self._peek()
            if ch in ("\n", "\r"):
                break
            if ch == '"':
                self._advance_on_line()  # consume closing '"'
                lexeme = self._source[start_pos : self._pos]
                span = SourceSpan(
                    line=start_line,
                    column=start_col,
                    end_line=self._line,
                    end_column=self._column,
                    offset=start_pos,
                    length=self._pos - start_pos,
                )
                if not had_escape_error:
                    self._add_token(TokenType.STRING_LIT, lexeme, "".join(chars), span)
                return

            if ch == "\\":
                esc_line, esc_col, esc_pos = self._line, self._column, self._pos
                self._advance_on_line()  # consume '\'
                if self._at_end() or self._peek() in ("\n", "\r"):
                    break
                esc_char = self._advance_on_line()
                if esc_char in STRING_ESCAPES:
                    chars.append(STRING_ESCAPES[esc_char])
                else:
                    had_escape_error = True
                    esc_span = SourceSpan(
                        line=esc_line,
                        column=esc_col,
                        end_line=self._line,
                        end_column=self._column,
                        offset=esc_pos,
                        length=self._pos - esc_pos,
                    )
                    self._emit_error(
                        code="LEX005",
                        category="Invalid Escape Sequence",
                        message=f"Unknown escape sequence '\\{esc_char}' in string literal",
                        span=esc_span,
                        explanation=(
                            "LensC string literals only support the escape sequences "
                            "\\n, \\t, \\\\, \\\", and \\0."
                        ),
                        suggestion=(
                            "Replace with a valid escape sequence or write '\\\\' for a literal backslash."
                        ),
                    )
                continue

            chars.append(self._advance_on_line())

        # Unterminated string literal
        span = SourceSpan(
            line=start_line,
            column=start_col,
            end_line=self._line,
            end_column=self._column,
            offset=start_pos,
            length=self._pos - start_pos,
        )
        self._emit_error(
            code="LEX002",
            category="Unterminated String Literal",
            message="String literal is missing a closing '\"'",
            span=span,
            explanation=(
                "A string literal opened with '\"' reached the end of the line or file "
                "before a closing '\"' was found."
            ),
            suggestion="Add a closing '\"' at the end of the string literal.",
        )

    def _scan_char(self) -> None:
        start_line, start_col, start_pos = self._line, self._column, self._pos
        self._advance_on_line()  # consume opening '\''

        chars: list[str] = []
        had_escape_error = False

        while not self._at_end():
            ch = self._peek()
            if ch in ("\n", "\r"):
                break
            if ch == "'":
                self._advance_on_line()  # consume closing '\''
                lexeme = self._source[start_pos : self._pos]
                span = SourceSpan(
                    line=start_line,
                    column=start_col,
                    end_line=self._line,
                    end_column=self._column,
                    offset=start_pos,
                    length=self._pos - start_pos,
                )
                if had_escape_error:
                    return
                if len(chars) == 0:
                    self._emit_error(
                        code="LEX004",
                        category="Malformed Character Literal",
                        message="Empty character literal ''",
                        span=span,
                        explanation="A char literal must enclose exactly one character between single quotes.",
                        suggestion="Provide a character inside the quotes (e.g., 'a' or '\\0').",
                    )
                    return
                if len(chars) > 1:
                    self._emit_error(
                        code="LEX004",
                        category="Malformed Character Literal",
                        message=f"Character literal {lexeme} contains {len(chars)} characters",
                        span=span,
                        explanation=(
                            "Single-quoted char literals in LensC can hold only one character. "
                            "Multi-character text must use double quotes."
                        ),
                        suggestion=(
                            "Reduce to a single character or use double quotes for a string literal."
                        ),
                    )
                    return

                self._add_token(TokenType.CHAR_LIT, lexeme, chars[0], span)
                return

            if ch == "\\":
                esc_line, esc_col, esc_pos = self._line, self._column, self._pos
                self._advance_on_line()  # consume '\'
                if self._at_end() or self._peek() in ("\n", "\r"):
                    break
                esc_char = self._advance_on_line()
                if esc_char in CHAR_ESCAPES:
                    chars.append(CHAR_ESCAPES[esc_char])
                else:
                    had_escape_error = True
                    esc_span = SourceSpan(
                        line=esc_line,
                        column=esc_col,
                        end_line=self._line,
                        end_column=self._column,
                        offset=esc_pos,
                        length=self._pos - esc_pos,
                    )
                    self._emit_error(
                        code="LEX005",
                        category="Invalid Escape Sequence",
                        message=f"Unknown escape sequence '\\{esc_char}' in character literal",
                        span=esc_span,
                        explanation=(
                            "LensC character literals only support the escape sequences "
                            "\\n, \\t, \\\\, \\', and \\0."
                        ),
                        suggestion="Replace with a valid escape sequence such as '\\n' or '\\\\'.",
                    )
                continue

            chars.append(self._advance_on_line())

        # Unterminated char literal
        span = SourceSpan(
            line=start_line,
            column=start_col,
            end_line=self._line,
            end_column=self._column,
            offset=start_pos,
            length=self._pos - start_pos,
        )
        self._emit_error(
            code="LEX004",
            category="Unterminated Character Literal",
            message="Character literal is missing a closing \"'\"",
            span=span,
            explanation=(
                "A character literal opened with \"'\" reached the end of the line or file "
                "before a closing \"'\" was found."
            ),
            suggestion="Add a closing \"'\" after the character (e.g., 'a').",
        )

    def _scan_two_char_operator(self, lexeme: str, token_type: TokenType) -> None:
        start_line, start_col, start_pos = self._line, self._column, self._pos
        self._advance_on_line()
        self._advance_on_line()
        span = SourceSpan(
            line=start_line,
            column=start_col,
            end_line=self._line,
            end_column=self._column,
            offset=start_pos,
            length=2,
        )
        self._add_token(token_type, lexeme, None, span)

    def _scan_single_char_token(self, lexeme: str, token_type: TokenType) -> None:
        start_line, start_col, start_pos = self._line, self._column, self._pos
        self._advance_on_line()
        span = SourceSpan(
            line=start_line,
            column=start_col,
            end_line=self._line,
            end_column=self._column,
            offset=start_pos,
            length=1,
        )
        self._add_token(token_type, lexeme, None, span)

    def _report_unexpected_char(self, ch: str) -> None:
        start_line, start_col, start_pos = self._line, self._column, self._pos
        self._advance_on_line()
        span = SourceSpan(
            line=start_line,
            column=start_col,
            end_line=self._line,
            end_column=self._column,
            offset=start_pos,
            length=1,
        )

        if ch == "&":
            explanation = "Standalone '&' (bitwise AND) is not an operator in LensC."
            suggestion = "Use '&&' for logical AND."
        elif ch == "|":
            explanation = "Standalone '|' (bitwise OR) is not an operator in LensC."
            suggestion = "Use '||' for logical OR."
        elif ch == "." and self._peek().isascii() and self._peek().isdigit():
            explanation = "Float literals in LensC cannot begin with a leading decimal point."
            suggestion = "Prefix with '0' (for example, '0.5')."
        else:
            explanation = f"The character {ch!r} is not part of the LensC lexical alphabet."
            suggestion = f"Remove or replace {ch!r} with a valid LensC token."

        self._emit_error(
            code="LEX001",
            category="Unexpected Character",
            message=f"Unexpected character {ch!r}",
            span=span,
            explanation=explanation,
            suggestion=suggestion,
        )


def run_lexical_phase(
    source: str,
    _artifact: Any,
    _options: dict[str, Any],
) -> PhaseOutcome:
    """Pipeline handler for Phase 1: Lexical Analysis."""
    result = Lexer(source).tokenize()
    serialized_tokens = [tok.to_dict() for tok in result.tokens]

    if not result.ok:
        err_count = sum(1 for d in result.diagnostics if d.severity == Severity.ERROR)
        return PhaseOutcome(
            artifact=None,
            data=None,
            summary=f"Lexical Analysis failed with {err_count} error(s)",
            diagnostics=result.diagnostics,
        )

    return PhaseOutcome(
        artifact=result.tokens,
        data={
            "token_count": len(serialized_tokens),
            "tokens": serialized_tokens,
        },
        summary=f"{len(serialized_tokens)} tokens generated",
        diagnostics=result.diagnostics,
    )
