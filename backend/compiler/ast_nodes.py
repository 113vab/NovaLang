"""Abstract Syntax Tree (AST) node definitions for LensC."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from compiler.diagnostics import SourceSpan


@dataclass
class ASTNode:
    """Base class for all LensC AST nodes."""

    node_id: str
    span: SourceSpan
    inferred_type: str | None = field(default=None, init=False)
    symbol_id: str | None = field(default=None, init=False)

    @property
    def node_type(self) -> str:
        return type(self).__name__

    def children(self) -> list[ASTNode]:
        return []

    def attributes(self) -> dict[str, Any]:
        return {}

    def to_dict(self) -> dict[str, Any]:
        """Serialize this AST node and its subtree to a JSON-compatible dictionary."""
        return {
            "node_id": self.node_id,
            "node_type": self.node_type,
            "properties": self.attributes(),
            "span": {
                "line": self.span.line,
                "column": self.span.column,
                "end_line": self.span.end_line,
                "end_column": self.span.end_column,
            },
            "inferred_type": self.inferred_type,
            "symbol_id": self.symbol_id,
            "children": [child.to_dict() for child in self.children()],
        }


# ---------------------------------------------------------------------------
# Program & Declarations
# ---------------------------------------------------------------------------


@dataclass
class Program(ASTNode):
    """Root AST node representing an entire LensC compilation unit."""

    declarations: list[ASTNode]

    def children(self) -> list[ASTNode]:
        return list(self.declarations)

    def attributes(self) -> dict[str, Any]:
        return {"declaration_count": len(self.declarations)}


@dataclass
class ParamNode(ASTNode):
    """Typed function parameter declaration."""

    name: str
    param_type: str

    def attributes(self) -> dict[str, Any]:
        return {"name": self.name, "param_type": self.param_type}


@dataclass
class VarDecl(ASTNode):
    """Variable or constant declaration."""

    name: str
    var_type: str
    is_const: bool
    initializer: Expr | None = None

    def children(self) -> list[ASTNode]:
        return [self.initializer] if self.initializer is not None else []

    def attributes(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "var_type": self.var_type,
            "is_const": self.is_const,
            "has_initializer": self.initializer is not None,
        }


@dataclass
class FunctionDecl(ASTNode):
    """Function declaration and body definition."""

    name: str
    return_type: str
    params: list[ParamNode]
    body: BlockStmt

    def children(self) -> list[ASTNode]:
        return [*self.params, self.body]

    def attributes(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "return_type": self.return_type,
            "param_count": len(self.params),
        }


# ---------------------------------------------------------------------------
# Statements
# ---------------------------------------------------------------------------


@dataclass
class Stmt(ASTNode):
    """Base class for statement AST nodes."""


@dataclass
class BlockStmt(Stmt):
    """Lexical block containing zero or more statements."""

    statements: list[Stmt]

    def children(self) -> list[ASTNode]:
        return list(self.statements)

    def attributes(self) -> dict[str, Any]:
        return {"statement_count": len(self.statements)}


@dataclass
class IfStmt(Stmt):
    """Conditional if / else-if / else statement."""

    condition: Expr
    then_branch: BlockStmt
    else_branch: BlockStmt | IfStmt | None = None

    def children(self) -> list[ASTNode]:
        nodes: list[ASTNode] = [self.condition, self.then_branch]
        if self.else_branch is not None:
            nodes.append(self.else_branch)
        return nodes

    def attributes(self) -> dict[str, Any]:
        return {"has_else": self.else_branch is not None}


@dataclass
class WhileStmt(Stmt):
    """While loop statement."""

    condition: Expr
    body: BlockStmt

    def children(self) -> list[ASTNode]:
        return [self.condition, self.body]


@dataclass
class ForStmt(Stmt):
    """For loop statement with optional init, condition, and update clauses."""

    init: VarDecl | AssignStmt | None
    condition: Expr | None
    update: AssignStmt | None
    body: BlockStmt

    def children(self) -> list[ASTNode]:
        nodes: list[ASTNode] = []
        if self.init is not None:
            nodes.append(self.init)
        if self.condition is not None:
            nodes.append(self.condition)
        if self.update is not None:
            nodes.append(self.update)
        nodes.append(self.body)
        return nodes

    def attributes(self) -> dict[str, Any]:
        return {
            "has_init": self.init is not None,
            "has_condition": self.condition is not None,
            "has_update": self.update is not None,
        }


@dataclass
class ReturnStmt(Stmt):
    """Return statement with optional return value expression."""

    value: Expr | None = None

    def children(self) -> list[ASTNode]:
        return [self.value] if self.value is not None else []

    def attributes(self) -> dict[str, Any]:
        return {"has_value": self.value is not None}


@dataclass
class PrintStmt(Stmt):
    """Built-in print(...) statement."""

    arguments: list[Expr]

    def children(self) -> list[ASTNode]:
        return list(self.arguments)

    def attributes(self) -> dict[str, Any]:
        return {"argument_count": len(self.arguments)}


@dataclass
class BreakStmt(Stmt):
    """Loop break statement."""


@dataclass
class ContinueStmt(Stmt):
    """Loop continue statement."""


@dataclass
class AssignStmt(Stmt):
    """Assignment statement: IDENT = expression."""

    target_name: str
    value: Expr
    target_span: SourceSpan | None = None

    def children(self) -> list[ASTNode]:
        return [self.value]

    def attributes(self) -> dict[str, Any]:
        return {"target_name": self.target_name}


@dataclass
class ExprStmt(Stmt):
    """Expression statement: expression;"""

    expression: Expr

    def children(self) -> list[ASTNode]:
        return [self.expression]


# ---------------------------------------------------------------------------
# Expressions
# ---------------------------------------------------------------------------


@dataclass
class Expr(ASTNode):
    """Base class for expression AST nodes."""


@dataclass
class BinaryExpr(Expr):
    """Binary infix operation."""

    op: str
    left: Expr
    right: Expr

    def children(self) -> list[ASTNode]:
        return [self.left, self.right]

    def attributes(self) -> dict[str, Any]:
        return {"op": self.op}


@dataclass
class UnaryExpr(Expr):
    """Unary prefix operation (-, +, !)."""

    op: str
    operand: Expr

    def children(self) -> list[ASTNode]:
        return [self.operand]

    def attributes(self) -> dict[str, Any]:
        return {"op": self.op}


@dataclass
class CallExpr(Expr):
    """Function call expression."""

    callee: str
    arguments: list[Expr]
    callee_span: SourceSpan | None = None

    def children(self) -> list[ASTNode]:
        return list(self.arguments)

    def attributes(self) -> dict[str, Any]:
        return {"callee": self.callee, "argument_count": len(self.arguments)}


@dataclass
class IdentifierExpr(Expr):
    """Variable or symbol reference expression."""

    name: str

    def attributes(self) -> dict[str, Any]:
        return {"name": self.name}


@dataclass
class LiteralExpr(Expr):
    """Typed literal constant expression."""

    value: int | float | bool | str
    literal_type: str  # "int" | "float" | "bool" | "char" | "string"

    def attributes(self) -> dict[str, Any]:
        return {"value": self.value, "literal_type": self.literal_type}


def count_ast_nodes(root: ASTNode) -> int:
    """Count total AST nodes in the subtree rooted at `root` iteratively."""
    count = 0
    stack: list[ASTNode] = [root]
    while stack:
        node = stack.pop()
        count += 1
        stack.extend(node.children())
    return count
