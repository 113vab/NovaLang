# NovaLang — Six-Phase Visual Compiler & Error Detection System

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5.7-3178C6?logo=typescript&logoColor=white)
![Monaco Editor](https://img.shields.io/badge/Monaco%20Editor-LensC-007ACC)
![Tailwind CSS](https://img.shields.io/badge/Tailwind%20CSS-3.4-06B6D4?logo=tailwindcss&logoColor=white)
![Backend Tests](https://img.shields.io/badge/pytest-139%20collected-22C55E)
![Test Lab](https://img.shields.io/badge/Test%20Lab-63%20checks%20(7%20suites)-0EA5E9)

**NovaLang** is a full-stack compiler engineering platform and interactive web IDE built from scratch. It compiles **`LensC`** (a statically typed, C-style educational imperative language) cleanly through all **six classical compiler phases**, emits register-based **`LensASM`** target code, executes programs inside a **deterministic, sandboxed virtual machine (`LensVM`)**, and visualizes intermediate artifacts, diagnostics, optimization diffs, and phase-by-phase verification suites directly in the browser.

![NovaLang IDE compiling Hello World](docs/screenshots/01-ide-hello-world.png)

---

## Why NovaLang? (Engineering Highlights)

- **Built From Scratch in Python**: Zero parser generators (`PLY`, `ANTLR`) and zero Python `eval`/`exec` delegation. Every component—lexer, recursive-descent parser, scoped symbol table, TAC IR generator, fixed-point optimizer, `LensASM` code generator, and `LensVM`—is explicitly implemented and inspectable in [`backend/compiler/`](backend/compiler/).
- **Fail-Stop Phase Gating**: When Phase $k$ detects an error, compilation halts cleanly at Phase $k$ and marks downstream Phases $k+1 \dots 6$ and `LensVM` execution as `skipped`, ensuring errors never cascade into misleading downstream artifacts.
- **Span-Aware, Actionable Diagnostics**: Every lexical (`LEXxxx`), syntax (`SYNxxx`), semantic (`SEMxxx`), or runtime (`RUNxxx`) failure attaches exact 1-based `(line, column)` to `(end_line, end_column)` source spans, code snippets, educational explanations, and suggested fixes synchronized directly with inline Monaco Editor squiggly markers.
- **Compiler Robustness & Hardening**: Enforces parser nesting depth limits (`SYN009`) to prevent `RecursionError` crashes on deeply nested blocks/parentheses, rejects oversized signed 64-bit integer literals (`LEX003`/`LEX004`) and non-finite floats, and uses exact 64-bit integer arithmetic during semantic constant evaluation.
- **Fixed-Point TAC Optimizer with Rewrite Provenance**: Iteratively runs Constant Folding, Constant Propagation, Dead Code Elimination, and Unreachable Code Elimination up to a fixed point while logging every `OptimizationChange` and pass history for side-by-side comparison.
- **Two Purpose-Built Browser Workspaces**:
  - **IDE Workspace**: Code-first dark Monaco IDE with 25 curated samples, **Execution Console**, **Diagnostics**, and an **on-demand collapsible Compilation Details (`PhaseInspector`)** drawer.
  - **Compiler Test Lab**: Dedicated interactive test runner executing **63 live compiler/VM checks across 7 phase-aligned suites**, with suite/status/category/search filters, cancellation, assertion diffs, and one-click **Open in IDE**.

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Compiler Engine (`LensC` / `LensASM` / `LensVM`)** | Python 3.11+ (tested on Python 3.14), hand-written recursive-descent compiler & in-memory register VM |
| **Backend REST API** | FastAPI (`>=0.115.0`), Pydantic v2 (`>=2.10.0`), Uvicorn (`>=0.34.0`) |
| **Frontend IDE & Test Lab** | React 18 (`react ^18.3.1`), TypeScript (`^5.7.3`), Vite (`^6.0.11`), Tailwind CSS (`^3.4.17`), Lucide Icons |
| **Code Editor** | Monaco Editor (`monaco-editor ^0.52.2`, `@monaco-editor/react ^4.7.0`) with custom `LensC` Monarch syntax highlighting & diagnostic markers |
| **Automated Verification** | `pytest` (`139` collected backend unit, safety, equivalence & API tests) + built-in **Test Lab** (`63` live checks across `7` suites) |

---

## Six-Phase Compiler Architecture

```mermaid
flowchart LR
    SRC["LensC Source"] --> P1["1. Lexical Analysis\n(Tokens + Spans)"]
    P1 --> P2["2. Syntax Analysis\n(AST + Depth Bounds)"]
    P2 --> P3["3. Semantic Analysis\n(Scopes + Types + Const Eval)"]
    P3 --> P4["4. IR Generation\n(Typed TAC Quadruples)"]
    P4 --> P5["5. Code Optimization\n(Fixed-Point TAC Passes)"]
    P5 --> P6["6. Target Codegen\n(LensASM + Frame Slots)"]
    P6 --> VM["LensVM Sandbox\n(stdout + exit_code / RUNxxx)"]
```

| Phase | Implementation | Input | Structured Output | Failure Behavior |
| :--- | :--- | :--- | :--- | :--- |
| **1. Lexical Analysis** | `backend/compiler/lexer.py` | Raw `LensC` source | `Token` stream + `SourceSpan`s (`LEXxxx` checks) | Halts at Phase 1; skips 2–6 & VM |
| **2. Syntax Analysis** | `backend/compiler/parser.py` + `ast_nodes.py` | `Token` stream | Typed `AST` (`ASTNode` hierarchy) + node count | Halts at Phase 2; skips 3–6 & VM |
| **3. Semantic Analysis** | `backend/compiler/semantic.py` + `symbol_table.py` | `AST` | Scoped `SymbolTable` + type-annotated `AST` | Halts at Phase 3; skips 4–6 & VM |
| **4. Intermediate Code Gen** | `backend/compiler/ir_generator.py` | Type-annotated `AST` | Unoptimized `TACInstruction` stream | Halts at Phase 4; skips 5–6 & VM |
| **5. Code Optimization** | `backend/compiler/optimizer.py` | Original TAC | Optimized TAC + `OptimizationChange` & pass logs | Halts at Phase 5; skips 6 & VM |
| **6. Target Codegen** | `backend/compiler/codegen.py` | Optimized TAC | `LensASM` instructions + `FunctionMetadata` table | Halts at Phase 6; skips VM |
| **Runtime Execution** | `backend/compiler/vm.py` | `LensASM` program | `stdout`, `exit_code`, `steps_executed`, or `RUNxxx` trap | Controlled `LensVM` trap |

The full compilation pipeline is orchestrated by `CompilerPipeline` in [`backend/compiler/pipeline.py`](backend/compiler/pipeline.py).

### Fixed-Point TAC Optimization (`backend/compiler/optimizer.py`)

When `optimization_enabled` is enabled in the IDE or API request, the optimizer iteratively runs four structured TAC passes until convergence (bounded fixed point), preserving observable runtime semantics:

1. **Constant Folding**: Evaluates compile-time constant arithmetic, relational, logical, unary, and `INT_TO_FLOAT` instructions (preserving C-style truncation toward zero for integer division, signed 64-bit integer bounds, and never folding division/modulo by zero).
2. **Constant Propagation**: Propagates known constant values across linear basic segments while safely invalidating bindings at labels, reassignments, global mutations, and calls.
3. **Dead Code Elimination (DCE)**: Removes side-effect-free assignments and temporaries whose values are never read downstream.
4. **Unreachable Code Elimination (UCE)**: Analyzes control-flow edges (`LABEL`, `JMP`/`GOTO`, conditional jumps, `RETURN`) to strip unreachable instructions and dead labels while preserving active jump targets and side effects.

![NovaLang Optimized TAC side-by-side comparison](docs/screenshots/02-optimized-tac-diff.png)

### Symbol-ID Frame Slot Isolation & `LensASM` Code Generation (`backend/compiler/codegen.py`)

Rather than indexing variables solely by source identifier name, `LensASM` generation binds every storage location using unique scoped slot keys emitted from semantic symbol identities:

- `GLOBAL:<symbol>` — top-level mutable globals initialized cleanly in a startup bootstrap prologue executed before invoking `main()`.
- `PARAM:<symbol>` — ordered function parameters pushed and popped per call frame.
- `LOCAL:<symbol>` & `TEMP:<name>` — frame-isolated locals and IR temporaries.

This guarantees shadowed block variables across nested scopes never overwrite outer bindings, and recursive call frames keep local state isolated across registers `R0`, `R1`, `R2`, and `RET`.

### `LensVM` Safety & Runtime Diagnostics (`backend/compiler/vm.py`)

`LensVM` executes compiled `LensASM` strictly in memory with **no host OS, filesystem, network, subprocess, or `eval`/`exec` access**, enforcing deterministic runtime guards:

- **Execution Step Limit**: Default `10,000` steps (API configurable `1..50,000`) $\rightarrow$ `RUN002` (prevents infinite loops).
- **Call Stack Depth Guard**: `max_call_depth = 64` $\rightarrow$ `RUN003` (traps unbounded recursion cleanly).
- **Memory & String Bounds**: Default `1,024` active memory slots (API configurable `1..100,000`) + `max_string_length = 65,536` $\rightarrow$ `RUN007`.
- **Arithmetic & Structural Safety**: Division/modulo by zero (`RUN001`), signed 64-bit integer overflow (`RUN004`), non-finite floating-point `NaN`/`Inf` (`RUN005`), and invalid bytecode/jump/frame metadata (`RUN006`).

---

## Interactive Workspaces

### 1. Main IDE Workspace (`IDE Workspace`)

Designed to prioritize active coding, compilation, output, and debugging:

- **Monaco Editor**: Custom `LensC` Monarch syntax highlighting, cursor tracking, `Ctrl+Enter` compile shortcut, Clear/Copy controls, and inline squiggly error markers synchronized with diagnostics.
- **Sample Explorer**: Collapsible left sidebar housing **25 curated `LensC` samples** (`15` valid programs + `10` targeted lexical/syntax/semantic/runtime failure cases), filterable by search and category.
- **Execution Console & Diagnostics Dock**: Switch cleanly between VM `stdout` + `exit_code` + step count (`Execution Console`) and span-linked error cards with clickable jump-to-source (`Diagnostics`).
- **On-Demand Compilation Details (`PhaseInspector`)**: Compact collapsible drawer that keeps the editor unobstructed during normal coding and expands on demand (using the existing `compileResult` without triggering duplicate compilation) to inspect **Tokens**, **AST**, **Symbol Table**, **Original TAC**, **Optimized TAC** (with Compare Original diff & Pass History), and **LensASM**.

| Semantic Phase Gating & Inline Marker (`SEM003`) | Controlled `LensVM` Division-by-Zero Trap (`RUN001`) |
| :---: | :---: |
| ![NovaLang semantic error gating](docs/screenshots/03-semantic-error-gating.png) | ![NovaLang runtime division by zero trap](docs/screenshots/04-runtime-trap.png) |

### 2. Integrated Six-Phase Compiler Test Lab (`Test Lab`)

Accessible from the top header switcher (`IDE Workspace` | `Test Lab`), powered by [`backend/app/test_lab.py`](backend/app/test_lab.py) and [`frontend/src/components/TestLabView.tsx`](frontend/src/components/TestLabView.tsx). Runs **63 live compiler and VM checks** against the real backend engine across **7 suites**:

- **Suite A — Lexical Analysis** (`suite-lexical`, 8 checks): keyword/identifier boundaries, escapes, comments, numeric overflow (`LEX003`/`LEX004`), non-finite float rejection, invalid characters (`LEX001`), unterminated strings (`LEX002`).
- **Suite B — Syntax Analysis** (`suite-syntax`, 8 checks): declarations, precedence/associativity, loops/conditionals, `INT64_MIN` boundary parsing, recovery, and nesting depth bounds (`SYN009`).
- **Suite C — Semantic Analysis** (`suite-semantic`, 9 checks): lexical block scoping, shadowing, uninitialized reads, `const` immutability, exact `int64` constant folding & overflow rejection, function arity/return-path checks, loop control, and `main()` validation.
- **Suite D — Intermediate Code Generation** (`suite-ir`, 8 checks): typed TAC quadruples, `int -> float` widening, control-flow jumps, shadowed slot isolation, and short-circuit lowering.
- **Suite E — Code Optimization** (`suite-optimization`, 7 checks): constant folding (`INT64_MIN`-safe), copy/constant propagation, DCE, UCE, algebraic identities, and optimization on/off equivalence.
- **Suite F — Target Codegen & LensVM** (`suite-codegen-vm`, 9 checks): `LensASM` lowering, recursive frame safety, runtime traps (`RUN001`, `RUN003`), step/memory guards, and bytecode structural checks.
- **Suite G — Cross-Phase Integration** (`suite-integration`, 14 checks): 10 full 6-phase programs verifying `stdout`, `exit_code`, and `opt=True/False` behavioral equivalence, plus 4 fail-stop phase-gating checks verifying downstream phases and `LensVM` stay skipped on errors.

Test Lab supports **Run All Tests**, **Run Selected Suite**, **Run Again**, **Stop Test Run** (aborts the active client fetch via `AbortController` and stops launching remaining suites), filtering by status/category/search text, detailed assertion inspection, and one-click **Open in IDE**.

![NovaLang Six-Phase Compiler Test Lab](docs/screenshots/05-test-lab.png)

---

## `LensC` Language Overview

`LensC` is formally specified in [`docs/LANGUAGE_SPECIFICATION.md`](docs/LANGUAGE_SPECIFICATION.md):

- **Primitive Types**: `int` (signed 64-bit), `float` (IEEE-754 double), `bool`, `char`, `string`, and `void` (function return type).
- **Declarations & Constants**: Mutable declarations (`int count = 0;`) and compile-time constants (`const float PI = 3.14;`).
- **Operators & Precedence**: Logical (`!`, `&&`, `||` with guaranteed short-circuit evaluation), relational/equality (`<`, `<=`, `>`, `>=`, `==`, `!=`), arithmetic (`+`, `-`, `*`, `/`, `%`, unary `+`, `-`), and automatic safe `int -> float` widening.
- **Control Flow & Functions**: `if` / `else if` / `else`, `while`, C-style `for`, `break`, `continue`, typed functions with recursion, nested lexical block scoping with shadowing isolation, `return`, and variadic `print(...)`.

---

## REST API Reference (7 Endpoints)

Full schemas, sample catalogs, and error contracts are documented in [`docs/API_DOCUMENTATION.md`](docs/API_DOCUMENTATION.md).

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Backend readiness check (`status`, `engine: "NovaLang"`, `language: "LensC"`, `version`) |
| `GET` | `/api/samples` | List curated `LensC` samples with optional `category`, `difficulty`, and `valid` query filters |
| `GET` | `/api/samples/{sample_id}` | Fetch source code and expected phase metadata for one curated sample (`404` if missing) |
| `POST` | `/api/samples/{sample_id}/run` | Compile and optionally execute a curated sample through `CompilerPipeline` |
| `POST` | `/api/compile` | Compile arbitrary `LensC` source through all 6 phases with configurable optimization & `LensVM` limits |
| `GET` | `/api/test-lab/suites` | Retrieve metadata for all 7 Test Lab suites and 63 checks without executing them |
| `POST` | `/api/test-lab/run` | Execute all Test Lab suites or targeted `suite_ids` / `test_ids` (`404` on unknown targets) |

When running locally, interactive Swagger / OpenAPI docs are available at `http://127.0.0.1:8000/docs`.

---

## Local Setup & Running

### Prerequisites

- **Python** `3.11+`
- **Node.js** `18+` & **npm** (verified on Node `v22.22.3` and npm `11.6.1`)
- **Git**

### 1. Clone the Repository

```bash
git clone https://github.com/113vab/NovaLang.git
cd NovaLang
```

### 2. Start the Backend (`FastAPI` + Compiler Engine)

**Windows (PowerShell):**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

**macOS / Linux (`bash` / `zsh`):**

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Verify readiness at `http://127.0.0.1:8000/api/health`.

### 3. Start the Frontend (`React` + `Vite` + `Monaco`)

In a second terminal from the repository root:

```bash
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173` in your browser. Vite proxies `/api/*` requests to `http://127.0.0.1:8000` (configured in [`frontend/vite.config.ts`](frontend/vite.config.ts)).

---

## Testing & Build Verification

NovaLang maintains **two distinct, complementary verification layers**:

1. **Automated Backend Test Suite (`139` collected `pytest` tests)** in [`backend/tests/`](backend/tests/) — unit, safety, optimization-equivalence, diagnostic, pipeline phase-gating, sample contract (all 25 samples), and Test Lab API tests.
2. **Interactive Six-Phase Test Lab (`63` live checks across `7` suites)** in [`backend/app/test_lab.py`](backend/app/test_lab.py) — exposed directly in the web UI and via `POST /api/test-lab/run` for end-to-end phase and runtime inspection.

### Run Backend Tests (`pytest`)

```powershell
# From repository root (Windows PowerShell)
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

```bash
# macOS / Linux (with .venv activated)
cd backend
python -m pytest -v
```

### Build Frontend Type Check & Production Bundle

```bash
cd frontend
npm run build
```

Runs `tsc -b && vite build` across the React + TypeScript + Monaco IDE bundle (`frontend/dist/`).

---

## Project Directory Structure

Representative layout highlighting core modules, documentation, and UI components (grouped directories such as `backend/tests/` and `frontend/src/components/panels/` are summarized rather than listing every individual file):

```text
NovaLang/
├── .gitignore
├── README.md
├── docs/
│   ├── API_DOCUMENTATION.md          # Detailed REST schemas, errors & 25 sample specs
│   ├── COMPILER_ARCHITECTURE.md      # Engine internals, passes, LensASM & LensVM design
│   ├── IMPLEMENTATION_ROADMAP.md     # Development milestones & verification plan
│   ├── LANGUAGE_SPECIFICATION.md     # LensC lexical, grammar & semantic specification
│   └── screenshots/                  # Verified UI captures (01..05 PNGs)
├── backend/
│   ├── pyproject.toml                # Python package metadata & pytest config
│   ├── requirements.txt              # Backend dependencies
│   ├── app/
│   │   ├── main.py                   # FastAPI application (7 REST endpoints)
│   │   ├── schemas.py                # Pydantic v2 DTO models
│   │   ├── samples.py                # 25 curated valid & invalid LensC programs
│   │   └── test_lab.py               # 7-suite / 63-check automated Test Lab engine
│   ├── compiler/
│   │   ├── ast_nodes.py              # Typed AST node definitions
│   │   ├── lexer.py                  # Phase 1: Lexical Analyzer
│   │   ├── parser.py                 # Phase 2: Recursive-Descent Parser + SYN009 limits
│   │   ├── symbol_table.py           # Hierarchical scoped Symbol Table
│   │   ├── semantic.py               # Phase 3: Semantic Analyzer & Const Evaluator
│   │   ├── ir_generator.py           # Phase 4: Three-Address Code (TAC) Generator
│   │   ├── optimizer.py              # Phase 5: Fixed-Point TAC Optimizer
│   │   ├── codegen.py                # Phase 6: LensASM Target Code Generator
│   │   ├── vm.py                     # Sandboxed in-memory LensVM engine
│   │   ├── diagnostics.py            # SourceSpan, PhaseName & structured diagnostics
│   │   └── pipeline.py               # Six-phase CompilerPipeline orchestrator
│   └── tests/                        # Backend pytest suite (139 collected tests)
└── frontend/
    ├── index.html
    ├── package.json
    ├── package-lock.json
    ├── postcss.config.js
    ├── tailwind.config.js
    ├── tsconfig.json / tsconfig.app.json / tsconfig.node.json
    ├── vite.config.ts                # Dev server (:5173) & /api proxy (:8000)
    └── src/
        ├── App.tsx                   # IDE layout, workspace switcher & Compilation Details
        ├── index.css                 # Dark IDE styling and scrollbars
        ├── main.tsx
        ├── api/client.ts             # Typed Fetch API client
        ├── types/compiler.ts         # Strict TypeScript DTO definitions
        ├── monaco/lenscLanguage.ts   # LensC Monarch tokenizer, theme & inline markers
        └── components/
            ├── HeaderBar.tsx         # Navigation (IDE Workspace | Test Lab) & controls
            ├── SampleExplorer.tsx    # Filterable 25-sample sidebar
            ├── CodeEditorPane.tsx    # Monaco Editor + Ctrl+Enter + marker syncing
            ├── PhaseInspector.tsx    # On-demand 6-tab phase artifact inspector
            ├── PipelineBar.tsx       # Preserved phase tab key definitions
            ├── BottomDock.tsx        # Diagnostics & Execution Console dock
            ├── TestLabView.tsx       # Interactive 7-suite / 63-check Test Lab UI
            └── panels/               # Tokens, AST, Symbol Table, TAC, Diff/History, LensASM
```

---

## Documentation Index

- **[Language Specification (`docs/LANGUAGE_SPECIFICATION.md`)](docs/LANGUAGE_SPECIFICATION.md)** — Lexical rules, primitive types, precedence, EBNF grammar, and static semantics of `LensC`.
- **[Compiler Architecture (`docs/COMPILER_ARCHITECTURE.md`)](docs/COMPILER_ARCHITECTURE.md)** — Six-phase data structures, fixed-point passes, `LensASM`/`LensVM` execution model, and frontend architecture.
- **[API Documentation (`docs/API_DOCUMENTATION.md`)](docs/API_DOCUMENTATION.md)** — Detailed request/response contracts, error shapes, limits, and full curated sample list.
- **[Implementation Roadmap (`docs/IMPLEMENTATION_ROADMAP.md`)](docs/IMPLEMENTATION_ROADMAP.md)** — Engineering milestones and phase-level verification history.
