# NovaLang Implementation Roadmap & Testing Strategy

This document outlines the phased implementation plan and the automated verification strategy for every compiler phase, API endpoint, and frontend module.

---

## 1. Numbered Implementation Roadmap

### Milestone 1 — Project Scaffolding & Shared Core Models
**Goal**: Establish backend/frontend workspaces, Python dependencies, and shared diagnostic/span primitives.
- Initialize `backend/` (`pyproject.toml` / `requirements.txt` with `fastapi`, `uvicorn`, `pydantic`, `pytest`, `httpx`).
- Initialize `frontend/` via Vite (`react-ts`), Tailwind CSS, `@monaco-editor/react`, and `lucide-react`.
- Implement `backend/compiler/diagnostics.py` (`PhaseName`, `SourceSpan`, `CompilerDiagnostic`, snippet builder).
- **Acceptance Criterion**: `pytest` runs cleanly and Vite dev server boots with zero TypeScript errors.

### Milestone 2 — Phase 1: Lexical Analyzer (`lexer.py`)
**Goal**: Build a deterministic, character-by-character scanner with exact coordinates and lexical error recovery.
- Implement keyword table, identifier/number/char/string/comment scanning, and all operators/delimiters.
- Emit structured diagnostics (`LEX001`–`LEX006`) for illegal characters, unterminated strings/chars/comments, and malformed numeric literals.
- **Acceptance Criterion**: All valid tokens and invalid lexical edge cases produce exact 1-based line/column spans and pass Phase 1 tests.

### Milestone 3 — Phase 2: Syntax Analyzer & AST (`ast_nodes.py`, `parser.py`)
**Goal**: Implement a hand-written Recursive Descent Parser matching the LensC EBNF grammar.
- Build full AST node classes with unique `node_id` and `SourceSpan`.
- Implement panic-mode synchronization so syntax errors (`SYN001`–`SYN008`) report accurate expected-vs-found diagnostics and suggested fixes without crashing.
- **Acceptance Criterion**: Valid LensC constructs parse into accurate ASTs; malformed syntax halts compilation at Phase 2.

### Milestone 4 — Phase 3: Semantic Analyzer & Symbol Table (`symbol_table.py`, `semantic.py`)
**Goal**: Enforce static typing, lexical scoping, mutability, initialization, and control-flow invariants.
- Implement hierarchical `Scope` and `SymbolEntry` tracking.
- Implement AST visitor checks: undeclared names, duplicate declarations, type mismatches, `int -> float` widening annotation, `const` immutability, uninitialized reads, function arity/return-path checks, `break`/`continue` loop checks, `main()` validation, and compile-time division-by-zero checks.
- **Acceptance Criterion**: Symbol table accurately captures nested scopes; all semantic error categories (`SEM001`–`SEM014`) are caught at exact AST spans.

### Milestone 5 — Phase 4: Intermediate Code Generation (`ir_generator.py`)
**Goal**: Lower validated AST into Three-Address Code (TAC) quadruples.
- Implement temporary (`t0`, `t1`, ...) and label (`L0`, `L1`, ...) allocators.
- Lower expressions (including short-circuit or eager boolean evaluation and `INT_TO_FLOAT`), `if/else`, `while`, `for`, `break`/`continue`, function definitions, recursive `CALL`, `RETURN`, and `PRINT`.
- **Acceptance Criterion**: Every valid AST lowers cleanly to deterministic TAC instructions mapped to source lines.

### Milestone 6 — Phase 5: Code Optimization (`optimizer.py`)
**Goal**: Implement genuine, semantics-preserving TAC optimizations with a transformation log.
- Implement basic-block partitioning per function.
- Implement iterative **Constant Folding**, **Constant Propagation**, **Dead Code Elimination**, and **Unreachable Code Elimination**.
- Record structured `OptimizationChange` entries (`before`, `after`, `technique`, `reason`).
- **Acceptance Criterion**: Optimization reduces instruction counts on constant/dead-code programs while producing **identical** VM execution output to unoptimized TAC.

### Milestone 7 — Phase 6 & Execution Engine (`codegen.py`, `vm.py`, `pipeline.py`)
**Goal**: Generate `LensASM` target instructions and run them safely inside `LensVM`.
- Implement register/frame lowering from optimized TAC to `LensASM` (`TargetInstruction`).
- Implement `LensVM` with step limits, call-depth limits, and runtime division-by-zero trapping.
- Wire all six phases + VM into `CompilerPipeline` with strict upstream error gating.
- **Acceptance Criterion**: End-to-end compilation + VM execution runs factorial, loops, arithmetic, and runtime-trap samples deterministically.

### Milestone 8 — FastAPI Service & Sample Programs (`app/main.py`, `app/schemas.py`, `app/samples.py`)
**Goal**: Expose typed REST endpoints and curated valid/invalid sample programs.
- Implement `GET /api/health`, `GET /api/samples`, and `POST /api/compile`.
- Add curated samples covering: valid showcase, optimization showcase, recursion, lexical error, syntax error, semantic error, and runtime trap.
- **Acceptance Criterion**: FastAPI integration tests validate full JSON schemas, error gating, and sample outcomes.

### Milestone 9 — React + Monaco Compiler IDE (`frontend/`)
**Goal**: Build the modern dark-themed compiler IDE connected to the live FastAPI backend.
- Configure Monaco Editor with custom LensC Monarch syntax rules and inline diagnostic markers.
- Build the 6-phase interactive pipeline status bar (`Passed`, `Failed`, `Skipped`).
- Build dedicated phase panels: Token Table, Interactive AST Tree, Scoped Symbol Table, TAC Viewer, Optimized TAC + Diff/Change Log Viewer, Target Code (`LensASM`) Viewer, Error Diagnostics Panel, and Execution Output Console.
- **Acceptance Criterion**: Clicking **Run Compilation** compiles live editor code via `/api/compile`, visualizes all successful phases, highlights errors in Monaco, and displays VM execution output.

---

## 2. Per-Phase Testing Strategy

Every compiler phase has dedicated automated tests under `backend/tests/`.

| Layer / Phase | Test File | Verification Strategy & Key Test Cases |
| :--- | :--- | :--- |
| **Phase 1: Lexical** | `test_lexer.py` | - **Positive**: All keywords vs. identifiers (`int` vs `integer`), `int`/`float`/`bool`/`char`/`string` literals with escapes, multi-char operators (`<=`, `==`, `!=`, `&&`, `||`), single-line & block comments.<br>- **Coordinates**: Verify exact `line`, `column`, `end_line`, `end_column` across multi-line inputs.<br>- **Negative**: Illegal characters (`@`, `$`), unterminated string, empty/multi-char literal (`''`, `'ab'`), unterminated `/* ...`, malformed floats (`1.2.3`, `12.`), trailing letters on numbers (`12abc`). |
| **Phase 2: Syntax** | `test_parser.py` | - **Positive**: Operator precedence (`1 + 2 * 3` nests `*` under `+`), unary chaining (`--x`, `!!flag`), nested `if/else if/else`, `while`, `for`, recursive calls, global consts.<br>- **Negative**: Missing `;`, missing `)` or `}`, invalid top-level statement, `else` without `if`, expression in `const` missing initializer.<br>- **Recovery**: Verify multiple syntax errors report cleanly with non-empty `explanation` and `suggestion`. |
| **Phase 3: Semantic** | `test_semantic.py` | - **Positive**: Nested block shadowing, `int -> float` widening, recursive function calls, `for`-loop scope isolation.<br>- **Negative**: All error codes `SEM001`–`SEM014`: undeclared variable, duplicate declaration in same scope, type mismatch (`int x = "hi";`, `if (1) {}`, `3.5 % 2`), reassigning `const`, reading uninitialized variable, wrong arg count/type, missing `return` in non-void function, `return` value in `void`, `break`/`continue` outside loop, missing `main()`, literal `/ 0`. |
| **Phase 4: IR (TAC)** | `test_ir_generator.py` | - Verify instruction sequences for arithmetic expressions, `INT_TO_FLOAT` insertion, `if/else` label/branch structure, `while`/`for` loop back-edges, `break`/`continue` jump targets, and `PARAM`/`CALL`/`RETURN` frames.<br>- Verify every instruction carries valid `source_line`. |
| **Phase 5: Optimizer** | `test_optimizer.py` | - **Constant Folding**: `2 + 3 * 4` folds to `14`; boolean & unary folding; `x / 0` is *not* folded.<br>- **Constant Propagation**: `a = 5; b = a + 2;` propagates `5` and folds `b = 7`.<br>- **Soundness**: Variables modified inside loops or across labels are *not* unsafely propagated.<br>- **DCE**: Unused temporaries and dead variables removed; side-effecting `CALL`/`PRINT` preserved.<br>- **Semantic Equivalence**: Compile & execute test programs with `optimization_enabled=True` vs `False` and assert identical `stdout` and `exit_code`. |
| **Phase 6: Target Codegen** | `test_codegen.py` | - Verify every TAC opcode lowers to valid `LensASM` instructions.<br>- Verify label resolution, function prologue/epilogue (`ENTER`/`LEAVE`/`RET`), register allocation, and `HALT` emission. |
| **VM & Pipeline** | `test_vm_and_pipeline.py` | - **Execution**: Factorial, Fibonacci, nested loops, `for` with `break`/`continue`, `float` arithmetic, string printing.<br>- **Safety Traps**: Division by zero (`RUN001`), infinite `while (true)` step limit (`RUN002`), infinite recursion stack limit (`RUN003`).<br>- **Phase Gating**: Confirm Phase 1 failure skips Phases 2–6; Phase 2 failure passes Phase 1 and skips Phases 3–6; Phase 3 failure passes Phases 1–2 and skips Phases 4–6. |
| **FastAPI Integration** | `test_api.py` | - Use FastAPI `TestClient` to test `GET /api/health`, `GET /api/samples`, and `POST /api/compile` across all curated valid and invalid sample programs, verifying response schema stability. |
| **Frontend Build & E2E** | `npm run build` + browser verification | - TypeScript strict typecheck (`tsc --noEmit`) and Vite production build.<br>- Live UI verification against FastAPI backend: run valid sample (all 6 phases green + output visible), run intentional error sample (pipeline stops at exact phase, Monaco markers & Diagnostics panel match). |
