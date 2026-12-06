"""Hierarchical lexical Symbol Table for LensC Semantic Analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from compiler.diagnostics import SourceSpan

SymbolKind = Literal["variable", "constant", "parameter", "function"]


@dataclass
class SymbolEntry:
    """Single declared identifier entry inside a lexical scope."""

    symbol_id: str
    name: str
    kind: SymbolKind
    data_type: str
    scope_id: str
    is_const: bool
    initialized: bool
    declared_span: SourceSpan
    const_value: int | float | bool | str | None = None
    param_types: list[str] = field(default_factory=list)
    return_type: str | None = None
    read_count: int = 0
    write_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol_id": self.symbol_id,
            "name": self.name,
            "kind": self.kind,
            "data_type": self.data_type,
            "scope_id": self.scope_id,
            "is_const": self.is_const,
            "initialized": self.initialized,
            "const_value": self.const_value,
            "param_types": list(self.param_types),
            "return_type": self.return_type,
            "declared_line": self.declared_span.line,
            "declared_column": self.declared_span.column,
            "read_count": self.read_count,
            "write_count": self.write_count,
        }


@dataclass
class Scope:
    """Lexical scope containing symbols declared directly within that block/function."""

    scope_id: str
    name: str
    parent_id: str | None
    depth: int
    symbols: dict[str, SymbolEntry] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "scope_id": self.scope_id,
            "name": self.name,
            "parent_id": self.parent_id,
            "depth": self.depth,
            "symbols": [entry.to_dict() for entry in self.symbols.values()],
        }


class SymbolTable:
    """Manages nested lexical scopes while retaining full scope history for inspection."""

    def __init__(self) -> None:
        self._scope_counter = 0
        self._symbol_counter = 0
        global_scope = Scope(
            scope_id="scope_000_global",
            name="global",
            parent_id=None,
            depth=0,
        )
        self._all_scopes: list[Scope] = [global_scope]
        self._scope_stack: list[Scope] = [global_scope]

    @property
    def global_scope(self) -> Scope:
        return self._all_scopes[0]

    @property
    def current_scope(self) -> Scope:
        return self._scope_stack[-1]

    @property
    def scopes(self) -> list[Scope]:
        return list(self._all_scopes)

    def enter_scope(self, name: str) -> Scope:
        """Push a new child scope nested under the current active scope."""
        self._scope_counter += 1
        parent = self.current_scope
        safe_tag = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in name)[:24]
        scope = Scope(
            scope_id=f"scope_{self._scope_counter:03d}_{safe_tag}",
            name=name,
            parent_id=parent.scope_id,
            depth=parent.depth + 1,
        )
        self._all_scopes.append(scope)
        self._scope_stack.append(scope)
        return scope

    def exit_scope(self) -> Scope:
        """Pop the active local scope (never pops the global scope)."""
        if len(self._scope_stack) <= 1:
            raise RuntimeError("Cannot exit the global scope")
        return self._scope_stack.pop()

    def lookup_local(self, name: str) -> SymbolEntry | None:
        """Look up `name` only in the current innermost scope."""
        return self.current_scope.symbols.get(name)

    def lookup(self, name: str) -> SymbolEntry | None:
        """Look up `name` lexically from innermost active scope outward to global."""
        for scope in reversed(self._scope_stack):
            entry = scope.symbols.get(name)
            if entry is not None:
                return entry
        return None

    def declare(
        self,
        *,
        name: str,
        kind: SymbolKind,
        data_type: str,
        is_const: bool,
        initialized: bool,
        declared_span: SourceSpan,
        const_value: int | float | bool | str | None = None,
        param_types: list[str] | None = None,
        return_type: str | None = None,
    ) -> SymbolEntry | None:
        """Declare a new symbol in the current scope. Returns None on same-scope duplicate."""
        if name in self.current_scope.symbols:
            return None

        self._symbol_counter += 1
        entry = SymbolEntry(
            symbol_id=f"sym_{self._symbol_counter:04d}",
            name=name,
            kind=kind,
            data_type=data_type,
            scope_id=self.current_scope.scope_id,
            is_const=is_const,
            initialized=initialized,
            declared_span=declared_span,
            const_value=const_value,
            param_types=list(param_types) if param_types is not None else [],
            return_type=return_type,
        )
        self.current_scope.symbols[name] = entry
        return entry

    def all_symbols(self) -> list[SymbolEntry]:
        """Return all declared symbols across all scopes in creation order."""
        entries: list[SymbolEntry] = []
        for scope in self._all_scopes:
            entries.extend(scope.symbols.values())
        return entries

    def snapshot_initialization(self) -> dict[str, bool]:
        """Capture initialization state of all visible symbols for branch-flow analysis."""
        state: dict[str, bool] = {}
        for scope in self._scope_stack:
            for entry in scope.symbols.values():
                state[entry.symbol_id] = entry.initialized
        return state

    def restore_initialization(self, state: dict[str, bool]) -> None:
        """Restore initialization flags for symbols tracked in `state`."""
        for scope in self._scope_stack:
            for entry in scope.symbols.values():
                if entry.symbol_id in state:
                    entry.initialized = state[entry.symbol_id]

    def to_dict(self) -> dict[str, Any]:
        """Serialize the complete hierarchical symbol table to JSON-compatible form."""
        total_symbols = sum(len(scope.symbols) for scope in self._all_scopes)
        return {
            "scope_count": len(self._all_scopes),
            "symbol_count": total_symbols,
            "scopes": [scope.to_dict() for scope in self._all_scopes],
        }
