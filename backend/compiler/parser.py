"""Phase 2: Hand-written Recursive-Descent Parser for LensC."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from compiler.ast_nodes import (
    AssignStmt,
    ASTNode,
    BlockStmt,
    BreakStmt,
    CallExpr,
    ContinueStmt,
    Expr,
    ExprStmt,
    ForStmt,
    FunctionDecl,
    IdentifierExpr,
    IfStmt,
    LiteralExpr,
    ParamNode,
    PrintStmt,
    Program,
    ReturnStmt,
    Stmt,
    UnaryExpr,
    BinaryExpr,
    VarDecl,
    WhileStmt,
    count_ast_nodes,
)
from compiler.diagnostics import (
    CompilerDiagnostic,
    PhaseName,
    Severity,
    SourceSpan,
    make_diagnostic,
)
from compiler.lexer import INT64_MAX, INT64_MIN, Token, TokenType
from compiler.pipeline import PhaseOutcome

TYPE_TOKEN_MAP: dict[TokenType, str] = {
    TokenType.KW_INT: "int",
    TokenType.KW_FLOAT: "float",
    TokenType.KW_BOOL: "bool",
    TokenType.KW_CHAR: "char",
    TokenType.KW_STRING: "string",
}

TOP_LEVEL_STARTERS: frozenset[TokenType] = frozenset(
    {
        TokenType.KW_INT,
        TokenType.KW_FLOAT,
        TokenType.KW_BOOL,
        TokenType.KW_CHAR,
        TokenType.KW_STRING,
        TokenType.KW_VOID,
        TokenType.KW_CONST,
    }
)

STATEMENT_STARTERS: frozenset[TokenType] = frozenset(
    {
        TokenType.KW_INT,
        TokenType.KW_FLOAT,
        TokenType.KW_BOOL,
        TokenType.KW_CHAR,
        TokenType.KW_STRING,
        TokenType.KW_CONST,
        TokenType.KW_IF,
        TokenType.KW_WHILE,
        TokenType.KW_FOR,
        TokenType.KW_RETURN,
        TokenType.KW_PRINT,
        TokenType.KW_BREAK,
        TokenType.KW_CONTINUE,
        TokenType.LBRACE,
    }
)


DEFAULT_MAX_NESTING_DEPTH = 32


class _ParseError(Exception):
    """Internal control-flow exception raised after recording a syntax diagnostic."""


class _NestingLimitError(Exception):
    """Internal control-flow exception raised when parser nesting exceeds the safety limit."""


@dataclass
class ParseResult:
    """Result returned by Parser.parse()."""

    ast: Program | None
    diagnostics: list[CompilerDiagnostic]

    @property
    def ok(self) -> bool:
        return not any(d.severity == Severity.ERROR for d in self.diagnostics)


class Parser:
    """Recursive-descent parser implementing the LensC EBNF grammar."""

    def __init__(
        self,
        tokens: list[Token],
        source: str,
        *,
        max_nesting_depth: int = DEFAULT_MAX_NESTING_DEPTH,
    ) -> None:
        self._tokens = tokens
        self._source = source
        self._max_nesting_depth = max_nesting_depth
        self._nesting_depth = 0
        self._pos = 0
        self._node_counter = 0
        self._diag_counter = 0
        self._diagnostics: list[CompilerDiagnostic] = []

    def parse(self) -> ParseResult:
        """Parse the token stream into a Program AST and syntax diagnostics."""
        declarations: list[ASTNode] = []

        while not self._at_end():
            loop_start_pos = self._pos
            try:
                decl = self._parse_top_level_decl()
                declarations.append(decl)
            except _NestingLimitError:
                return ParseResult(ast=None, diagnostics=self._diagnostics)
            except _ParseError:
                self._synchronize(stop_tokens=TOP_LEVEL_STARTERS | {TokenType.RBRACE})
                if self._pos == loop_start_pos and not self._at_end():
                    self._advance()

        if self._diagnostics:
            return ParseResult(ast=None, diagnostics=self._diagnostics)

        if declarations:
            program_span = SourceSpan.merge(declarations[0].span, declarations[-1].span)
        else:
            eof_tok = self._peek()
            program_span = eof_tok.span

        program = Program(
            node_id=self._next_node_id(),
            span=program_span,
            declarations=declarations,
        )
        return ParseResult(ast=program, diagnostics=self._diagnostics)

    # ------------------------------------------------------------------
    # Token stream helpers
    # ------------------------------------------------------------------

    def _at_end(self) -> bool:
        return self._peek().type == TokenType.EOF

    def _peek(self) -> Token:
        if self._pos >= len(self._tokens):
            return self._tokens[-1]
        return self._tokens[self._pos]

    def _peek_next(self) -> Token:
        if self._pos + 1 >= len(self._tokens):
            return self._tokens[-1]
        return self._tokens[self._pos + 1]

    def _previous(self) -> Token:
        idx = max(0, self._pos - 1)
        return self._tokens[idx]

    def _advance(self) -> Token:
        tok = self._peek()
        if tok.type != TokenType.EOF:
            self._pos += 1
        return tok

    def _check(self, token_type: TokenType) -> bool:
        return self._peek().type == token_type

    def _match(self, *token_types: TokenType) -> Token | None:
        if self._peek().type in token_types:
            return self._advance()
        return None

    def _next_node_id(self) -> str:
        self._node_counter += 1
        return f"ast_{self._node_counter:04d}"

    # ------------------------------------------------------------------
    # Diagnostics & synchronization
    # ------------------------------------------------------------------

    def _emit_error(
        self,
        *,
        code: str,
        category: str,
        message: str,
        span: SourceSpan,
        explanation: str,
        suggestion: str,
    ) -> _ParseError:
        self._diag_counter += 1
        self._diagnostics.append(
            make_diagnostic(
                diag_id=f"syn_{self._diag_counter:04d}",
                phase=PhaseName.SYNTAX,
                code=code,
                category=category,
                message=message,
                span=span,
                source=self._source,
                explanation=explanation,
                suggestion=suggestion,
            )
        )
        return _ParseError()

    def _emit_nesting_error(self, context: str, span: SourceSpan) -> _NestingLimitError:
        self._emit_error(
            code="SYN009",
            category="Nesting Depth Limit Exceeded",
            message=f"Maximum nesting depth of {self._max_nesting_depth} exceeded in {context}",
            span=span,
            explanation=(
                f"LensC limits nested constructs (such as {context}) to {self._max_nesting_depth} levels "
                "to prevent parser stack overflow and oversized AST serialization."
            ),
            suggestion=f"Flatten or simplify deeply nested {context} constructs.",
        )
        return _NestingLimitError()

    @contextmanager
    def _nesting_guard(self, context: str, span: SourceSpan) -> Iterator[None]:
        self._nesting_depth += 1
        try:
            if self._nesting_depth > self._max_nesting_depth:
                raise self._emit_nesting_error(context, span)
            yield
        finally:
            self._nesting_depth -= 1

    def _missing_semicolon_span(self) -> SourceSpan:
        if self._pos > 0:
            prev = self._previous()
            return SourceSpan.point(
                line=prev.end_line,
                column=prev.end_column,
                offset=prev.span.offset + prev.span.length,
            )
        return self._peek().span

    def _expect_semicolon(self, context: str) -> Token | None:
        if self._check(TokenType.SEMICOLON):
            return self._advance()
        tok = self._peek()
        found = "end of file" if tok.type == TokenType.EOF else f"'{tok.lexeme}'"
        self._emit_error(
            code="SYN001",
            category="Missing Semicolon",
            message=f"Expected ';' after {context}, found {found}",
            span=self._missing_semicolon_span(),
            explanation=f"In LensC, every {context} must terminate with a semicolon ';'.",
            suggestion=f"Add ';' at the end of the {context}.",
        )
        # Do not consume the next statement starter so recovery keeps parsing subsequent statements.
        return None

    def _expect_rparen(
        self,
        context: str,
        *,
        recover_on: frozenset[TokenType] = frozenset(),
    ) -> Token:
        if self._check(TokenType.RPAREN):
            return self._advance()
        tok = self._peek()
        found = "end of file" if tok.type == TokenType.EOF else f"'{tok.lexeme}'"
        err = self._emit_error(
            code="SYN002",
            category="Missing Closing Parenthesis",
            message=f"Expected ')' to close {context}, found {found}",
            span=tok.span if tok.type != TokenType.EOF else self._missing_semicolon_span(),
            explanation=f"The opening '(' for {context} was not matched with a closing ')'.",
            suggestion=f"Insert ')' to close {context}.",
        )
        if tok.type in recover_on:
            return tok
        raise err

    def _expect_identifier(self, context: str) -> Token:
        if self._check(TokenType.IDENT):
            return self._advance()
        tok = self._peek()
        found = "end of file" if tok.type == TokenType.EOF else f"'{tok.lexeme}'"
        raise self._emit_error(
            code="SYN005",
            category="Missing Identifier",
            message=f"Expected identifier for {context}, found {found}",
            span=tok.span,
            explanation=f"A valid variable, parameter, or function name was expected for {context}.",
            suggestion=f"Provide a valid LensC identifier name for {context}.",
        )

    def _synchronize(self, stop_tokens: frozenset[TokenType]) -> None:
        """Advance tokens until a safe synchronization boundary is reached."""
        if self._at_end():
            return
        if self._check(TokenType.SEMICOLON):
            self._advance()
            return

        # Always advance past the offending token first to guarantee forward progress.
        self._advance()
        while not self._at_end():
            if self._previous().type == TokenType.SEMICOLON:
                return
            if self._peek().type in stop_tokens:
                return
            self._advance()

    # ------------------------------------------------------------------
    # Top-level declarations
    # ------------------------------------------------------------------

    def _parse_top_level_decl(self) -> ASTNode:
        tok = self._peek()

        if tok.type == TokenType.KW_CONST:
            return self._parse_const_decl()

        if tok.type == TokenType.KW_VOID:
            ret_tok = self._advance()
            name_tok = self._expect_identifier("function name")
            if not self._check(TokenType.LPAREN):
                raise self._emit_error(
                    code="SYN007",
                    category="Invalid Function Declaration",
                    message=f"Expected '(' after function name '{name_tok.lexeme}'",
                    span=self._peek().span,
                    explanation=(
                        "'void' can only be used as a function return type, not for variable declarations."
                    ),
                    suggestion=f"Add parameter list '()' after '{name_tok.lexeme}' or use a value type.",
                )
            return self._finish_function_decl(ret_tok, "void", name_tok)

        if tok.type in TYPE_TOKEN_MAP:
            type_tok = self._advance()
            type_name = TYPE_TOKEN_MAP[type_tok.type]
            name_tok = self._expect_identifier("declaration name")
            if self._check(TokenType.LPAREN):
                return self._finish_function_decl(type_tok, type_name, name_tok)
            return self._finish_var_decl(type_tok, type_name, name_tok)

        found = "end of file" if tok.type == TokenType.EOF else f"'{tok.lexeme}'"
        raise self._emit_error(
            code="SYN004",
            category="Unexpected Token",
            message=f"Unexpected token {found} at top level",
            span=tok.span,
            explanation=(
                "Top-level LensC code may only contain global variable/constant declarations "
                "or function definitions."
            ),
            suggestion="Place executable statements inside a function such as 'int main() { ... }'.",
        )

    def _parse_type_spec(self, context: str) -> tuple[Token, str]:
        tok = self._peek()
        if tok.type in TYPE_TOKEN_MAP:
            self._advance()
            return tok, TYPE_TOKEN_MAP[tok.type]
        if tok.type == TokenType.KW_VOID:
            raise self._emit_error(
                code="SYN008",
                category="Invalid Type Specifier",
                message=f"'void' cannot be used as the type for {context}",
                span=tok.span,
                explanation="Variables, constants, and parameters must have a value type, not 'void'.",
                suggestion="Use one of 'int', 'float', 'bool', 'char', or 'string'.",
            )
        found = "end of file" if tok.type == TokenType.EOF else f"'{tok.lexeme}'"
        raise self._emit_error(
            code="SYN004",
            category="Unexpected Token",
            message=f"Expected type specifier for {context}, found {found}",
            span=tok.span,
            explanation="Expected one of the LensC value types: int, float, bool, char, or string.",
            suggestion="Specify a valid type such as 'int' or 'float'.",
        )

    def _parse_const_decl(self) -> VarDecl:
        const_tok = self._advance()  # consume 'const'
        _, type_name = self._parse_type_spec("constant declaration")
        name_tok = self._expect_identifier("constant name")

        if not self._check(TokenType.ASSIGN):
            raise self._emit_error(
                code="SYN008",
                category="Invalid Constant Declaration",
                message=f"Expected '=' after constant '{name_tok.lexeme}'",
                span=self._peek().span,
                explanation="Every 'const' declaration in LensC must be initialized with '= <expression>'.",
                suggestion=f"Initialize '{name_tok.lexeme}' using '= <value>'.",
            )
        self._advance()  # consume '='
        init_expr = self._parse_expression()
        semi = self._expect_semicolon("constant declaration")
        end_span = semi.span if semi is not None else init_expr.span
        return VarDecl(
            node_id=self._next_node_id(),
            span=SourceSpan.merge(const_tok.span, end_span),
            name=name_tok.lexeme,
            var_type=type_name,
            is_const=True,
            initializer=init_expr,
        )

    def _finish_var_decl(self, start_tok: Token, type_name: str, name_tok: Token) -> VarDecl:
        init_expr: Expr | None = None
        if self._match(TokenType.ASSIGN) is not None:
            init_expr = self._parse_expression()

        semi = self._expect_semicolon("variable declaration")
        end_span = (
            semi.span
            if semi is not None
            else (init_expr.span if init_expr is not None else name_tok.span)
        )
        return VarDecl(
            node_id=self._next_node_id(),
            span=SourceSpan.merge(start_tok.span, end_span),
            name=name_tok.lexeme,
            var_type=type_name,
            is_const=False,
            initializer=init_expr,
        )

    def _parse_var_decl(self) -> VarDecl:
        type_tok, type_name = self._parse_type_spec("variable declaration")
        name_tok = self._expect_identifier("variable name")
        return self._finish_var_decl(type_tok, type_name, name_tok)

    def _finish_function_decl(
        self,
        ret_tok: Token,
        return_type: str,
        name_tok: Token,
    ) -> FunctionDecl:
        self._advance()  # consume '('
        params: list[ParamNode] = []

        if not self._check(TokenType.RPAREN):
            while True:
                p_type_tok, p_type = self._parse_type_spec("function parameter")
                p_name_tok = self._expect_identifier("function parameter")
                params.append(
                    ParamNode(
                        node_id=self._next_node_id(),
                        span=SourceSpan.merge(p_type_tok.span, p_name_tok.span),
                        name=p_name_tok.lexeme,
                        param_type=p_type,
                    )
                )
                if self._match(TokenType.COMMA) is None:
                    break
                if self._check(TokenType.RPAREN):
                    raise self._emit_error(
                        code="SYN007",
                        category="Invalid Function Declaration",
                        message="Trailing ',' in function parameter list",
                        span=self._previous().span,
                        explanation="A comma in a parameter list must be followed by another parameter.",
                        suggestion="Remove the trailing ',' or add another typed parameter.",
                    )

        self._expect_rparen(f"parameter list of function '{name_tok.lexeme}'")

        if not self._check(TokenType.LBRACE):
            tok = self._peek()
            found = "end of file" if tok.type == TokenType.EOF else f"'{tok.lexeme}'"
            raise self._emit_error(
                code="SYN007",
                category="Invalid Function Declaration",
                message=f"Expected '{{' to begin body of function '{name_tok.lexeme}', found {found}",
                span=tok.span,
                explanation="Function definitions in LensC require a '{ ... }' block body.",
                suggestion=f"Add '{{ ... }}' after '{name_tok.lexeme}(...)'.",
            )

        body = self._parse_block()
        return FunctionDecl(
            node_id=self._next_node_id(),
            span=SourceSpan.merge(ret_tok.span, body.span),
            name=name_tok.lexeme,
            return_type=return_type,
            params=params,
            body=body,
        )

    # ------------------------------------------------------------------
    # Blocks & Statements
    # ------------------------------------------------------------------

    def _parse_block(self) -> BlockStmt:
        lbrace = self._peek()
        if lbrace.type != TokenType.LBRACE:
            found = "end of file" if lbrace.type == TokenType.EOF else f"'{lbrace.lexeme}'"
            raise self._emit_error(
                code="SYN008",
                category="Expected Block",
                message=f"Expected '{{' to start block, found {found}",
                span=lbrace.span,
                explanation="Control-flow and function bodies in LensC must be enclosed in '{ ... }'.",
                suggestion="Wrap the body statements inside '{' and '}'.",
            )
        self._advance()  # consume '{'

        with self._nesting_guard("block", lbrace.span):
            statements: list[Stmt] = []
            while not self._check(TokenType.RBRACE) and not self._at_end():
                loop_start_pos = self._pos
                try:
                    stmt = self._parse_statement()
                    statements.append(stmt)
                except _ParseError:
                    self._synchronize(stop_tokens=STATEMENT_STARTERS | {TokenType.RBRACE})
                    if self._pos == loop_start_pos and not self._at_end() and not self._check(TokenType.RBRACE):
                        self._advance()

            if not self._check(TokenType.RBRACE):
                raise self._emit_error(
                    code="SYN003",
                    category="Missing Closing Brace",
                    message="Expected '}' to close block, reached end of file",
                    span=self._missing_semicolon_span(),
                    explanation="An opening '{' was not closed with a matching '}' before the end of the file.",
                    suggestion="Add a matching '}' to close the block.",
                )

            rbrace = self._advance()  # consume '}'
            return BlockStmt(
                node_id=self._next_node_id(),
                span=SourceSpan.merge(lbrace.span, rbrace.span),
                statements=statements,
            )

    def _parse_statement(self) -> Stmt:
        tok = self._peek()

        if tok.type in TYPE_TOKEN_MAP:
            return self._parse_var_decl()
        if tok.type == TokenType.KW_CONST:
            return self._parse_const_decl()
        if tok.type == TokenType.KW_IF:
            return self._parse_if_stmt()
        if tok.type == TokenType.KW_WHILE:
            return self._parse_while_stmt()
        if tok.type == TokenType.KW_FOR:
            return self._parse_for_stmt()
        if tok.type == TokenType.KW_RETURN:
            return self._parse_return_stmt()
        if tok.type == TokenType.KW_PRINT:
            return self._parse_print_stmt()
        if tok.type == TokenType.KW_BREAK:
            return self._parse_break_stmt()
        if tok.type == TokenType.KW_CONTINUE:
            return self._parse_continue_stmt()
        if tok.type == TokenType.LBRACE:
            return self._parse_block()

        if tok.type == TokenType.KW_ELSE:
            raise self._emit_error(
                code="SYN004",
                category="Unexpected Token",
                message="Unexpected 'else' without matching 'if'",
                span=tok.span,
                explanation="An 'else' clause must immediately follow an 'if (...) { ... }' block.",
                suggestion="Remove the stray 'else' or attach it to a preceding 'if' block.",
            )

        if tok.type == TokenType.SEMICOLON:
            raise self._emit_error(
                code="SYN004",
                category="Unexpected Token",
                message="Unexpected empty statement ';'",
                span=tok.span,
                explanation="Standalone empty ';' statements are not part of the LensC grammar.",
                suggestion="Remove the extra ';'.",
            )

        # LL(1) lookahead disambiguation: IDENT '=' expr ';' vs expr ';'
        if tok.type == TokenType.IDENT and self._peek_next().type == TokenType.ASSIGN:
            return self._parse_assign_stmt(require_semicolon=True)

        expr = self._parse_expression()
        semi = self._expect_semicolon("expression statement")
        end_span = semi.span if semi is not None else expr.span
        return ExprStmt(
            node_id=self._next_node_id(),
            span=SourceSpan.merge(expr.span, end_span),
            expression=expr,
        )

    def _parse_assign_stmt(self, *, require_semicolon: bool) -> AssignStmt:
        ident_tok = self._expect_identifier("assignment target")
        if not self._check(TokenType.ASSIGN):
            raise self._emit_error(
                code="SYN008",
                category="Invalid Assignment",
                message=f"Expected '=' after '{ident_tok.lexeme}'",
                span=self._peek().span,
                explanation="Assignments in LensC have the form '<identifier> = <expression>'.",
                suggestion=f"Add '=' and a value expression after '{ident_tok.lexeme}'.",
            )
        self._advance()  # consume '='
        value = self._parse_expression()
        end_span = value.span
        if require_semicolon:
            semi = self._expect_semicolon("assignment statement")
            if semi is not None:
                end_span = semi.span
        return AssignStmt(
            node_id=self._next_node_id(),
            span=SourceSpan.merge(ident_tok.span, end_span),
            target_name=ident_tok.lexeme,
            value=value,
            target_span=ident_tok.span,
        )

    def _parse_if_stmt(self) -> IfStmt:
        if_tok = self._advance()  # consume 'if'
        with self._nesting_guard("conditional statement", if_tok.span):
            if not self._check(TokenType.LPAREN):
                raise self._emit_error(
                    code="SYN004",
                    category="Unexpected Token",
                    message="Expected '(' after 'if'",
                    span=self._peek().span,
                    explanation="An 'if' condition must be enclosed in parentheses: 'if (condition) { ... }'.",
                    suggestion="Insert '(' after 'if'.",
                )
            self._advance()  # consume '('
            condition = self._parse_expression()
            self._expect_rparen("'if' condition", recover_on=frozenset({TokenType.LBRACE}))
            then_branch = self._parse_block()

            else_branch: BlockStmt | IfStmt | None = None
            if self._match(TokenType.KW_ELSE) is not None:
                if self._check(TokenType.KW_IF):
                    else_branch = self._parse_if_stmt()
                else:
                    else_branch = self._parse_block()

            end_span = else_branch.span if else_branch is not None else then_branch.span
            return IfStmt(
                node_id=self._next_node_id(),
                span=SourceSpan.merge(if_tok.span, end_span),
                condition=condition,
                then_branch=then_branch,
                else_branch=else_branch,
            )

    def _parse_while_stmt(self) -> WhileStmt:
        while_tok = self._advance()  # consume 'while'
        if not self._check(TokenType.LPAREN):
            raise self._emit_error(
                code="SYN004",
                category="Unexpected Token",
                message="Expected '(' after 'while'",
                span=self._peek().span,
                explanation="A 'while' condition must be enclosed in parentheses: 'while (condition) { ... }'.",
                suggestion="Insert '(' after 'while'.",
            )
        self._advance()  # consume '('
        condition = self._parse_expression()
        self._expect_rparen("'while' condition", recover_on=frozenset({TokenType.LBRACE}))
        body = self._parse_block()
        return WhileStmt(
            node_id=self._next_node_id(),
            span=SourceSpan.merge(while_tok.span, body.span),
            condition=condition,
            body=body,
        )

    def _parse_for_stmt(self) -> ForStmt:
        for_tok = self._advance()  # consume 'for'
        if not self._check(TokenType.LPAREN):
            raise self._emit_error(
                code="SYN004",
                category="Unexpected Token",
                message="Expected '(' after 'for'",
                span=self._peek().span,
                explanation="A 'for' header must be enclosed in parentheses: 'for (init; cond; update) { ... }'.",
                suggestion="Insert '(' after 'for'.",
            )
        self._advance()  # consume '('

        # Init clause: [ type_spec IDENT "=" expression | IDENT "=" expression ]
        init_node: VarDecl | AssignStmt | None = None
        if not self._check(TokenType.SEMICOLON):
            if self._peek().type in TYPE_TOKEN_MAP:
                type_tok = self._advance()
                type_name = TYPE_TOKEN_MAP[type_tok.type]
                name_tok = self._expect_identifier("'for' loop initializer")
                if not self._check(TokenType.ASSIGN):
                    raise self._emit_error(
                        code="SYN008",
                        category="Invalid For Initializer",
                        message=f"Expected '=' in 'for' initializer for '{name_tok.lexeme}'",
                        span=self._peek().span,
                        explanation="A variable declared in a 'for' header must be initialized with '= <expr>'.",
                        suggestion=f"Write '{type_name} {name_tok.lexeme} = 0;'.",
                    )
                self._advance()  # consume '='
                init_val = self._parse_expression()
                init_node = VarDecl(
                    node_id=self._next_node_id(),
                    span=SourceSpan.merge(type_tok.span, init_val.span),
                    name=name_tok.lexeme,
                    var_type=type_name,
                    is_const=False,
                    initializer=init_val,
                )
            elif self._check(TokenType.IDENT):
                init_node = self._parse_assign_stmt(require_semicolon=False)
            else:
                raise self._emit_error(
                    code="SYN008",
                    category="Invalid For Initializer",
                    message=f"Unexpected token '{self._peek().lexeme}' in 'for' initializer",
                    span=self._peek().span,
                    explanation="A 'for' initializer must be a variable declaration, an assignment, or omitted.",
                    suggestion="Use e.g. 'int i = 0' or leave empty before ';'.",
                )

        self._expect_semicolon("'for' initializer")

        # Condition clause: [ expression ]
        cond_expr: Expr | None = None
        if not self._check(TokenType.SEMICOLON):
            cond_expr = self._parse_expression()
        self._expect_semicolon("'for' condition")

        # Update clause: [ IDENT "=" expression ]
        update_node: AssignStmt | None = None
        if not self._check(TokenType.RPAREN):
            if self._check(TokenType.IDENT):
                update_node = self._parse_assign_stmt(require_semicolon=False)
            else:
                raise self._emit_error(
                    code="SYN008",
                    category="Invalid For Update",
                    message=f"Expected assignment in 'for' update, found '{self._peek().lexeme}'",
                    span=self._peek().span,
                    explanation="A 'for' update clause must be an assignment such as 'i = i + 1'.",
                    suggestion="Write an assignment like 'i = i + 1' or leave empty before ')'.",
                )

        self._expect_rparen("'for' header", recover_on=frozenset({TokenType.LBRACE}))
        body = self._parse_block()
        return ForStmt(
            node_id=self._next_node_id(),
            span=SourceSpan.merge(for_tok.span, body.span),
            init=init_node,
            condition=cond_expr,
            update=update_node,
            body=body,
        )

    def _parse_return_stmt(self) -> ReturnStmt:
        ret_tok = self._advance()  # consume 'return'
        value: Expr | None = None
        if not self._check(TokenType.SEMICOLON):
            # Avoid parsing a following statement starter as a missing-semicolon return expression
            if self._peek().type not in (TokenType.RBRACE, TokenType.EOF):
                value = self._parse_expression()
        semi = self._expect_semicolon("'return' statement")
        end_span = (
            semi.span if semi is not None else (value.span if value is not None else ret_tok.span)
        )
        return ReturnStmt(
            node_id=self._next_node_id(),
            span=SourceSpan.merge(ret_tok.span, end_span),
            value=value,
        )

    def _parse_print_stmt(self) -> PrintStmt:
        print_tok = self._advance()  # consume 'print'
        if not self._check(TokenType.LPAREN):
            raise self._emit_error(
                code="SYN004",
                category="Unexpected Token",
                message="Expected '(' after 'print'",
                span=self._peek().span,
                explanation="'print' is called with parentheses: 'print(expr1, ...);'.",
                suggestion="Insert '(' after 'print'.",
            )
        self._advance()  # consume '('
        args = self._parse_arg_list() if not self._check(TokenType.RPAREN) else []
        rparen = self._expect_rparen("'print' argument list")
        semi = self._expect_semicolon("'print' statement")
        end_span = semi.span if semi is not None else rparen.span
        return PrintStmt(
            node_id=self._next_node_id(),
            span=SourceSpan.merge(print_tok.span, end_span),
            arguments=args,
        )

    def _parse_break_stmt(self) -> BreakStmt:
        brk_tok = self._advance()
        semi = self._expect_semicolon("'break' statement")
        end_span = semi.span if semi is not None else brk_tok.span
        return BreakStmt(
            node_id=self._next_node_id(),
            span=SourceSpan.merge(brk_tok.span, end_span),
        )

    def _parse_continue_stmt(self) -> ContinueStmt:
        cont_tok = self._advance()
        semi = self._expect_semicolon("'continue' statement")
        end_span = semi.span if semi is not None else cont_tok.span
        return ContinueStmt(
            node_id=self._next_node_id(),
            span=SourceSpan.merge(cont_tok.span, end_span),
        )

    # ------------------------------------------------------------------
    # Expressions (Precedence Levels 8 down to 1)
    # ------------------------------------------------------------------

    def _parse_left_assoc_binary(
        self,
        next_level: Callable[[], Expr],
        *token_types: TokenType,
    ) -> Expr:
        expr = next_level()
        depth_added = 0
        try:
            while (op_tok := self._match(*token_types)) is not None:
                self._nesting_depth += 1
                depth_added += 1
                if self._nesting_depth > self._max_nesting_depth:
                    raise self._emit_nesting_error("binary expression", op_tok.span)
                right = next_level()
                expr = BinaryExpr(
                    node_id=self._next_node_id(),
                    span=SourceSpan.merge(expr.span, right.span),
                    op=op_tok.lexeme,
                    left=expr,
                    right=right,
                )
        finally:
            self._nesting_depth -= depth_added
        return expr

    def _parse_expression(self) -> Expr:
        return self._parse_logic_or()

    def _parse_logic_or(self) -> Expr:
        return self._parse_left_assoc_binary(self._parse_logic_and, TokenType.OR)

    def _parse_logic_and(self) -> Expr:
        return self._parse_left_assoc_binary(self._parse_equality, TokenType.AND)

    def _parse_equality(self) -> Expr:
        return self._parse_left_assoc_binary(self._parse_relational, TokenType.EQ, TokenType.NEQ)

    def _parse_relational(self) -> Expr:
        return self._parse_left_assoc_binary(
            self._parse_additive,
            TokenType.LT,
            TokenType.LTE,
            TokenType.GT,
            TokenType.GTE,
        )

    def _parse_additive(self) -> Expr:
        return self._parse_left_assoc_binary(
            self._parse_multiplicative, TokenType.PLUS, TokenType.MINUS
        )

    def _parse_multiplicative(self) -> Expr:
        return self._parse_left_assoc_binary(
            self._parse_unary, TokenType.STAR, TokenType.SLASH, TokenType.PERCENT
        )

    def _parse_unary(self) -> Expr:
        if (
            self._check(TokenType.MINUS)
            and self._peek_next().type == TokenType.INT_LIT
            and self._peek_next().literal == INT64_MAX + 1
        ):
            minus_tok = self._advance()
            lit_tok = self._advance()
            return LiteralExpr(
                node_id=self._next_node_id(),
                span=SourceSpan.merge(minus_tok.span, lit_tok.span),
                value=INT64_MIN,
                literal_type="int",
            )
        if (op_tok := self._match(TokenType.MINUS, TokenType.PLUS, TokenType.NOT)) is not None:
            with self._nesting_guard("unary expression", op_tok.span):
                operand = self._parse_unary()
            return UnaryExpr(
                node_id=self._next_node_id(),
                span=SourceSpan.merge(op_tok.span, operand.span),
                op=op_tok.lexeme,
                operand=operand,
            )
        return self._parse_primary()

    def _parse_primary(self) -> Expr:
        tok = self._peek()

        if tok.type == TokenType.INT_LIT:
            self._advance()
            if isinstance(tok.literal, int) and tok.literal > INT64_MAX:
                raise self._emit_error(
                    code="SYN006",
                    category="Integer Literal Overflow",
                    message=f"Integer literal '{tok.lexeme}' exceeds signed 64-bit maximum ({INT64_MAX})",
                    span=tok.span,
                    explanation=(
                        f"Unsigned magnitude {tok.lexeme} is only valid immediately negated as "
                        f"'-{tok.lexeme}' (INT64_MIN)."
                    ),
                    suggestion=f"Use '-{tok.lexeme}' for minimum int64, or a value <= {INT64_MAX}.",
                )
            return LiteralExpr(
                node_id=self._next_node_id(),
                span=tok.span,
                value=tok.literal,  # type: ignore[arg-type]
                literal_type="int",
            )
        if tok.type == TokenType.FLOAT_LIT:
            self._advance()
            return LiteralExpr(
                node_id=self._next_node_id(),
                span=tok.span,
                value=tok.literal,  # type: ignore[arg-type]
                literal_type="float",
            )
        if tok.type == TokenType.BOOL_LIT:
            self._advance()
            return LiteralExpr(
                node_id=self._next_node_id(),
                span=tok.span,
                value=tok.literal,  # type: ignore[arg-type]
                literal_type="bool",
            )
        if tok.type == TokenType.CHAR_LIT:
            self._advance()
            return LiteralExpr(
                node_id=self._next_node_id(),
                span=tok.span,
                value=tok.literal,  # type: ignore[arg-type]
                literal_type="char",
            )
        if tok.type == TokenType.STRING_LIT:
            self._advance()
            return LiteralExpr(
                node_id=self._next_node_id(),
                span=tok.span,
                value=tok.literal,  # type: ignore[arg-type]
                literal_type="string",
            )

        if tok.type == TokenType.IDENT:
            self._advance()
            if self._match(TokenType.LPAREN) is not None:
                with self._nesting_guard(f"call to '{tok.lexeme}'", tok.span):
                    args = self._parse_arg_list() if not self._check(TokenType.RPAREN) else []
                    rparen = self._expect_rparen(f"call to '{tok.lexeme}'")
                return CallExpr(
                    node_id=self._next_node_id(),
                    span=SourceSpan.merge(tok.span, rparen.span),
                    callee=tok.lexeme,
                    arguments=args,
                    callee_span=tok.span,
                )
            return IdentifierExpr(
                node_id=self._next_node_id(),
                span=tok.span,
                name=tok.lexeme,
            )

        if tok.type == TokenType.LPAREN:
            lparen = self._advance()
            with self._nesting_guard("parenthesized expression", lparen.span):
                inner = self._parse_expression()
                rparen = self._expect_rparen("parenthesized expression")
            inner.span = SourceSpan.merge(lparen.span, rparen.span)
            return inner

        found = "end of file" if tok.type == TokenType.EOF else f"'{tok.lexeme}'"
        raise self._emit_error(
            code="SYN006",
            category="Invalid Expression",
            message=f"Expected an expression or operand, found {found}",
            span=tok.span,
            explanation=(
                "An expression operand (literal, identifier, function call, or '(...)') was expected here."
            ),
            suggestion="Provide a valid operand or remove the incomplete operator.",
        )

    def _parse_arg_list(self) -> list[Expr]:
        args: list[Expr] = [self._parse_expression()]
        while self._match(TokenType.COMMA) is not None:
            if self._check(TokenType.RPAREN):
                raise self._emit_error(
                    code="SYN006",
                    category="Invalid Argument List",
                    message="Trailing ',' in argument list",
                    span=self._previous().span,
                    explanation="A comma in an argument list must be followed by an expression.",
                    suggestion="Remove the trailing ',' or add the missing argument.",
                )
            args.append(self._parse_expression())
        return args


def run_syntax_phase(
    source: str,
    tokens: Any,
    _options: dict[str, Any],
) -> PhaseOutcome:
    """Pipeline handler for Phase 2: Syntax Analysis."""
    token_list: list[Token] = tokens
    result = Parser(token_list, source).parse()

    if not result.ok or result.ast is None:
        err_count = sum(1 for d in result.diagnostics if d.severity == Severity.ERROR)
        return PhaseOutcome(
            artifact=None,
            data=None,
            summary=f"Syntax Analysis failed with {err_count} error(s)",
            diagnostics=result.diagnostics,
        )

    node_count = count_ast_nodes(result.ast)
    return PhaseOutcome(
        artifact=result.ast,
        data={
            "node_count": node_count,
            "ast": result.ast.to_dict(),
        },
        summary=f"AST constructed ({node_count} nodes)",
        diagnostics=result.diagnostics,
    )
