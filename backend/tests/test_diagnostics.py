"""Unit tests for SourceSpan, snippet formatting, and CompilerDiagnostic."""

import pytest

from compiler.diagnostics import (
    PHASE_ORDER,
    PHASE_TITLES,
    SIX_PHASES,
    PhaseName,
    Severity,
    SourceSpan,
    build_source_snippet,
    make_diagnostic,
)


def test_phase_metadata_completeness() -> None:
    assert len(SIX_PHASES) == 6
    assert [PHASE_ORDER[p] for p in SIX_PHASES] == [1, 2, 3, 4, 5, 6]
    for phase in PhaseName:
        assert phase in PHASE_TITLES


def test_source_span_validation() -> None:
    span = SourceSpan(line=2, column=5, end_line=2, end_column=9, offset=15, length=4)
    assert span.line == 2
    assert span.end_column == 9

    with pytest.raises(ValueError):
        SourceSpan(line=0, column=1, end_line=1, end_column=2)
    with pytest.raises(ValueError):
        SourceSpan(line=3, column=1, end_line=2, end_column=2)
    with pytest.raises(ValueError):
        SourceSpan(line=2, column=5, end_line=2, end_column=4)


def test_source_span_point_and_merge() -> None:
    start = SourceSpan(line=1, column=5, end_line=1, end_column=8, offset=4, length=3)
    end = SourceSpan(line=1, column=11, end_line=1, end_column=14, offset=10, length=3)
    merged = SourceSpan.merge(start, end)
    assert merged == SourceSpan(
        line=1, column=5, end_line=1, end_column=14, offset=4, length=9
    )

    pt = SourceSpan.point(line=4, column=7, offset=30)
    assert pt.end_column == 8
    assert pt.length == 1


def test_build_source_snippet_single_and_multiline() -> None:
    src = "int main() {\n    int x = 10 @ 2;\n    return 0;\n}"
    span = SourceSpan(line=2, column=16, end_line=2, end_column=17, offset=28, length=1)
    snippet = build_source_snippet(src, span)
    assert "   2 |     int x = 10 @ 2;" in snippet
    assert "     |                ^" in snippet

    # Empty source fallback
    empty_snippet = build_source_snippet("", SourceSpan.point(1, 1, 0))
    assert "^" in empty_snippet


def test_make_diagnostic_builds_full_record() -> None:
    src = 'int main() {\n    int x = "bad";\n}'
    span = SourceSpan(line=2, column=13, end_line=2, end_column=18, offset=25, length=5)
    diag = make_diagnostic(
        diag_id="diag_1",
        phase=PhaseName.SEMANTIC,
        code="SEM003",
        category="Type Mismatch",
        message="Cannot assign string to int variable 'x'",
        span=span,
        source=src,
        explanation="Variable 'x' has static type 'int', which cannot hold 'string'.",
        suggestion="Change the value to an integer literal or declare 'x' as 'string'.",
    )
    assert diag.severity == Severity.ERROR
    assert diag.phase == PhaseName.SEMANTIC
    assert "^^^^^" in diag.source_snippet
