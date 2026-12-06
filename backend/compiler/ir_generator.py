"""Phase 4: Three-Address Code (TAC) Intermediate Representation Generator."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from compiler.ast_nodes import (
    AssignStmt,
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
    PrintStmt,
    Program,
    ReturnStmt,
    Stmt,
    UnaryExpr,
    VarDecl,
    WhileStmt,
)
from compiler.diagnostics import CompilerDiagnostic, Severity, SourceSpan
from compiler.pipeline import PhaseOutcome
from compiler.symbol_table import SymbolTable


class TACOp(str, Enum):
    """Three-Address Code operation codes."""

    ASSIGN = "ASSIGN"
    ADD = "ADD"
    SUB = "SUB"
    MUL = "MUL"
    DIV = "DIV"
    MOD = "MOD"
    NEG = "NEG"
    NOT = "NOT"
    EQ = "EQ"
    NEQ = "NEQ"
    LT = "LT"
    LTE = "LTE"
    GT = "GT"
    GTE = "GTE"
    AND = "AND"
    OR = "OR"
    INT_TO_FLOAT = "INT_TO_FLOAT"
    LABEL = "LABEL"
    GOTO = "GOTO"
    IF_FALSE_GOTO = "IF_FALSE_GOTO"
    PARAM = "PARAM"
    CALL = "CALL"
    RETURN = "RETURN"
    PRINT = "PRINT"
    PRINT_NEWLINE = "PRINT_NEWLINE"
    FUNC_BEGIN = "FUNC_BEGIN"
    FUNC_PARAM = "FUNC_PARAM"
    FUNC_END = "FUNC_END"


BINARY_TAC_OP: dict[str, TACOp] = {
    "+": TACOp.ADD,
    "-": TACOp.SUB,
    "*": TACOp.MUL,
    "/": TACOp.DIV,
    "%": TACOp.MOD,
    "==": TACOp.EQ,
    "!=": TACOp.NEQ,
    "<": TACOp.LT,
    "<=": TACOp.LTE,
    ">": TACOp.GT,
    ">=": TACOp.GTE,
}

BINARY_OP_SYMBOL: dict[TACOp, str] = {op: sym for sym, op in BINARY_TAC_OP.items()}


def encode_literal(value: int | float | bool | str, literal_type: str) -> str:
    """Format a typed LensC literal into an unambiguous TAC operand string."""
    if literal_type == "bool":
        return "true" if value else "false"
    if literal_type == "int":
        return str(int(value))
    if literal_type == "float":
        return repr(float(value))
    if literal_type == "char":
        ch = str(value)
        escaped = (
            ch.replace("\\", "\\\\")
            .replace("'", "\\'")
            .replace("\n", "\\n")
            .replace("\t", "\\t")
            .replace("\0", "\\0")
        )
        return f"'{escaped}'"
    if literal_type == "string":
        return json.dumps(str(value))
    return str(value)


def format_tac_instruction(
    op: TACOp,
    arg1: str | None,
    arg2: str | None,
    result: str | None,
    operator: str | None = None,
) -> str:
    """Format a TAC quadruple into a human-readable three-address line."""
    if op == TACOp.ASSIGN:
        return f"{result} = {arg1}"
    if op in BINARY_OP_SYMBOL:
        sym = operator or BINARY_OP_SYMBOL[op]
        return f"{result} = {arg1} {sym} {arg2}"
    if op == TACOp.NEG:
        return f"{result} = -{arg1}"
    if op == TACOp.NOT:
        return f"{result} = !{arg1}"
    if op == TACOp.INT_TO_FLOAT:
        return f"{result} = INT_TO_FLOAT {arg1}"
    if op == TACOp.LABEL:
        return f"LABEL {arg1}"
    if op == TACOp.GOTO:
        return f"GOTO {arg1}"
    if op == TACOp.IF_FALSE_GOTO:
        return f"IF_FALSE {arg1} GOTO {result}"
    if op == TACOp.PARAM:
        return f"PARAM {arg1}"
    if op == TACOp.CALL:
        if result:
            return f"{result} = CALL {arg1}, {arg2}"
        return f"CALL {arg1}, {arg2}"
    if op == TACOp.RETURN:
        return f"RETURN {arg1}" if arg1 is not None else "RETURN"
    if op == TACOp.PRINT:
        return f"PRINT {arg1}"
    if op == TACOp.PRINT_NEWLINE:
        return "PRINT_NEWLINE"
    if op == TACOp.FUNC_BEGIN:
        return f"FUNC_BEGIN {arg1}"
    if op == TACOp.FUNC_PARAM:
        return f"FUNC_PARAM {arg1}"
    if op == TACOp.FUNC_END:
        return f"FUNC_END {arg1}"
    return f"{op.value} {arg1 or ''} {arg2 or ''} -> {result or ''}".strip()


@dataclass
class TACInstruction:
    """Structured Three-Address Code (TAC) instruction."""

    index: int
    id: str
    op: TACOp
    arg1: str | None
    arg2: str | None
    result: str | None
    operator: str | None
    function_context: str
    ast_node_id: str | None
    span: SourceSpan | None
    source_line: int
    value_type: str | None
    formatted: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "id": self.id,
            "op": self.op.value,
            "arg1": self.arg1,
            "arg2": self.arg2,
            "result": self.result,
            "operator": self.operator,
            "function_context": self.function_context,
            "ast_node_id": self.ast_node_id,
            "source_line": self.source_line,
            "span": (
                {
                    "line": self.span.line,
                    "column": self.span.column,
                    "end_line": self.span.end_line,
                    "end_column": self.span.end_column,
                }
                if self.span is not None
                else None
            ),
            "value_type": self.value_type,
            "formatted": self.formatted,
        }


@dataclass
class IRResult:
    """Result returned by IRGenerator.generate()."""

    instructions: list[TACInstruction]
    functions: list[str]
    symbol_bindings: dict[str, str] = field(default_factory=dict)
    global_symbols: set[str] = field(default_factory=set)
    const_symbols: set[str] = field(default_factory=set)
    diagnostics: list[CompilerDiagnostic] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(d.severity == Severity.ERROR for d in self.diagnostics)


class IRGenerator:
    """Lowers a semantically validated LensC AST into Three-Address Code (TAC)."""

    def __init__(self, ast: Program, symbol_table: SymbolTable, source: str) -> None:
        self._ast = ast
        self._symtab = symbol_table
        self._source = source
        self._instructions: list[TACInstruction] = []
        self._functions: list[str] = []
        self._temp_counter = 0
        self._label_counter = 0
        self._current_context = "<global>"
        self._current_function_return_type = "void"
        self._loop_stack: list[tuple[str, str]] = []  # (continue_label, break_label)
        self._symbol_ir_names: dict[str, str] = self._build_ir_symbol_names()
        self._global_names: set[str] = {
            self._symbol_ir_names[e.symbol_id]
            for e in self._symtab.global_scope.symbols.values()
            if e.kind in ("variable", "constant")
        }
        self._const_names: set[str] = {
            self._symbol_ir_names[e.symbol_id]
            for e in self._symtab.all_symbols()
            if e.is_const and e.kind in ("variable", "constant") and e.symbol_id in self._symbol_ir_names
        }

    def _build_ir_symbol_names(self) -> dict[str, str]:
        """Assign unambiguous TAC variable names while preserving readability."""
        mapping: dict[str, str] = {}
        global_names: set[str] = set()

        for entry in self._symtab.global_scope.symbols.values():
            if entry.kind in ("variable", "constant"):
                mapping[entry.symbol_id] = entry.name
                global_names.add(entry.name)

        # Within each top-level function tree, keep bare name on first local use unless shadowing.
        fn_seen_names: dict[str, set[str]] = {}
        scope_to_fn: dict[str, str] = {}
        for scope in self._symtab.scopes:
            if scope.depth == 1 and scope.name.startswith("function:"):
                scope_to_fn[scope.scope_id] = scope.scope_id
                fn_seen_names[scope.scope_id] = set(global_names)
            elif scope.parent_id in scope_to_fn:
                scope_to_fn[scope.scope_id] = scope_to_fn[scope.parent_id]

            if scope.depth >= 1:
                fn_root = scope_to_fn.get(scope.scope_id, scope.scope_id)
                used = fn_seen_names.setdefault(fn_root, set(global_names))
                for entry in scope.symbols.values():
                    if entry.kind == "function":
                        continue
                    candidate = entry.name
                    if candidate not in used:
                        used.add(candidate)
                        mapping[entry.symbol_id] = candidate
                    else:
                        suffix = 2
                        while f"{candidate}${suffix}" in used:
                            suffix += 1
                        unique_name = f"{candidate}${suffix}"
                        used.add(unique_name)
                        mapping[entry.symbol_id] = unique_name

        return mapping

    def generate(self) -> IRResult:
        """Lower the entire Program AST into TAC instructions."""
        # Emit global variable/constant initializations first in <global> context
        for decl in self._ast.declarations:
            if isinstance(decl, VarDecl):
                self._emit_var_decl(decl)

        # Emit each function body
        for decl in self._ast.declarations:
            if isinstance(decl, FunctionDecl):
                self._emit_function(decl)

        return IRResult(
            instructions=self._instructions,
            functions=self._functions,
            symbol_bindings=dict(self._symbol_ir_names),
            global_symbols=set(self._global_names),
            const_symbols=set(self._const_names),
        )

    # ------------------------------------------------------------------
    # Allocators & emitters
    # ------------------------------------------------------------------

    def _new_temp(self) -> str:
        self._temp_counter += 1
        return f"t{self._temp_counter}"

    def _new_label(self) -> str:
        self._label_counter += 1
        return f"L{self._label_counter}"

    def _ir_name(self, symbol_id: str | None, fallback: str) -> str:
        if symbol_id is not None and symbol_id in self._symbol_ir_names:
            return self._symbol_ir_names[symbol_id]
        return fallback

    def _emit(
        self,
        op: TACOp,
        *,
        arg1: str | None = None,
        arg2: str | None = None,
        result: str | None = None,
        operator: str | None = None,
        ast_node_id: str | None = None,
        span: SourceSpan | None = None,
        value_type: str | None = None,
    ) -> TACInstruction:
        idx = len(self._instructions)
        instr = TACInstruction(
            index=idx,
            id=f"tac_{idx + 1:04d}",
            op=op,
            arg1=arg1,
            arg2=arg2,
            result=result,
            operator=operator,
            function_context=self._current_context,
            ast_node_id=ast_node_id,
            span=span,
            source_line=span.line if span is not None else 0,
            value_type=value_type,
            formatted=format_tac_instruction(op, arg1, arg2, result, operator),
        )
        self._instructions.append(instr)
        return instr

    def _widen_if_needed(
        self,
        operand: str,
        actual_type: str | None,
        target_type: str | None,
        *,
        ast_node_id: str | None,
        span: SourceSpan | None,
    ) -> str:
        if target_type == "float" and actual_type == "int":
            temp = self._new_temp()
            self._emit(
                TACOp.INT_TO_FLOAT,
                arg1=operand,
                result=temp,
                ast_node_id=ast_node_id,
                span=span,
                value_type="float",
            )
            return temp
        return operand

    # ------------------------------------------------------------------
    # Declarations & Functions
    # ------------------------------------------------------------------

    def _emit_function(self, fn: FunctionDecl) -> None:
        self._functions.append(fn.name)
        prev_context = self._current_context
        prev_ret_type = self._current_function_return_type
        self._current_context = fn.name
        self._current_function_return_type = fn.return_type

        self._emit(
            TACOp.FUNC_BEGIN,
            arg1=fn.name,
            ast_node_id=fn.node_id,
            span=fn.span,
            value_type=fn.return_type,
        )

        for param in fn.params:
            p_name = self._ir_name(param.symbol_id, param.name)
            self._emit(
                TACOp.FUNC_PARAM,
                arg1=p_name,
                ast_node_id=param.node_id,
                span=param.span,
                value_type=param.param_type,
            )

        self._emit_block(fn.body)

        # Ensure void functions always have an explicit trailing RETURN for clean VM exit
        if fn.return_type == "void":
            if not self._instructions or self._instructions[-1].op != TACOp.RETURN:
                self._emit(
                    TACOp.RETURN,
                    ast_node_id=fn.node_id,
                    span=fn.span,
                    value_type="void",
                )

        self._emit(
            TACOp.FUNC_END,
            arg1=fn.name,
            ast_node_id=fn.node_id,
            span=fn.span,
            value_type=fn.return_type,
        )

        self._current_context = prev_context
        self._current_function_return_type = prev_ret_type

    def _emit_var_decl(self, decl: VarDecl) -> None:
        if decl.initializer is None:
            return
        rhs, rhs_type = self._emit_expr(decl.initializer)
        rhs = self._widen_if_needed(
            rhs,
            rhs_type,
            decl.var_type,
            ast_node_id=decl.node_id,
            span=decl.span,
        )
        target = self._ir_name(decl.symbol_id, decl.name)
        self._emit(
            TACOp.ASSIGN,
            arg1=rhs,
            result=target,
            operator="=",
            ast_node_id=decl.node_id,
            span=decl.span,
            value_type=decl.var_type,
        )

    # ------------------------------------------------------------------
    # Statements & Control Flow
    # ------------------------------------------------------------------

    def _emit_block(self, block: BlockStmt) -> None:
        for stmt in block.statements:
            self._emit_stmt(stmt)

    def _emit_stmt(self, stmt: Stmt) -> None:
        if isinstance(stmt, VarDecl):
            self._emit_var_decl(stmt)
        elif isinstance(stmt, BlockStmt):
            self._emit_block(stmt)
        elif isinstance(stmt, AssignStmt):
            self._emit_assign_stmt(stmt)
        elif isinstance(stmt, IfStmt):
            self._emit_if_stmt(stmt)
        elif isinstance(stmt, WhileStmt):
            self._emit_while_stmt(stmt)
        elif isinstance(stmt, ForStmt):
            self._emit_for_stmt(stmt)
        elif isinstance(stmt, ReturnStmt):
            self._emit_return_stmt(stmt)
        elif isinstance(stmt, PrintStmt):
            self._emit_print_stmt(stmt)
        elif isinstance(stmt, BreakStmt):
            _, break_label = self._loop_stack[-1]
            self._emit(
                TACOp.GOTO,
                arg1=break_label,
                ast_node_id=stmt.node_id,
                span=stmt.span,
            )
        elif isinstance(stmt, ContinueStmt):
            cont_label, _ = self._loop_stack[-1]
            self._emit(
                TACOp.GOTO,
                arg1=cont_label,
                ast_node_id=stmt.node_id,
                span=stmt.span,
            )
        elif isinstance(stmt, ExprStmt):
            self._emit_expr(stmt.expression)

    def _emit_assign_stmt(self, stmt: AssignStmt) -> None:
        rhs, rhs_type = self._emit_expr(stmt.value)
        rhs = self._widen_if_needed(
            rhs,
            rhs_type,
            stmt.inferred_type,
            ast_node_id=stmt.node_id,
            span=stmt.span,
        )
        target = self._ir_name(stmt.symbol_id, stmt.target_name)
        self._emit(
            TACOp.ASSIGN,
            arg1=rhs,
            result=target,
            operator="=",
            ast_node_id=stmt.node_id,
            span=stmt.span,
            value_type=stmt.inferred_type,
        )

    def _emit_if_stmt(self, stmt: IfStmt) -> None:
        cond_val, _ = self._emit_expr(stmt.condition)

        if stmt.else_branch is None:
            end_label = self._new_label()
            self._emit(
                TACOp.IF_FALSE_GOTO,
                arg1=cond_val,
                result=end_label,
                ast_node_id=stmt.node_id,
                span=stmt.condition.span,
            )
            self._emit_block(stmt.then_branch)
            self._emit(
                TACOp.LABEL,
                arg1=end_label,
                ast_node_id=stmt.node_id,
                span=stmt.span,
            )
            return

        else_label = self._new_label()
        end_label = self._new_label()
        self._emit(
            TACOp.IF_FALSE_GOTO,
            arg1=cond_val,
            result=else_label,
            ast_node_id=stmt.node_id,
            span=stmt.condition.span,
        )
        self._emit_block(stmt.then_branch)
        self._emit(
            TACOp.GOTO,
            arg1=end_label,
            ast_node_id=stmt.node_id,
            span=stmt.then_branch.span,
        )
        self._emit(
            TACOp.LABEL,
            arg1=else_label,
            ast_node_id=stmt.else_branch.node_id,
            span=stmt.else_branch.span,
        )
        if isinstance(stmt.else_branch, IfStmt):
            self._emit_if_stmt(stmt.else_branch)
        else:
            self._emit_block(stmt.else_branch)
        self._emit(
            TACOp.LABEL,
            arg1=end_label,
            ast_node_id=stmt.node_id,
            span=stmt.span,
        )

    def _emit_while_stmt(self, stmt: WhileStmt) -> None:
        cond_label = self._new_label()
        end_label = self._new_label()

        self._emit(
            TACOp.LABEL,
            arg1=cond_label,
            ast_node_id=stmt.node_id,
            span=stmt.span,
        )
        cond_val, _ = self._emit_expr(stmt.condition)
        self._emit(
            TACOp.IF_FALSE_GOTO,
            arg1=cond_val,
            result=end_label,
            ast_node_id=stmt.node_id,
            span=stmt.condition.span,
        )

        self._loop_stack.append((cond_label, end_label))
        try:
            self._emit_block(stmt.body)
        finally:
            self._loop_stack.pop()

        self._emit(
            TACOp.GOTO,
            arg1=cond_label,
            ast_node_id=stmt.node_id,
            span=stmt.span,
        )
        self._emit(
            TACOp.LABEL,
            arg1=end_label,
            ast_node_id=stmt.node_id,
            span=stmt.span,
        )

    def _emit_for_stmt(self, stmt: ForStmt) -> None:
        if stmt.init is not None:
            self._emit_stmt(stmt.init)

        cond_label = self._new_label()
        update_label = self._new_label()
        end_label = self._new_label()

        self._emit(
            TACOp.LABEL,
            arg1=cond_label,
            ast_node_id=stmt.node_id,
            span=stmt.span,
        )
        if stmt.condition is not None:
            cond_val, _ = self._emit_expr(stmt.condition)
            self._emit(
                TACOp.IF_FALSE_GOTO,
                arg1=cond_val,
                result=end_label,
                ast_node_id=stmt.node_id,
                span=stmt.condition.span,
            )

        self._loop_stack.append((update_label, end_label))
        try:
            self._emit_block(stmt.body)
        finally:
            self._loop_stack.pop()

        self._emit(
            TACOp.LABEL,
            arg1=update_label,
            ast_node_id=stmt.node_id,
            span=stmt.span,
        )
        if stmt.update is not None:
            self._emit_assign_stmt(stmt.update)

        self._emit(
            TACOp.GOTO,
            arg1=cond_label,
            ast_node_id=stmt.node_id,
            span=stmt.span,
        )
        self._emit(
            TACOp.LABEL,
            arg1=end_label,
            ast_node_id=stmt.node_id,
            span=stmt.span,
        )

    def _emit_return_stmt(self, stmt: ReturnStmt) -> None:
        if stmt.value is None:
            self._emit(
                TACOp.RETURN,
                ast_node_id=stmt.node_id,
                span=stmt.span,
                value_type="void",
            )
            return

        val, val_type = self._emit_expr(stmt.value)
        val = self._widen_if_needed(
            val,
            val_type,
            self._current_function_return_type,
            ast_node_id=stmt.node_id,
            span=stmt.span,
        )
        self._emit(
            TACOp.RETURN,
            arg1=val,
            ast_node_id=stmt.node_id,
            span=stmt.span,
            value_type=self._current_function_return_type,
        )

    def _emit_print_stmt(self, stmt: PrintStmt) -> None:
        for arg in stmt.arguments:
            val, val_type = self._emit_expr(arg)
            self._emit(
                TACOp.PRINT,
                arg1=val,
                ast_node_id=arg.node_id,
                span=arg.span,
                value_type=val_type,
            )
        self._emit(
            TACOp.PRINT_NEWLINE,
            ast_node_id=stmt.node_id,
            span=stmt.span,
        )

    # ------------------------------------------------------------------
    # Expressions
    # ------------------------------------------------------------------

    def _emit_expr(self, expr: Expr) -> tuple[str, str | None]:
        if isinstance(expr, LiteralExpr):
            return encode_literal(expr.value, expr.literal_type), expr.literal_type

        if isinstance(expr, IdentifierExpr):
            return self._ir_name(expr.symbol_id, expr.name), expr.inferred_type

        if isinstance(expr, UnaryExpr):
            val, val_type = self._emit_expr(expr.operand)
            if expr.op == "+":
                return val, expr.inferred_type or val_type
            op = TACOp.NEG if expr.op == "-" else TACOp.NOT
            temp = self._new_temp()
            self._emit(
                op,
                arg1=val,
                result=temp,
                operator=expr.op,
                ast_node_id=expr.node_id,
                span=expr.span,
                value_type=expr.inferred_type,
            )
            return temp, expr.inferred_type

        if isinstance(expr, BinaryExpr):
            if expr.op == "&&":
                return self._emit_short_circuit_and(expr)
            if expr.op == "||":
                return self._emit_short_circuit_or(expr)
            return self._emit_binary_expr(expr)

        if isinstance(expr, CallExpr):
            return self._emit_call_expr(expr)

        raise TypeError(f"Unsupported expression node in IRGenerator: {type(expr).__name__}")

    def _emit_short_circuit_and(self, expr: BinaryExpr) -> tuple[str, str | None]:
        false_label = self._new_label()
        end_label = self._new_label()
        temp = self._new_temp()

        lhs, _ = self._emit_expr(expr.left)
        self._emit(
            TACOp.IF_FALSE_GOTO,
            arg1=lhs,
            result=false_label,
            ast_node_id=expr.node_id,
            span=expr.left.span,
        )

        rhs, _ = self._emit_expr(expr.right)
        self._emit(
            TACOp.ASSIGN,
            arg1=rhs,
            result=temp,
            operator="=",
            ast_node_id=expr.node_id,
            span=expr.right.span,
            value_type="bool",
        )
        self._emit(
            TACOp.GOTO,
            arg1=end_label,
            ast_node_id=expr.node_id,
            span=expr.span,
        )
        self._emit(
            TACOp.LABEL,
            arg1=false_label,
            ast_node_id=expr.node_id,
            span=expr.span,
        )
        self._emit(
            TACOp.ASSIGN,
            arg1="false",
            result=temp,
            operator="=",
            ast_node_id=expr.node_id,
            span=expr.span,
            value_type="bool",
        )
        self._emit(
            TACOp.LABEL,
            arg1=end_label,
            ast_node_id=expr.node_id,
            span=expr.span,
        )
        return temp, "bool"

    def _emit_short_circuit_or(self, expr: BinaryExpr) -> tuple[str, str | None]:
        eval_rhs_label = self._new_label()
        end_label = self._new_label()
        temp = self._new_temp()

        lhs, _ = self._emit_expr(expr.left)
        self._emit(
            TACOp.IF_FALSE_GOTO,
            arg1=lhs,
            result=eval_rhs_label,
            ast_node_id=expr.node_id,
            span=expr.left.span,
        )
        self._emit(
            TACOp.ASSIGN,
            arg1="true",
            result=temp,
            operator="=",
            ast_node_id=expr.node_id,
            span=expr.span,
            value_type="bool",
        )
        self._emit(
            TACOp.GOTO,
            arg1=end_label,
            ast_node_id=expr.node_id,
            span=expr.span,
        )
        self._emit(
            TACOp.LABEL,
            arg1=eval_rhs_label,
            ast_node_id=expr.node_id,
            span=expr.span,
        )
        rhs, _ = self._emit_expr(expr.right)
        self._emit(
            TACOp.ASSIGN,
            arg1=rhs,
            result=temp,
            operator="=",
            ast_node_id=expr.node_id,
            span=expr.right.span,
            value_type="bool",
        )
        self._emit(
            TACOp.LABEL,
            arg1=end_label,
            ast_node_id=expr.node_id,
            span=expr.span,
        )
        return temp, "bool"

    def _emit_binary_expr(self, expr: BinaryExpr) -> tuple[str, str | None]:
        lhs, lhs_type = self._emit_expr(expr.left)
        rhs, rhs_type = self._emit_expr(expr.right)

        # Widen int operand to float if mixed int/float arithmetic or comparison
        if "float" in (lhs_type, rhs_type):
            lhs = self._widen_if_needed(
                lhs, lhs_type, "float", ast_node_id=expr.left.node_id, span=expr.left.span
            )
            rhs = self._widen_if_needed(
                rhs, rhs_type, "float", ast_node_id=expr.right.node_id, span=expr.right.span
            )

        op = BINARY_TAC_OP[expr.op]
        temp = self._new_temp()
        self._emit(
            op,
            arg1=lhs,
            arg2=rhs,
            result=temp,
            operator=expr.op,
            ast_node_id=expr.node_id,
            span=expr.span,
            value_type=expr.inferred_type,
        )
        return temp, expr.inferred_type

    def _emit_call_expr(self, expr: CallExpr) -> tuple[str, str | None]:
        param_types: list[str] = []
        fn_entry = self._symtab.global_scope.symbols.get(expr.callee)
        if fn_entry is not None:
            param_types = fn_entry.param_types

        # Evaluate all arguments first (handles nested calls f(g(1), h(2)) cleanly)
        evaluated_args: list[tuple[str, str | None, Expr]] = []
        for idx, arg in enumerate(expr.arguments):
            arg_val, arg_type = self._emit_expr(arg)
            expected_type = param_types[idx] if idx < len(param_types) else arg_type
            arg_val = self._widen_if_needed(
                arg_val, arg_type, expected_type, ast_node_id=arg.node_id, span=arg.span
            )
            evaluated_args.append((arg_val, expected_type, arg))

        for arg_val, param_type, arg in evaluated_args:
            self._emit(
                TACOp.PARAM,
                arg1=arg_val,
                ast_node_id=arg.node_id,
                span=arg.span,
                value_type=param_type,
            )

        ret_temp = None if expr.inferred_type == "void" else self._new_temp()
        self._emit(
            TACOp.CALL,
            arg1=expr.callee,
            arg2=str(len(evaluated_args)),
            result=ret_temp,
            ast_node_id=expr.node_id,
            span=expr.span,
            value_type=expr.inferred_type,
        )
        return ret_temp or "", expr.inferred_type


def run_ir_generation_phase(
    source: str,
    semantic_artifact: Any,
    _options: dict[str, Any],
) -> PhaseOutcome:
    """Pipeline handler for Phase 4: Intermediate Code Generation."""
    ast, symbol_table = semantic_artifact
    result = IRGenerator(ast, symbol_table, source).generate()
    serialized = [instr.to_dict() for instr in result.instructions]

    return PhaseOutcome(
        artifact=result,
        data={
            "instruction_count": len(serialized),
            "functions": result.functions,
            "symbol_bindings": result.symbol_bindings,
            "instructions": serialized,
        },
        summary=f"{len(serialized)} TAC instructions generated",
        diagnostics=result.diagnostics,
    )
