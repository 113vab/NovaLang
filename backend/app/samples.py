"""Curated valid and invalid LensC sample programs for NovaLang."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from compiler.diagnostics import PhaseName
from compiler.pipeline import PhaseStatus

SampleCategory = Literal[
    "valid",
    "lexical_error",
    "syntax_error",
    "semantic_error",
    "runtime_error",
]
SampleDifficulty = Literal["beginner", "intermediate", "advanced"]
ExpectedExecutionStatus = Literal["completed", "runtime_error", "skipped"]


class SampleProgram(BaseModel):
    """Metadata, source code, and expected compilation/execution outcomes for a sample."""

    id: str
    title: str
    description: str
    category: SampleCategory
    is_valid: bool
    difficulty: SampleDifficulty
    source: str
    expected_phase_status: dict[PhaseName, PhaseStatus]
    expected_failed_phase: PhaseName | None = None
    expected_error_code: str | None = None
    expected_execution_status: ExpectedExecutionStatus
    expected_stdout: str | None = None
    expected_exit_code: int | None = None


def _all_passed() -> dict[PhaseName, PhaseStatus]:
    return {
        PhaseName.LEXICAL: PhaseStatus.PASSED,
        PhaseName.SYNTAX: PhaseStatus.PASSED,
        PhaseName.SEMANTIC: PhaseStatus.PASSED,
        PhaseName.IR_GENERATION: PhaseStatus.PASSED,
        PhaseName.OPTIMIZATION: PhaseStatus.PASSED,
        PhaseName.TARGET_CODEGEN: PhaseStatus.PASSED,
    }


def _fail_at(phase: PhaseName) -> dict[PhaseName, PhaseStatus]:
    order = (
        PhaseName.LEXICAL,
        PhaseName.SYNTAX,
        PhaseName.SEMANTIC,
        PhaseName.IR_GENERATION,
        PhaseName.OPTIMIZATION,
        PhaseName.TARGET_CODEGEN,
    )
    result: dict[PhaseName, PhaseStatus] = {}
    failed = False
    for p in order:
        if p == phase:
            result[p] = PhaseStatus.FAILED
            failed = True
        elif failed:
            result[p] = PhaseStatus.SKIPPED
        else:
            result[p] = PhaseStatus.PASSED
    return result


CURATED_SAMPLES: tuple[SampleProgram, ...] = (
    # ------------------------------------------------------------------
    # Valid LensC Samples (15)
    # ------------------------------------------------------------------
    SampleProgram(
        id="hello-world",
        title="Hello World",
        description="Minimal LensC entry point printing a greeting string to the VM console.",
        category="valid",
        is_valid=True,
        difficulty="beginner",
        source=(
            "// Hello World in LensC\n"
            "int main() {\n"
            '    print("Hello, NovaLang!");\n'
            "    return 0;\n"
            "}\n"
        ),
        expected_phase_status=_all_passed(),
        expected_execution_status="completed",
        expected_stdout="Hello, NovaLang!\n",
        expected_exit_code=0,
    ),
    SampleProgram(
        id="arithmetic",
        title="Arithmetic & Precedence",
        description="Demonstrates +, -, *, /, %, unary minus, and parenthesized operator precedence.",
        category="valid",
        is_valid=True,
        difficulty="beginner",
        source=(
            "int main() {\n"
            "    int a = 10 + 2 * 6;\n"
            "    int b = (10 + 2) * 6;\n"
            "    int c = 29 / 5;\n"
            "    int d = 29 % 5;\n"
            "    int e = -c + 10;\n"
            "    print(a, b, c, d, e);\n"
            "    return 0;\n"
            "}\n"
        ),
        expected_phase_status=_all_passed(),
        expected_execution_status="completed",
        expected_stdout="22 72 5 4 5\n",
        expected_exit_code=0,
    ),
    SampleProgram(
        id="variables-constants",
        title="Variables, Constants & Optimization",
        description="Declares all five LensC value types plus const folding, propagation, and dead-store removal.",
        category="valid",
        is_valid=True,
        difficulty="beginner",
        source=(
            "int main() {\n"
            "    const int BASE = 2 + 3;\n"
            "    int scaled = BASE * 4;\n"
            "    float ratio = 3.5;\n"
            "    bool active = true;\n"
            "    char grade = 'A';\n"
            '    string tag = "LensC";\n'
            "    int unused = 999;\n"
            "    print(tag, scaled, ratio, active, grade);\n"
            "    return 0;\n"
            "}\n"
        ),
        expected_phase_status=_all_passed(),
        expected_execution_status="completed",
        expected_stdout="LensC 20 3.5 true A\n",
        expected_exit_code=0,
    ),
    SampleProgram(
        id="conditionals",
        title="Conditionals (if / else if / else)",
        description="Uses relational and equality comparisons inside multi-branch conditional statements.",
        category="valid",
        is_valid=True,
        difficulty="beginner",
        source=(
            "void classify(int n) {\n"
            "    if (n < 0) {\n"
            '        print(n, "is negative");\n'
            "    } else if (n == 0) {\n"
            '        print(n, "is zero");\n'
            "    } else {\n"
            '        print(n, "is positive");\n'
            "    }\n"
            "}\n"
            "\n"
            "int main() {\n"
            "    classify(-5);\n"
            "    classify(0);\n"
            "    classify(12);\n"
            "    return 0;\n"
            "}\n"
        ),
        expected_phase_status=_all_passed(),
        expected_execution_status="completed",
        expected_stdout="-5 is negative\n0 is zero\n12 is positive\n",
        expected_exit_code=0,
    ),
    SampleProgram(
        id="loops",
        title="While & For Loops",
        description="Computes an arithmetic sum with a while loop and powers of two with a for loop.",
        category="valid",
        is_valid=True,
        difficulty="beginner",
        source=(
            "int main() {\n"
            "    int sum = 0;\n"
            "    int i = 1;\n"
            "    while (i <= 5) {\n"
            "        sum = sum + i;\n"
            "        i = i + 1;\n"
            "    }\n"
            "    int power = 1;\n"
            "    for (int k = 0; k < 4; k = k + 1) {\n"
            "        power = power * 2;\n"
            "    }\n"
            "    print(sum, power);\n"
            "    return 0;\n"
            "}\n"
        ),
        expected_phase_status=_all_passed(),
        expected_execution_status="completed",
        expected_stdout="15 16\n",
        expected_exit_code=0,
    ),
    SampleProgram(
        id="break-continue",
        title="Break & Continue Control",
        description="Demonstrates skipping even numbers with continue and exiting early with break.",
        category="valid",
        is_valid=True,
        difficulty="intermediate",
        source=(
            "int main() {\n"
            "    for (int i = 1; i <= 10; i = i + 1) {\n"
            "        if (i % 2 == 0) {\n"
            "            continue;\n"
            "        }\n"
            "        if (i > 6) {\n"
            "            break;\n"
            "        }\n"
            "        print(i);\n"
            "    }\n"
            "    return 0;\n"
            "}\n"
        ),
        expected_phase_status=_all_passed(),
        expected_execution_status="completed",
        expected_stdout="1\n3\n5\n",
        expected_exit_code=0,
    ),
    SampleProgram(
        id="functions",
        title="Functions & Multiple Parameters",
        description="Defines value-returning and void helper functions with typed parameters.",
        category="valid",
        is_valid=True,
        difficulty="beginner",
        source=(
            "int rectArea(int width, int height) {\n"
            "    return width * height;\n"
            "}\n"
            "\n"
            "void report(string label, int value) {\n"
            "    print(label, value);\n"
            "}\n"
            "\n"
            "int main() {\n"
            "    int area = rectArea(6, 4);\n"
            '    report("Area =", area);\n'
            "    return 0;\n"
            "}\n"
        ),
        expected_phase_status=_all_passed(),
        expected_execution_status="completed",
        expected_stdout="Area = 24\n",
        expected_exit_code=0,
    ),
    SampleProgram(
        id="recursion",
        title="Recursive Factorial",
        description="Computes 5! recursively, exercising LensVM call frames and stack restoration.",
        category="valid",
        is_valid=True,
        difficulty="intermediate",
        source=(
            "int factorial(int n) {\n"
            "    if (n <= 1) {\n"
            "        return 1;\n"
            "    }\n"
            "    return n * factorial(n - 1);\n"
            "}\n"
            "\n"
            "int main() {\n"
            "    int ans = factorial(5);\n"
            '    print("5! =", ans);\n'
            "    return ans;\n"
            "}\n"
        ),
        expected_phase_status=_all_passed(),
        expected_execution_status="completed",
        expected_stdout="5! = 120\n",
        expected_exit_code=120,
    ),
    SampleProgram(
        id="fibonacci",
        title="Recursive Fibonacci",
        description="Tree-recursive Fibonacci with local frame variables preserved across nested calls.",
        category="valid",
        is_valid=True,
        difficulty="intermediate",
        source=(
            "int fib(int n) {\n"
            "    if (n <= 1) {\n"
            "        return n;\n"
            "    }\n"
            "    int left = fib(n - 1);\n"
            "    int right = fib(n - 2);\n"
            "    return left + right;\n"
            "}\n"
            "\n"
            "int main() {\n"
            "    int res = fib(7);\n"
            '    print("fib(7) =", res);\n'
            "    return 0;\n"
            "}\n"
        ),
        expected_phase_status=_all_passed(),
        expected_execution_status="completed",
        expected_stdout="fib(7) = 13\n",
        expected_exit_code=0,
    ),
    SampleProgram(
        id="type-conversion",
        title="Int-to-Float Widening",
        description="Shows explicit INT_TO_FLOAT (I2F) widening across initialization, arithmetic, calls, and returns.",
        category="valid",
        is_valid=True,
        difficulty="intermediate",
        source=(
            "float halfPlus(float x) {\n"
            "    return x / 2 + 1.5;\n"
            "}\n"
            "\n"
            "int main() {\n"
            "    float initWidened = 5;\n"
            "    float callWidened = halfPlus(10);\n"
            "    print(initWidened, callWidened);\n"
            "    return 0;\n"
            "}\n"
        ),
        expected_phase_status=_all_passed(),
        expected_execution_status="completed",
        expected_stdout="5.0 6.5\n",
        expected_exit_code=0,
    ),
    SampleProgram(
        id="global-variables",
        title="Global Initialization & Mutation",
        description="Initializes global constants and mutable globals before main(), then mutates shared state.",
        category="valid",
        is_valid=True,
        difficulty="intermediate",
        source=(
            "const int STEP = 5;\n"
            "int counter = 10;\n"
            "\n"
            "void incrementTwice() {\n"
            "    counter = counter + STEP;\n"
            "    counter = counter + STEP;\n"
            "}\n"
            "\n"
            "int main() {\n"
            "    incrementTwice();\n"
            '    print("counter =", counter);\n'
            "    return counter;\n"
            "}\n"
        ),
        expected_phase_status=_all_passed(),
        expected_execution_status="completed",
        expected_stdout="counter = 20\n",
        expected_exit_code=20,
    ),
    SampleProgram(
        id="short-circuit",
        title="Short-Circuit Logical Operators",
        description="Proves && and || skip evaluating the right-hand operand, avoiding division by zero.",
        category="valid",
        is_valid=True,
        difficulty="intermediate",
        source=(
            "int main() {\n"
            "    int x = 0;\n"
            "    bool safeAnd = (x != 0) && (10 / x > 1);\n"
            "    bool safeOr = (x == 0) || (10 / x > 1);\n"
            '    print("safeAnd =", safeAnd, "safeOr =", safeOr);\n'
            "    return 0;\n"
            "}\n"
        ),
        expected_phase_status=_all_passed(),
        expected_execution_status="completed",
        expected_stdout="safeAnd = false safeOr = true\n",
        expected_exit_code=0,
    ),
    SampleProgram(
        id="nested-expressions",
        title="Nested Expressions & Logic",
        description="Combines arithmetic, relational, equality, unary, and boolean operators in nested expressions.",
        category="valid",
        is_valid=True,
        difficulty="intermediate",
        source=(
            "int calc(int a, int b) {\n"
            "    return (a + b) * 2 - (a % b);\n"
            "}\n"
            "\n"
            "int main() {\n"
            "    int val = calc(7, 3) + calc(4, 3);\n"
            "    bool check = !(val < 20) && (val == 32 || false);\n"
            "    print(val, check);\n"
            "    return 0;\n"
            "}\n"
        ),
        expected_phase_status=_all_passed(),
        expected_execution_status="completed",
        expected_stdout="32 true\n",
        expected_exit_code=0,
    ),
    SampleProgram(
        id="scope-shadowing",
        title="Nested Scopes & Shadowing",
        description="Demonstrates block-level variable shadowing with distinct symbol IDs and isolated slots.",
        category="valid",
        is_valid=True,
        difficulty="advanced",
        source=(
            "int main() {\n"
            "    int x = 100;\n"
            "    {\n"
            "        float x = 2.5;\n"
            "        {\n"
            "            int x = 7;\n"
            "            print(x);\n"
            "        }\n"
            "        print(x);\n"
            "    }\n"
            "    print(x);\n"
            "    return 0;\n"
            "}\n"
        ),
        expected_phase_status=_all_passed(),
        expected_execution_status="completed",
        expected_stdout="7\n2.5\n100\n",
        expected_exit_code=0,
    ),
    SampleProgram(
        id="integrated-demo",
        title="Six-Phase Integrated Showcase",
        description="Combines constants, dead code, recursion, loops, widening, and formatted output across all 6 phases.",
        category="valid",
        is_valid=True,
        difficulty="advanced",
        source=(
            "const int BASE = 2 + 3;\n"
            "\n"
            "int factorial(int n) {\n"
            "    if (n <= 1) {\n"
            "        return 1;\n"
            "    }\n"
            "    return n * factorial(n - 1);\n"
            "}\n"
            "\n"
            "int main() {\n"
            "    int x = BASE * 2;\n"
            "    int unused = 999;\n"
            "    int sum = 0;\n"
            "    for (int i = 1; i <= BASE; i = i + 1) {\n"
            "        if (i == 3) {\n"
            "            continue;\n"
            "        }\n"
            "        sum = sum + i;\n"
            "    }\n"
            "    int fact = factorial(BASE);\n"
            "    float halfFact = fact / 2.0;\n"
            '    print("x =", x, "sum =", sum, "5! =", fact, "half =", halfFact);\n'
            "    return 0;\n"
            "}\n"
        ),
        expected_phase_status=_all_passed(),
        expected_execution_status="completed",
        expected_stdout="x = 10 sum = 12 5! = 120 half = 60.0\n",
        expected_exit_code=0,
    ),
    # ------------------------------------------------------------------
    # Invalid & Error-Detection Samples (10)
    # ------------------------------------------------------------------
    SampleProgram(
        id="lexical-invalid",
        title="Lexical Error: Illegal Character",
        description="Triggers Phase 1 (LEX001) on '@' and skips Phases 2–6 and VM execution.",
        category="lexical_error",
        is_valid=False,
        difficulty="beginner",
        source=(
            "int main() {\n"
            "    int x = 10 @ 2;\n"
            "    return 0;\n"
            "}\n"
        ),
        expected_phase_status=_fail_at(PhaseName.LEXICAL),
        expected_failed_phase=PhaseName.LEXICAL,
        expected_error_code="LEX001",
        expected_execution_status="skipped",
    ),
    SampleProgram(
        id="syntax-missing-semicolon",
        title="Syntax Error: Missing Semicolon",
        description="Passes Lexical Analysis, fails Phase 2 (SYN001), and skips Phases 3–6.",
        category="syntax_error",
        is_valid=False,
        difficulty="beginner",
        source=(
            "int main() {\n"
            "    int x = 10\n"
            "    return 0;\n"
            "}\n"
        ),
        expected_phase_status=_fail_at(PhaseName.SYNTAX),
        expected_failed_phase=PhaseName.SYNTAX,
        expected_error_code="SYN001",
        expected_execution_status="skipped",
    ),
    SampleProgram(
        id="syntax-unclosed-brace",
        title="Syntax Error: Unclosed Block Brace",
        description="Passes Lexical Analysis and fails Phase 2 (SYN003) at EOF due to missing '}'.",
        category="syntax_error",
        is_valid=False,
        difficulty="beginner",
        source=(
            "int main() {\n"
            "    int x = 42;\n"
            "    print(x);\n"
        ),
        expected_phase_status=_fail_at(PhaseName.SYNTAX),
        expected_failed_phase=PhaseName.SYNTAX,
        expected_error_code="SYN003",
        expected_execution_status="skipped",
    ),
    SampleProgram(
        id="semantic-undeclared",
        title="Semantic Error: Undeclared Variable",
        description="Passes Lexical and Syntax Analysis, fails Phase 3 (SEM002), and skips Phases 4–6.",
        category="semantic_error",
        is_valid=False,
        difficulty="beginner",
        source=(
            "int main() {\n"
            "    int x = unknownValue + 1;\n"
            "    return x;\n"
            "}\n"
        ),
        expected_phase_status=_fail_at(PhaseName.SEMANTIC),
        expected_failed_phase=PhaseName.SEMANTIC,
        expected_error_code="SEM002",
        expected_execution_status="skipped",
    ),
    SampleProgram(
        id="semantic-type-mismatch",
        title="Semantic Error: Type Mismatch",
        description="Attempts to initialize an int variable with a string literal, failing Phase 3 (SEM003).",
        category="semantic_error",
        is_valid=False,
        difficulty="beginner",
        source=(
            "int main() {\n"
            '    int count = "hello";\n'
            "    return 0;\n"
            "}\n"
        ),
        expected_phase_status=_fail_at(PhaseName.SEMANTIC),
        expected_failed_phase=PhaseName.SEMANTIC,
        expected_error_code="SEM003",
        expected_execution_status="skipped",
    ),
    SampleProgram(
        id="semantic-const-reassignment",
        title="Semantic Error: Constant Reassignment",
        description="Attempts to reassign a const variable, triggering Phase 3 (SEM004).",
        category="semantic_error",
        is_valid=False,
        difficulty="intermediate",
        source=(
            "int main() {\n"
            "    const int MAX = 10;\n"
            "    MAX = 20;\n"
            "    return MAX;\n"
            "}\n"
        ),
        expected_phase_status=_fail_at(PhaseName.SEMANTIC),
        expected_failed_phase=PhaseName.SEMANTIC,
        expected_error_code="SEM004",
        expected_execution_status="skipped",
    ),
    SampleProgram(
        id="semantic-invalid-call",
        title="Semantic Error: Invalid Function Call",
        description="Calls a 2-parameter function with only 1 argument, failing Phase 3 (SEM006).",
        category="semantic_error",
        is_valid=False,
        difficulty="intermediate",
        source=(
            "int add(int a, int b) {\n"
            "    return a + b;\n"
            "}\n"
            "\n"
            "int main() {\n"
            "    int result = add(10);\n"
            "    return result;\n"
            "}\n"
        ),
        expected_phase_status=_fail_at(PhaseName.SEMANTIC),
        expected_failed_phase=PhaseName.SEMANTIC,
        expected_error_code="SEM006",
        expected_execution_status="skipped",
    ),
    SampleProgram(
        id="runtime-division-zero",
        title="Runtime Trap: Division by Zero",
        description="Passes all 6 compilation phases, then traps cleanly in LensVM (RUN001) on dynamic 0 divisor.",
        category="runtime_error",
        is_valid=False,
        difficulty="intermediate",
        source=(
            "int zero() {\n"
            "    return 0;\n"
            "}\n"
            "\n"
            "int main() {\n"
            "    int d = zero();\n"
            "    print(10 / d);\n"
            "    return 0;\n"
            "}\n"
        ),
        expected_phase_status=_all_passed(),
        expected_failed_phase=None,
        expected_error_code="RUN001",
        expected_execution_status="runtime_error",
    ),
    SampleProgram(
        id="runtime-overflow",
        title="Runtime Trap: Signed 64-bit Overflow",
        description="Passes all 6 phases, then traps cleanly in LensVM (RUN004) when exceeding INT64_MAX.",
        category="runtime_error",
        is_valid=False,
        difficulty="advanced",
        source=(
            "int one() {\n"
            "    return 1;\n"
            "}\n"
            "\n"
            "int main() {\n"
            "    int maxInt = 9223372036854775807;\n"
            "    int overflowed = maxInt + one();\n"
            "    print(overflowed);\n"
            "    return 0;\n"
            "}\n"
        ),
        expected_phase_status=_all_passed(),
        expected_failed_phase=None,
        expected_error_code="RUN004",
        expected_execution_status="runtime_error",
    ),
    SampleProgram(
        id="runtime-infinite-loop",
        title="Runtime Trap: Step Limit (Infinite Loop)",
        description="Passes all 6 phases and demonstrates LensVM deterministic termination (RUN002) on an infinite loop.",
        category="runtime_error",
        is_valid=False,
        difficulty="beginner",
        source=(
            "int main() {\n"
            "    int count = 0;\n"
            "    while (true) {\n"
            "        count = count + 1;\n"
            "    }\n"
            "    return count;\n"
            "}\n"
        ),
        expected_phase_status=_all_passed(),
        expected_failed_phase=None,
        expected_error_code="RUN002",
        expected_execution_status="runtime_error",
    ),
)

_SAMPLE_INDEX: dict[str, SampleProgram] = {sample.id: sample for sample in CURATED_SAMPLES}


def get_all_samples(
    *,
    category: SampleCategory | None = None,
    difficulty: SampleDifficulty | None = None,
    valid: bool | None = None,
) -> list[SampleProgram]:
    """Return curated samples optionally filtered by category, difficulty, or validity."""
    items = list(CURATED_SAMPLES)
    if category is not None:
        items = [s for s in items if s.category == category]
    if difficulty is not None:
        items = [s for s in items if s.difficulty == difficulty]
    if valid is not None:
        items = [s for s in items if s.is_valid is valid]
    return items


def get_sample_by_id(sample_id: str) -> SampleProgram | None:
    """Look up a single sample by its stable ID, or return None."""
    return _SAMPLE_INDEX.get(sample_id)


def get_samples_by_category(category: SampleCategory) -> list[SampleProgram]:
    """Return all samples belonging to `category`."""
    return [s for s in CURATED_SAMPLES if s.category == category]
