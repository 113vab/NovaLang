"""Structured source locations and compiler diagnostic primitives."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class PhaseName(str, Enum):
    """Canonical identifiers for the six compiler phases and runtime VM."""

    LEXICAL = "lexical"
    SYNTAX = "syntax"
    SEMANTIC = "semantic"
    IR_GENERATION = "ir_generation"
    OPTIMIZATION = "optimization"
    TARGET_CODEGEN = "target_codegen"
    RUNTIME = "runtime"


class Severity(str, Enum):
    """Diagnostic severity levels."""

    ERROR = "error"
    WARNING = "warning"


SIX_PHASES: tuple[PhaseName, ...] = (
    PhaseName.LEXICAL,
    PhaseName.SYNTAX,
    PhaseName.SEMANTIC,
    PhaseName.IR_GENERATION,
    PhaseName.OPTIMIZATION,
    PhaseName.TARGET_CODEGEN,
)

PHASE_ORDER: dict[PhaseName, int] = {
    phase: idx for idx, phase in enumerate(SIX_PHASES, start=1)
}

PHASE_TITLES: dict[PhaseName, str] = {
    PhaseName.LEXICAL: "Lexical Analysis",
    PhaseName.SYNTAX: "Syntax Analysis",
    PhaseName.SEMANTIC: "Semantic Analysis",
    PhaseName.IR_GENERATION: "Intermediate Code Generation",
    PhaseName.OPTIMIZATION: "Code Optimization",
    PhaseName.TARGET_CODEGEN: "Target Code Generation",
    PhaseName.RUNTIME: "Controlled Execution (LensVM)",
}


@dataclass(frozen=True)
class SourceSpan:
    """Exact 1-based line/column span and 0-based character offset in source text."""

    line: int
    column: int
    end_line: int
    end_column: int
    offset: int = 0
    length: int = 1

    def __post_init__(self) -> None:
        if self.line < 1:
            raise ValueError(f"line must be >= 1, got {self.line}")
        if self.column < 1:
            raise ValueError(f"column must be >= 1, got {self.column}")
        if self.end_line < self.line:
            raise ValueError(
                f"end_line ({self.end_line}) cannot precede line ({self.line})"
            )
        if self.end_line == self.line and self.end_column < self.column:
            raise ValueError(
                f"end_column ({self.end_column}) cannot precede column ({self.column}) on the same line"
            )
        if self.offset < 0:
            raise ValueError(f"offset must be >= 0, got {self.offset}")
        if self.length < 0:
            raise ValueError(f"length must be >= 0, got {self.length}")

    @classmethod
    def point(cls, line: int, column: int, offset: int = 0) -> SourceSpan:
        """Create a zero-width / single-cursor span at a specific line and column."""
        return cls(
            line=line,
            column=column,
            end_line=line,
            end_column=column + 1,
            offset=offset,
            length=1,
        )

    @classmethod
    def merge(cls, start: SourceSpan, end: SourceSpan) -> SourceSpan:
        """Create a span covering from the start of `start` to the end of `end`."""
        merged_offset = min(start.offset, end.offset)
        end_pos = max(start.offset + start.length, end.offset + end.length)
        return cls(
            line=start.line,
            column=start.column,
            end_line=end.end_line,
            end_column=end.end_column,
            offset=merged_offset,
            length=max(0, end_pos - merged_offset),
        )


@dataclass(frozen=True)
class CompilerDiagnostic:
    """Structured error or warning emitted by any compiler phase or LensVM."""

    id: str
    phase: PhaseName
    severity: Severity
    code: str
    category: str
    message: str
    span: SourceSpan
    source_snippet: str
    explanation: str
    suggestion: str


def build_source_snippet(source: str, span: SourceSpan) -> str:
    """Render the offending source line with a line-number gutter and caret underline."""
    lines = source.splitlines()
    if not lines:
        return "  1 | \n    | ^"

    target_line_idx = min(max(span.line - 1, 0), len(lines) - 1)
    line_text = lines[target_line_idx]
    line_num = target_line_idx + 1
    gutter = f"{line_num:>4} | "
    blank_gutter = "     | "

    start_col = max(1, span.column)
    if span.end_line == span.line:
        caret_width = max(1, span.end_column - span.column)
    else:
        caret_width = max(1, len(line_text) - start_col + 1)

    # Clamp caret spacing cleanly if span points past line end (e.g. EOF)
    padding = " " * max(0, start_col - 1)
    carets = "^" * caret_width
    return f"{gutter}{line_text}\n{blank_gutter}{padding}{carets}"


def make_diagnostic(
    *,
    diag_id: str,
    phase: PhaseName,
    code: str,
    category: str,
    message: str,
    span: SourceSpan,
    source: str,
    explanation: str,
    suggestion: str,
    severity: Severity = Severity.ERROR,
) -> CompilerDiagnostic:
    """Factory that builds a complete CompilerDiagnostic including formatted source snippet."""
    return CompilerDiagnostic(
        id=diag_id,
        phase=phase,
        severity=severity,
        code=code,
        category=category,
        message=message,
        span=span,
        source_snippet=build_source_snippet(source, span),
        explanation=explanation,
        suggestion=suggestion,
    )
