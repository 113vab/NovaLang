"""Phase 3: Semantic Analyzer and Type Checker for LensC."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from compiler.ast_nodes import (
    AssignStmt,
    ASTNode,
    BinaryExpr,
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
    VarDecl,
    WhileStmt,
)
from compiler.diagnostics import (
    CompilerDiagnostic,
    PhaseName,
    Severity,
    SourceSpan,
    make_diagnostic,
)
from compiler.optimizer import INT64_MAX, INT64_MIN, _c_int_div, _c_int_mod
from compiler.pipeline import PhaseOutcome
from compiler.symbol_table import SymbolEntry, SymbolTable

VALUE_TYPES: frozenset[str] = frozenset({"int", "float", "bool", "char", "string"})
NUMERIC_TYPES: frozenset[str] = frozenset({"int", "float"})
ERROR_TYPE = "<error>"


@dataclass
class SemanticResult:
    """Result returned by SemanticAnalyzer.analyze()."""

    ast: Program
    symbol_table: SymbolTable
    diagnostics: list[CompilerDiagnostic]

    @property
    def ok(self) -> bool:
        return not any(d.severity == Severity.ERROR for d in self.diagnostics)


def is_assignable(target_type: str, value_type: str) -> bool:
    """Return True if `value_type` can be assigned/passed to `target_type` per LensC spec."""
    if target_type == value_type:
        return True
    # Only permitted implicit conversion in LensC: int -> float widening
    if target_type == "float" and value_type == "int":
        return True
    return False


class SemanticAnalyzer:
    """AST visitor enforcing LensC scoping, typing, mutability, and control-flow rules."""

    def __init__(self, ast: Program, source: str) -> None:
        self._ast = ast
        self._source = source
        self._symtab = SymbolTable()
        self._diagnostics: list[CompilerDiagnostic] = []
        self._diag_counter = 0
        self._current_function: FunctionDecl | None = None
        self._loop_depth = 0
        self._func_nodes: dict[str, FunctionDecl] = {}

    def analyze(self) -> SemanticResult:
        """Run semantic validation and annotate AST nodes with inferred_type and symbol_id."""
        # Pass 1: Register all top-level function signatures so recursion & forward calls work.
        for decl in self._ast.declarations:
            if isinstance(decl, FunctionDecl):
                self._register_function_signature(decl)

        # Pass 2: Validate top-level declarations and function bodies in source order.
        for decl in self._ast.declarations:
            if isinstance(decl, VarDecl):
                self._visit_var_decl(decl, is_global=True)
            elif isinstance(decl, FunctionDecl):
                self._visit_function_body(decl)

        # Pass 3: Enforce mandatory `int main()` entry point.
        self._validate_main_entrypoint()

        return SemanticResult(
            ast=self._ast,
            symbol_table=self._symtab,
            diagnostics=self._diagnostics,
        )

    # ------------------------------------------------------------------
    # Diagnostic helper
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
    ) -> None:
        self._diag_counter += 1
        self._diagnostics.append(
            make_diagnostic(
                diag_id=f"sem_{self._diag_counter:04d}",
                phase=PhaseName.SEMANTIC,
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
    # Top-level registration & entry point validation
    # ------------------------------------------------------------------

    def _register_function_signature(self, fn: FunctionDecl) -> None:
        param_types: list[str] = []
        for param in fn.params:
            if param.param_type == "void":
                self._emit_error(
                    code="SEM003",
                    category="Type Mismatch",
                    message=f"Parameter '{param.name}' cannot have type 'void'",
                    span=param.span,
                    explanation="'void' is only permitted as a function return type.",
                    suggestion="Change the parameter type to 'int', 'float', 'bool', 'char', or 'string'.",
                )
            param_types.append(param.param_type)

        existing = self._symtab.lookup_local(fn.name)
        if existing is not None:
            self._emit_error(
                code="SEM001",
                category="Duplicate Declaration",
                message=f"Duplicate declaration of function '{fn.name}'",
                span=fn.span,
                explanation=(
                    f"'{fn.name}' was already declared in the global scope at "
                    f"line {existing.declared_span.line}."
                ),
                suggestion=f"Rename or remove the duplicate definition of '{fn.name}'.",
            )
            return

        entry = self._symtab.declare(
            name=fn.name,
            kind="function",
            data_type=fn.return_type,
            is_const=True,
            initialized=True,
            declared_span=fn.span,
            param_types=param_types,
            return_type=fn.return_type,
        )
        if entry is not None:
            fn.symbol_id = entry.symbol_id
            fn.inferred_type = fn.return_type
            self._func_nodes[entry.symbol_id] = fn

    def _validate_main_entrypoint(self) -> None:
        entry = self._symtab.global_scope.symbols.get("main")
        if entry is None:
            span = self._ast.span
            self._emit_error(
                code="SEM009",
                category="Missing Main Entry Point",
                message="Program must define an 'int main()' entry-point function",
                span=span,
                explanation="Every LensC program begins execution at a global 'int main()' function.",
                suggestion="Add 'int main() { return 0; }' to the program.",
            )
            return

        if entry.kind != "function":
            self._emit_error(
                code="SEM009",
                category="Invalid Main Entry Point",
                message="'main' must be a function, not a variable",
                span=entry.declared_span,
                explanation="The global identifier 'main' is reserved for the entry-point function.",
                suggestion="Rename the variable and define 'int main() { ... }'.",
            )
            return

        if entry.return_type != "int" or len(entry.param_types) != 0:
            self._emit_error(
                code="SEM009",
                category="Invalid Main Entry Point",
                message=(
                    f"Invalid signature for 'main': expected 'int main()', "
                    f"found '{entry.return_type} main({', '.join(entry.param_types)})'"
                ),
                span=entry.declared_span,
                explanation="The LensC entry point must return 'int' and take zero parameters.",
                suggestion="Change the signature to 'int main()'.",
            )

    # ------------------------------------------------------------------
    # Declarations & Function Bodies
    # ------------------------------------------------------------------

    def _visit_var_decl(self, decl: VarDecl, *, is_global: bool = False) -> None:
        if decl.var_type == "void":
            self._emit_error(
                code="SEM003",
                category="Type Mismatch",
                message=f"Variable '{decl.name}' cannot have type 'void'",
                span=decl.span,
                explanation="'void' can only be used as a function return type, never for variables.",
                suggestion="Use 'int', 'float', 'bool', 'char', or 'string'.",
            )

        init_type: str | None = None
        const_val: int | float | bool | str | None = None
        if decl.initializer is not None:
            init_type = self._visit_expr(decl.initializer, allow_void=False)
            if init_type not in (ERROR_TYPE, "void") and decl.var_type != "void":
                if not is_assignable(decl.var_type, init_type):
                    self._emit_error(
                        code="SEM003",
                        category="Type Mismatch",
                        message=(
                            f"Cannot initialize '{decl.var_type}' {'constant' if decl.is_const else 'variable'} "
                            f"'{decl.name}' with expression of type '{init_type}'"
                        ),
                        span=decl.initializer.span,
                        explanation=(
                            f"LensC allows only 'int' -> 'float' implicit widening; "
                            f"'{init_type}' cannot be implicitly converted to '{decl.var_type}'."
                        ),
                        suggestion=(
                            f"Provide a '{decl.var_type}' expression or change '{decl.name}' to '{init_type}'."
                        ),
                    )
                elif decl.is_const:
                    evaluated = self._try_eval_const(decl.initializer)
                    if evaluated is not None:
                        if decl.var_type == "float" and isinstance(evaluated, int) and not isinstance(evaluated, bool):
                            const_val = float(evaluated)
                        else:
                            const_val = evaluated

        existing = self._symtab.lookup_local(decl.name)
        if existing is not None:
            self._emit_error(
                code="SEM001",
                category="Duplicate Declaration",
                message=f"Duplicate declaration of '{decl.name}' in the same scope",
                span=decl.span,
                explanation=(
                    f"Identifier '{decl.name}' is already declared in scope '{self._symtab.current_scope.name}' "
                    f"at line {existing.declared_span.line}."
                ),
                suggestion=f"Rename '{decl.name}' or remove the duplicate declaration.",
            )
            return

        entry = self._symtab.declare(
            name=decl.name,
            kind="constant" if decl.is_const else "variable",
            data_type=decl.var_type,
            is_const=decl.is_const,
            initialized=decl.initializer is not None,
            declared_span=decl.span,
            const_value=const_val,
        )
        if entry is not None:
            decl.symbol_id = entry.symbol_id
            if decl.var_type != "void":
                decl.inferred_type = decl.var_type

    def _visit_function_body(self, fn: FunctionDecl) -> None:
        prev_fn = self._current_function
        self._current_function = fn
        self._symtab.enter_scope(f"function:{fn.name}")

        try:
            for param in fn.params:
                existing = self._symtab.lookup_local(param.name)
                if existing is not None:
                    self._emit_error(
                        code="SEM001",
                        category="Duplicate Declaration",
                        message=f"Duplicate parameter name '{param.name}' in function '{fn.name}'",
                        span=param.span,
                        explanation=f"Function '{fn.name}' already has a parameter named '{param.name}'.",
                        suggestion=f"Rename one of the '{param.name}' parameters.",
                    )
                    continue
                p_entry = self._symtab.declare(
                    name=param.name,
                    kind="parameter",
                    data_type=param.param_type,
                    is_const=False,
                    initialized=True,
                    declared_span=param.span,
                )
                if p_entry is not None:
                    param.symbol_id = p_entry.symbol_id
                    if param.param_type != "void":
                        param.inferred_type = param.param_type

            # Top-level function block executes directly inside the function scope
            # so redeclaring a parameter at function-body level is caught as a duplicate.
            self._visit_block_statements(fn.body)

            if fn.return_type != "void" and not self._block_guarantees_return(fn.body):
                self._emit_error(
                    code="SEM010",
                    category="Missing Return Statement",
                    message=f"Function '{fn.name}' must return a '{fn.return_type}' value on all control paths",
                    span=fn.span,
                    explanation=(
                        f"Non-void function '{fn.name}' has at least one execution path that reaches "
                        f"the end of the function without a 'return' statement."
                    ),
                    suggestion=f"Add a 'return <{fn.return_type} expr>;' covering all paths.",
                )
        finally:
            self._symtab.exit_scope()
            self._current_function = prev_fn

    # ------------------------------------------------------------------
    # Statements & Control Flow
    # ------------------------------------------------------------------

    def _visit_block_statements(self, block: BlockStmt) -> None:
        for stmt in block.statements:
            self._visit_stmt(stmt)

    def _visit_scoped_block(self, block: BlockStmt, scope_name: str) -> None:
        self._symtab.enter_scope(scope_name)
        try:
            self._visit_block_statements(block)
        finally:
            self._symtab.exit_scope()

    def _visit_stmt(self, stmt: Stmt) -> None:
        if isinstance(stmt, VarDecl):
            self._visit_var_decl(stmt)
        elif isinstance(stmt, BlockStmt):
            self._visit_scoped_block(stmt, f"block@L{stmt.span.line}")
        elif isinstance(stmt, AssignStmt):
            self._visit_assign_stmt(stmt)
        elif isinstance(stmt, IfStmt):
            self._visit_if_stmt(stmt)
        elif isinstance(stmt, WhileStmt):
            self._visit_while_stmt(stmt)
        elif isinstance(stmt, ForStmt):
            self._visit_for_stmt(stmt)
        elif isinstance(stmt, ReturnStmt):
            self._visit_return_stmt(stmt)
        elif isinstance(stmt, PrintStmt):
            self._visit_print_stmt(stmt)
        elif isinstance(stmt, BreakStmt):
            if self._loop_depth == 0:
                self._emit_error(
                    code="SEM008",
                    category="Invalid Loop Control Statement",
                    message="'break' statement used outside of a loop",
                    span=stmt.span,
                    explanation="'break' may only appear inside a 'while' or 'for' loop body.",
                    suggestion="Move 'break;' inside a loop or remove it.",
                )
        elif isinstance(stmt, ContinueStmt):
            if self._loop_depth == 0:
                self._emit_error(
                    code="SEM008",
                    category="Invalid Loop Control Statement",
                    message="'continue' statement used outside of a loop",
                    span=stmt.span,
                    explanation="'continue' may only appear inside a 'while' or 'for' loop body.",
                    suggestion="Move 'continue;' inside a loop or remove it.",
                )
        elif isinstance(stmt, ExprStmt):
            expr_type = self._visit_expr(stmt.expression, allow_void=True)
            if expr_type != ERROR_TYPE:
                stmt.inferred_type = expr_type

    def _visit_assign_stmt(self, stmt: AssignStmt) -> None:
        val_type = self._visit_expr(stmt.value, allow_void=False)
        entry = self._symtab.lookup(stmt.target_name)
        target_span = stmt.target_span or stmt.span

        if entry is None:
            self._emit_error(
                code="SEM002",
                category="Undeclared Identifier",
                message=f"Undeclared variable '{stmt.target_name}' in assignment",
                span=target_span,
                explanation=f"Variable '{stmt.target_name}' is not declared in any visible lexical scope.",
                suggestion=f"Declare '{stmt.target_name}' before assigning to it (e.g., 'int {stmt.target_name} = ...;').",
            )
            return

        stmt.symbol_id = entry.symbol_id

        if entry.kind == "function":
            self._emit_error(
                code="SEM003",
                category="Type Mismatch",
                message=f"Cannot assign a value to function '{stmt.target_name}'",
                span=target_span,
                explanation=f"'{stmt.target_name}' is a function, not a mutable variable.",
                suggestion=f"Call '{stmt.target_name}(...)' or assign to a variable.",
            )
            return

        if entry.is_const:
            self._emit_error(
                code="SEM004",
                category="Constant Reassignment",
                message=f"Cannot reassign constant '{stmt.target_name}'",
                span=target_span,
                explanation=(
                    f"'{stmt.target_name}' was declared 'const' at line {entry.declared_span.line} "
                    "and cannot be modified after initialization."
                ),
                suggestion=f"Remove 'const' from '{stmt.target_name}' if it needs to be reassigned.",
            )
            return

        if val_type != ERROR_TYPE and not is_assignable(entry.data_type, val_type):
            self._emit_error(
                code="SEM003",
                category="Type Mismatch",
                message=f"Cannot assign type '{val_type}' to '{entry.data_type}' variable '{stmt.target_name}'",
                span=stmt.value.span,
                explanation=(
                    f"Variable '{stmt.target_name}' has type '{entry.data_type}', which is incompatible with '{val_type}'."
                ),
                suggestion=f"Assign a value of type '{entry.data_type}'.",
            )
            return

        entry.initialized = True
        entry.write_count += 1
        stmt.inferred_type = entry.data_type

    def _visit_if_stmt(self, stmt: IfStmt) -> None:
        cond_type = self._visit_expr(stmt.condition, allow_void=False)
        if cond_type not in (ERROR_TYPE, "bool"):
            self._emit_error(
                code="SEM003",
                category="Type Mismatch",
                message=f"'if' condition must be 'bool', found '{cond_type}'",
                span=stmt.condition.span,
                explanation="LensC requires boolean expressions in 'if' conditions (no implicit int-to-bool).",
                suggestion="Use a relational or boolean comparison (e.g., 'x != 0').",
            )

        before = self._symtab.snapshot_initialization()
        self._visit_scoped_block(stmt.then_branch, f"if_then@L{stmt.then_branch.span.line}")
        after_then = self._symtab.snapshot_initialization()

        if stmt.else_branch is not None:
            self._symtab.restore_initialization(before)
            if isinstance(stmt.else_branch, IfStmt):
                self._visit_if_stmt(stmt.else_branch)
            else:
                self._visit_scoped_block(stmt.else_branch, f"if_else@L{stmt.else_branch.span.line}")
            after_else = self._symtab.snapshot_initialization()

            merged = {
                sym_id: (after_then.get(sym_id, False) and after_else.get(sym_id, False))
                for sym_id in before
            }
            self._symtab.restore_initialization(merged)
        else:
            # Without an else branch, assignments inside `then` are not guaranteed after the `if`.
            self._symtab.restore_initialization(before)

    def _visit_while_stmt(self, stmt: WhileStmt) -> None:
        cond_type = self._visit_expr(stmt.condition, allow_void=False)
        if cond_type not in (ERROR_TYPE, "bool"):
            self._emit_error(
                code="SEM003",
                category="Type Mismatch",
                message=f"'while' condition must be 'bool', found '{cond_type}'",
                span=stmt.condition.span,
                explanation="LensC requires boolean expressions in 'while' conditions.",
                suggestion="Use a boolean comparison such as 'i < 10'.",
            )

        before = self._symtab.snapshot_initialization()
        self._loop_depth += 1
        try:
            self._visit_scoped_block(stmt.body, f"while@L{stmt.span.line}")
        finally:
            self._loop_depth -= 1
            self._symtab.restore_initialization(before)

    def _visit_for_stmt(self, stmt: ForStmt) -> None:
        self._symtab.enter_scope(f"for@L{stmt.span.line}")
        try:
            if stmt.init is not None:
                if isinstance(stmt.init, VarDecl):
                    self._visit_var_decl(stmt.init)
                else:
                    self._visit_assign_stmt(stmt.init)

            if stmt.condition is not None:
                cond_type = self._visit_expr(stmt.condition, allow_void=False)
                if cond_type not in (ERROR_TYPE, "bool"):
                    self._emit_error(
                        code="SEM003",
                        category="Type Mismatch",
                        message=f"'for' condition must be 'bool', found '{cond_type}'",
                        span=stmt.condition.span,
                        explanation="LensC requires boolean expressions in 'for' loop conditions.",
                        suggestion="Use a boolean comparison such as 'i < n'.",
                    )

            before_body = self._symtab.snapshot_initialization()
            self._loop_depth += 1
            try:
                self._visit_scoped_block(stmt.body, f"for_body@L{stmt.body.span.line}")
                if stmt.update is not None:
                    self._visit_assign_stmt(stmt.update)
            finally:
                self._loop_depth -= 1
                self._symtab.restore_initialization(before_body)
        finally:
            self._symtab.exit_scope()

    def _visit_return_stmt(self, stmt: ReturnStmt) -> None:
        assert self._current_function is not None
        expected = self._current_function.return_type

        if stmt.value is None:
            if expected != "void":
                self._emit_error(
                    code="SEM007",
                    category="Invalid Return Type",
                    message=f"Missing return value in '{expected}' function '{self._current_function.name}'",
                    span=stmt.span,
                    explanation=f"Function '{self._current_function.name}' must return a value of type '{expected}'.",
                    suggestion=f"Provide a return expression of type '{expected}'.",
                )
            else:
                stmt.inferred_type = "void"
            return

        val_type = self._visit_expr(stmt.value, allow_void=False)
        if expected == "void":
            self._emit_error(
                code="SEM007",
                category="Invalid Return Type",
                message=f"'void' function '{self._current_function.name}' cannot return a value",
                span=stmt.value.span,
                explanation="Functions declared with return type 'void' must use 'return;' with no expression.",
                suggestion="Remove the return expression or change the function's return type.",
            )
            return

        if val_type != ERROR_TYPE:
            if not is_assignable(expected, val_type):
                self._emit_error(
                    code="SEM007",
                    category="Invalid Return Type",
                    message=(
                        f"Return type mismatch in '{self._current_function.name}': "
                        f"expected '{expected}', found '{val_type}'"
                    ),
                    span=stmt.value.span,
                    explanation=(
                        f"Function '{self._current_function.name}' returns '{expected}', "
                        f"which cannot accept '{val_type}'."
                    ),
                    suggestion=f"Return an expression of type '{expected}'.",
                )
            else:
                stmt.inferred_type = expected

    def _visit_print_stmt(self, stmt: PrintStmt) -> None:
        for arg in stmt.arguments:
            self._visit_expr(arg, allow_void=False)

    # ------------------------------------------------------------------
    # Expressions & Type Inference
    # ------------------------------------------------------------------

    def _visit_expr(self, expr: Expr, *, allow_void: bool) -> str:
        if isinstance(expr, LiteralExpr):
            if expr.literal_type == "int":
                if (
                    not isinstance(expr.value, int)
                    or isinstance(expr.value, bool)
                    or expr.value < INT64_MIN
                    or expr.value > INT64_MAX
                ):
                    self._emit_error(
                        code="SEM003",
                        category="Integer Literal Overflow",
                        message=f"Integer literal '{expr.value}' is outside signed 64-bit range",
                        span=expr.span,
                        explanation=f"LensC 'int' values must stay within [{INT64_MIN}, {INT64_MAX}].",
                        suggestion="Provide an integer within signed 64-bit bounds.",
                    )
                    return ERROR_TYPE
            elif expr.literal_type == "float":
                if not isinstance(expr.value, float) or not math.isfinite(expr.value):
                    self._emit_error(
                        code="SEM003",
                        category="Float Literal Overflow",
                        message=f"Floating-point literal '{expr.value}' is non-finite",
                        span=expr.span,
                        explanation="LensC 'float' values must be finite 64-bit IEEE-754 floats.",
                        suggestion="Provide a finite floating-point literal.",
                    )
                    return ERROR_TYPE
            expr.inferred_type = expr.literal_type
            return expr.literal_type

        if isinstance(expr, IdentifierExpr):
            return self._visit_identifier(expr)

        if isinstance(expr, UnaryExpr):
            return self._visit_unary(expr)

        if isinstance(expr, BinaryExpr):
            return self._visit_binary(expr)

        if isinstance(expr, CallExpr):
            call_type = self._visit_call(expr)
            if call_type == "void" and not allow_void:
                self._emit_error(
                    code="SEM003",
                    category="Type Mismatch",
                    message=f"Void function '{expr.callee}' does not produce a value",
                    span=expr.span,
                    explanation="A 'void' function call cannot be used inside an expression, assignment, or print.",
                    suggestion=f"Call '{expr.callee}(...);' as a standalone statement.",
                )
                return ERROR_TYPE
            return call_type

        return ERROR_TYPE

    def _visit_identifier(self, expr: IdentifierExpr) -> str:
        entry = self._symtab.lookup(expr.name)
        if entry is None:
            self._emit_error(
                code="SEM002",
                category="Undeclared Identifier",
                message=f"Undeclared identifier '{expr.name}'",
                span=expr.span,
                explanation=f"'{expr.name}' is not declared in the current scope or any enclosing scope.",
                suggestion=f"Declare '{expr.name}' before using it or check the spelling.",
            )
            return ERROR_TYPE

        expr.symbol_id = entry.symbol_id
        if entry.kind == "function":
            self._emit_error(
                code="SEM003",
                category="Type Mismatch",
                message=f"Function '{expr.name}' used as a variable value without calling it",
                span=expr.span,
                explanation=f"'{expr.name}' is a function; functions cannot be used as values in LensC.",
                suggestion=f"Call the function with parentheses: '{expr.name}(...)'.",
            )
            return ERROR_TYPE

        if not entry.initialized:
            self._emit_error(
                code="SEM005",
                category="Use Before Initialization",
                message=f"Variable '{expr.name}' is read before being initialized",
                span=expr.span,
                explanation=(
                    f"Variable '{expr.name}' (declared at line {entry.declared_span.line}) has not been "
                    "assigned a guaranteed value before this read."
                ),
                suggestion=f"Initialize '{expr.name}' at declaration or assign a value before reading it.",
            )
            return ERROR_TYPE

        entry.read_count += 1
        expr.inferred_type = entry.data_type
        return entry.data_type

    def _visit_unary(self, expr: UnaryExpr) -> str:
        operand_type = self._visit_expr(expr.operand, allow_void=False)
        if operand_type == ERROR_TYPE:
            return ERROR_TYPE

        if expr.op in ("-", "+"):
            if operand_type not in NUMERIC_TYPES:
                self._emit_error(
                    code="SEM003",
                    category="Type Mismatch",
                    message=f"Unary operator '{expr.op}' cannot be applied to type '{operand_type}'",
                    span=expr.span,
                    explanation=f"Unary '{expr.op}' requires a numeric operand ('int' or 'float').",
                    suggestion="Use an 'int' or 'float' operand.",
                )
                return ERROR_TYPE
            expr.inferred_type = operand_type
            return operand_type

        if expr.op == "!":
            if operand_type != "bool":
                self._emit_error(
                    code="SEM003",
                    category="Type Mismatch",
                    message=f"Logical NOT '!' cannot be applied to type '{operand_type}'",
                    span=expr.span,
                    explanation="Unary '!' requires a 'bool' operand.",
                    suggestion="Provide a boolean expression such as '!(x == 0)'.",
                )
                return ERROR_TYPE
            expr.inferred_type = "bool"
            return "bool"

        return ERROR_TYPE

    def _visit_binary(self, expr: BinaryExpr) -> str:
        left_type = self._visit_expr(expr.left, allow_void=False)
        right_type = self._visit_expr(expr.right, allow_void=False)
        if left_type == ERROR_TYPE or right_type == ERROR_TYPE:
            return ERROR_TYPE

        op = expr.op

        # Logical operators: bool && bool, bool || bool -> bool
        if op in ("&&", "||"):
            if left_type != "bool" or right_type != "bool":
                self._emit_error(
                    code="SEM003",
                    category="Type Mismatch",
                    message=f"Operator '{op}' requires 'bool' operands, found '{left_type}' and '{right_type}'",
                    span=expr.span,
                    explanation=f"Logical '{op}' only operates on boolean values.",
                    suggestion="Ensure both sides evaluate to 'bool'.",
                )
                return ERROR_TYPE
            expr.inferred_type = "bool"
            return "bool"

        # Equality operators: ==, !=
        if op in ("==", "!="):
            compatible = (
                (left_type in NUMERIC_TYPES and right_type in NUMERIC_TYPES)
                or (left_type == right_type and left_type in VALUE_TYPES)
            )
            if not compatible:
                self._emit_error(
                    code="SEM003",
                    category="Type Mismatch",
                    message=f"Cannot compare '{left_type}' and '{right_type}' with '{op}'",
                    span=expr.span,
                    explanation=f"Operands of '{op}' must have compatible types.",
                    suggestion="Compare values of the same type (or two numeric values).",
                )
                return ERROR_TYPE
            expr.inferred_type = "bool"
            return "bool"

        # Relational operators: <, <=, >, >=
        if op in ("<", "<=", ">", ">="):
            compatible = (
                (left_type in NUMERIC_TYPES and right_type in NUMERIC_TYPES)
                or (left_type == "char" and right_type == "char")
            )
            if not compatible:
                self._emit_error(
                    code="SEM003",
                    category="Type Mismatch",
                    message=f"Relational operator '{op}' is invalid for '{left_type}' and '{right_type}'",
                    span=expr.span,
                    explanation=f"'{op}' supports numeric ('int'/'float') or 'char' operands.",
                    suggestion="Use numeric or 'char' operands with relational operators.",
                )
                return ERROR_TYPE
            expr.inferred_type = "bool"
            return "bool"

        # Modulo: int % int -> int
        if op == "%":
            if left_type != "int" or right_type != "int":
                self._emit_error(
                    code="SEM003",
                    category="Type Mismatch",
                    message=f"Modulo '%' requires 'int' operands, found '{left_type}' and '{right_type}'",
                    span=expr.span,
                    explanation="In LensC, the modulo operator '%' is defined strictly for integer operands.",
                    suggestion="Convert or cast operands to 'int' before using '%'.",
                )
                return ERROR_TYPE
            rhs_val = self._try_eval_const(expr.right)
            if rhs_val is not None and not isinstance(rhs_val, bool) and rhs_val == 0:
                self._emit_error(
                    code="SEM011",
                    category="Division by Zero",
                    message="Compile-time modulo by zero",
                    span=expr.right.span,
                    explanation="The divisor of '%' evaluates to zero at compile time.",
                    suggestion="Replace the zero divisor with a non-zero integer.",
                )
                return ERROR_TYPE
            expr.inferred_type = "int"
            return "int"

        # Arithmetic +, -, *, /
        if op == "+" and left_type == "string" and right_type == "string":
            expr.inferred_type = "string"
            return "string"

        if op in ("+", "-", "*", "/"):
            if left_type not in NUMERIC_TYPES or right_type not in NUMERIC_TYPES:
                self._emit_error(
                    code="SEM003",
                    category="Type Mismatch",
                    message=f"Arithmetic operator '{op}' is invalid for '{left_type}' and '{right_type}'",
                    span=expr.span,
                    explanation=f"Operator '{op}' requires numeric ('int' or 'float') operands"
                    + (" (or two 'string' operands for '+')" if op == "+" else "."),
                    suggestion="Use compatible numeric operands.",
                )
                return ERROR_TYPE

            if op == "/":
                rhs_val = self._try_eval_const(expr.right)
                if rhs_val is not None and not isinstance(rhs_val, bool) and rhs_val == 0:
                    self._emit_error(
                        code="SEM011",
                        category="Division by Zero",
                        message="Compile-time division by zero",
                        span=expr.right.span,
                        explanation="The denominator of '/' evaluates to zero at compile time.",
                        suggestion="Use a non-zero divisor.",
                    )
                    return ERROR_TYPE

            result_type = "float" if ("float" in (left_type, right_type)) else "int"
            expr.inferred_type = result_type
            return result_type

        return ERROR_TYPE

    def _visit_call(self, expr: CallExpr) -> str:
        arg_types = [self._visit_expr(arg, allow_void=False) for arg in expr.arguments]
        entry = self._symtab.lookup(expr.callee)
        callee_span = expr.callee_span or expr.span

        if entry is None:
            self._emit_error(
                code="SEM002",
                category="Undeclared Identifier",
                message=f"Call to undeclared function '{expr.callee}'",
                span=callee_span,
                explanation=f"Function '{expr.callee}' has not been declared in the program.",
                suggestion=f"Define '{expr.callee}(...)' before calling it or check the function name.",
            )
            return ERROR_TYPE

        expr.symbol_id = entry.symbol_id
        if entry.kind != "function":
            self._emit_error(
                code="SEM006",
                category="Invalid Function Call",
                message=f"'{expr.callee}' is a {entry.kind}, not a callable function",
                span=callee_span,
                explanation=f"Only declared functions can be invoked with '(...)'.",
                suggestion=f"Remove '()' if '{expr.callee}' is a variable, or call a valid function.",
            )
            return ERROR_TYPE

        expected_params = entry.param_types
        if len(expr.arguments) != len(expected_params):
            self._emit_error(
                code="SEM006",
                category="Invalid Function Call",
                message=(
                    f"Function '{expr.callee}' expects {len(expected_params)} argument(s), "
                    f"but got {len(expr.arguments)}"
                ),
                span=expr.span,
                explanation=(
                    f"Signature of '{expr.callee}' is "
                    f"'{entry.return_type} {expr.callee}({', '.join(expected_params)})'."
                ),
                suggestion=f"Pass exactly {len(expected_params)} argument(s) to '{expr.callee}'.",
            )
            return entry.return_type or ERROR_TYPE

        for idx, (arg_node, arg_type, expected_type) in enumerate(
            zip(expr.arguments, arg_types, expected_params), start=1
        ):
            if arg_type == ERROR_TYPE:
                continue
            if not is_assignable(expected_type, arg_type):
                self._emit_error(
                    code="SEM006",
                    category="Invalid Function Call",
                    message=(
                        f"Argument {idx} of '{expr.callee}' expects '{expected_type}', "
                        f"got '{arg_type}'"
                    ),
                    span=arg_node.span,
                    explanation=(
                        f"Parameter {idx} of '{expr.callee}' has type '{expected_type}', "
                        f"which cannot accept '{arg_type}'."
                    ),
                    suggestion=f"Pass a '{expected_type}' expression for argument {idx}.",
                )

        entry.read_count += 1
        expr.inferred_type = entry.return_type
        return entry.return_type or ERROR_TYPE

    # ------------------------------------------------------------------
    # Return-path & compile-time constant helpers
    # ------------------------------------------------------------------

    def _block_guarantees_return(self, block: BlockStmt) -> bool:
        return any(self._stmt_guarantees_return(stmt) for stmt in block.statements)

    def _stmt_guarantees_return(self, stmt: Stmt) -> bool:
        if isinstance(stmt, ReturnStmt):
            return True
        if isinstance(stmt, BlockStmt):
            return self._block_guarantees_return(stmt)
        if isinstance(stmt, IfStmt):
            if stmt.else_branch is None:
                return False
            return self._stmt_guarantees_return(stmt.then_branch) and self._stmt_guarantees_return(
                stmt.else_branch
            )
        return False

    def _try_eval_const(self, expr: Expr) -> int | float | bool | str | None:
        if isinstance(expr, LiteralExpr):
            if expr.literal_type == "int":
                if (
                    isinstance(expr.value, int)
                    and not isinstance(expr.value, bool)
                    and INT64_MIN <= expr.value <= INT64_MAX
                ):
                    return expr.value
                return None
            if expr.literal_type == "float":
                if isinstance(expr.value, float) and math.isfinite(expr.value):
                    return expr.value
                return None
            return expr.value

        if isinstance(expr, IdentifierExpr):
            entry = self._symtab.lookup(expr.name)
            if entry is not None and entry.is_const and entry.const_value is not None:
                return entry.const_value
            return None

        if isinstance(expr, UnaryExpr):
            val = self._try_eval_const(expr.operand)
            if val is None:
                return None
            if expr.op == "-" and isinstance(val, int) and not isinstance(val, bool):
                neg = -val
                return neg if INT64_MIN <= neg <= INT64_MAX else None
            if expr.op == "-" and isinstance(val, float):
                neg_f = -val
                return neg_f if math.isfinite(neg_f) else None
            if expr.op == "+" and isinstance(val, (int, float)) and not isinstance(val, bool):
                return val
            if expr.op == "!" and isinstance(val, bool):
                return not val
            return None

        if isinstance(expr, BinaryExpr):
            if expr.op == "&&":
                lhs_b = self._try_eval_const(expr.left)
                if lhs_b is False:
                    return False
                if lhs_b is True:
                    rhs_b = self._try_eval_const(expr.right)
                    return rhs_b if isinstance(rhs_b, bool) else None
                return None
            if expr.op == "||":
                lhs_b = self._try_eval_const(expr.left)
                if lhs_b is True:
                    return True
                if lhs_b is False:
                    rhs_b = self._try_eval_const(expr.right)
                    return rhs_b if isinstance(rhs_b, bool) else None
                return None

            lhs = self._try_eval_const(expr.left)
            rhs = self._try_eval_const(expr.right)
            if lhs is None or rhs is None:
                return None

            if expr.op == "+" and isinstance(lhs, str) and isinstance(rhs, str):
                return lhs + rhs

            lhs_num = isinstance(lhs, (int, float)) and not isinstance(lhs, bool)
            rhs_num = isinstance(rhs, (int, float)) and not isinstance(rhs, bool)

            if expr.op in ("==", "!="):
                if lhs_num and rhs_num:
                    return (lhs == rhs) if expr.op == "==" else (lhs != rhs)
                if (
                    isinstance(lhs, bool)
                    and isinstance(rhs, bool)
                ) or (
                    not isinstance(lhs, bool)
                    and not isinstance(rhs, bool)
                    and type(lhs) is type(rhs)
                ):
                    return (lhs == rhs) if expr.op == "==" else (lhs != rhs)
                return None

            if expr.op in ("<", "<=", ">", ">="):
                if (lhs_num and rhs_num) or (
                    isinstance(lhs, str)
                    and isinstance(rhs, str)
                    and len(lhs) == 1
                    and len(rhs) == 1
                ):
                    if expr.op == "<":
                        return lhs < rhs
                    if expr.op == "<=":
                        return lhs <= rhs
                    if expr.op == ">":
                        return lhs > rhs
                    return lhs >= rhs
                return None

            if (
                isinstance(lhs, int)
                and not isinstance(lhs, bool)
                and isinstance(rhs, int)
                and not isinstance(rhs, bool)
            ):
                if expr.op == "+":
                    res = lhs + rhs
                elif expr.op == "-":
                    res = lhs - rhs
                elif expr.op == "*":
                    res = lhs * rhs
                elif expr.op == "/":
                    if rhs == 0:
                        return None
                    res = _c_int_div(lhs, rhs)
                elif expr.op == "%":
                    if rhs == 0:
                        return None
                    res = _c_int_mod(lhs, rhs)
                else:
                    return None
                return res if INT64_MIN <= res <= INT64_MAX else None

            if lhs_num and rhs_num:
                f_lhs = float(lhs)
                f_rhs = float(rhs)
                if expr.op == "+":
                    f_res = f_lhs + f_rhs
                elif expr.op == "-":
                    f_res = f_lhs - f_rhs
                elif expr.op == "*":
                    f_res = f_lhs * f_rhs
                elif expr.op == "/":
                    if f_rhs == 0.0:
                        return None
                    f_res = f_lhs / f_rhs
                else:
                    return None
                return f_res if math.isfinite(f_res) else None

        return None


def run_semantic_phase(
    source: str,
    ast: Any,
    _options: dict[str, Any],
) -> PhaseOutcome:
    """Pipeline handler for Phase 3: Semantic Analysis."""
    program: Program = ast
    result = SemanticAnalyzer(program, source).analyze()
    symtab_dict = result.symbol_table.to_dict()

    if not result.ok:
        err_count = sum(1 for d in result.diagnostics if d.severity == Severity.ERROR)
        return PhaseOutcome(
            artifact=None,
            data=symtab_dict,
            summary=f"Semantic Analysis failed with {err_count} error(s)",
            diagnostics=result.diagnostics,
        )

    return PhaseOutcome(
        artifact=(result.ast, result.symbol_table),
        data={
            **symtab_dict,
            "annotated_ast": result.ast.to_dict(),
        },
        summary=f"{symtab_dict['scope_count']} scopes, {symtab_dict['symbol_count']} symbols verified",
        diagnostics=result.diagnostics,
    )
