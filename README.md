# NovaLang — Six-Phase Visual Compiler and Error Detection System

**NovaLang** is an interactive compiler engineering platform and educational IDE built from scratch to execute all **six classical phases of compiler design**, pinpoint **exact compilation error phases and source spans**, inspect every intermediate artifact, and run compiled programs inside a **deterministic, sandboxed virtual machine (`LensVM`)**.

---

## Key Highlights

- **Authentic Six-Phase Engine (`backend/compiler/`)**: Zero mocked compiler results and zero parser generators (`PLY`/`ANTLR`). Every phase produces real, inspectable structured artifacts serialized directly to the UI.
- **Fail-Stop Phase Gating**: When Phase $k$ detects an error, compilation halts cleanly at Phase $k$ and explicitly marks Phases $k+1 \dots 6$ and VM execution as `skipped`.
- **Actionable Span-Aware Diagnostics**: Every lexical, syntactic, semantic, or runtime trap carries a `PhaseName`, 1-based `(line, column)` to `(end_line, end_column)` span, error code (`LEXxxx`, `SYNxxx`, `SEMxxx`, `RUNxxx`), source snippet, educational explanation, and suggested fix.
- **Full-Visibility IDE (`frontend/`)**: Dark-themed React + TypeScript + Monaco IDE featuring custom `LensC` syntax highlighting, inline Monaco squiggly markers, a collapsible 25-sample explorer, interactive 6-phase status strip, inspector tabs (Tokens, AST, Symbol Table, Original TAC, Optimized TAC + Diff/Pass History, LensASM + Function Table), and a collapsible Diagnostics & Execution Console dock.
- **Safe Educational Execution (`LensVM`)**: Executes compiled `LensASM` purely in memory with no OS, filesystem, subprocess, or `eval`/`exec` access, protected by bounded steps, call depth, memory slots, signed 64-bit integer overflow traps, NaN/Inf traps, and division-by-zero checks.

---

## Technology Stack

- **Compiler Engine**: Python 3.11+ (verified on Python 3.14) — pure original recursive-descent parser, hierarchical symbol table, TAC IR generator, fixed-point optimizer, LensASM emitter, and in-memory VM
- **Backend REST API**: FastAPI + Pydantic v2 + Uvicorn
- **Automated Testing**: `pytest` + FastAPI `TestClient` (129 unit, diagnostic, optimization-equivalence, VM safety, and API integration tests)
- **Frontend IDE**: React 18 + TypeScript (strict) + Vite + Tailwind CSS + Lucide Icons
- **Code Editor**: Monaco Editor (`@monaco-editor/react` + custom `LensC` Monarch grammar and error marker synchronization)

---

## LensC Language Overview

`LensC` is a statically typed, C-style educational imperative language specified in [docs/LANGUAGE_SPECIFICATION.md](docs/LANGUAGE_SPECIFICATION.md):

- **Primitive Types**: `int` (signed 64-bit), `float` (IEEE-754 double), `bool`, `char`, `string`, `void` (function return type)
- **Declarations & Constants**: Mutable variable declarations (`int count = 0;`) and compile-time constants (`const float PI = 3.14;`)
- **Operators & Precedence**: Logical (`!`, `&&`, `||` with short-circuit evaluation), relational (`<`, `<=`, `>`, `>=`, `==`, `!=`), arithmetic (`+`, `-`, `*`, `/`, `%`, unary `-`, `+`), and automatic safe `int` $\rightarrow$ `float` widening
- **Control Flow & Functions**: `if` / `else`, `while`, C-style `for`, `break`, `continue`, typed functions with recursion, lexical block scoping with shadowing rules, `return`, and variadic `print(...)`

---

## Six-Phase Compiler Pipeline

| Phase | Module | Input | Output / Artifact | Halts Downstream On Error? |
| :--- | :--- | :--- | :--- | :--- |
| **1. Lexical Analysis** | `backend/compiler/lexer.py` | Raw `LensC` source text | `Token` stream + `SourceSpan`s | Yes (skips Phases 2–6 + VM) |
| **2. Syntax Analysis** | `backend/compiler/parser.py` | `Token` stream | Typed `AST` (`ASTNode` hierarchy) | Yes (skips Phases 3–6 + VM) |
| **3. Semantic Analysis** | `backend/compiler/semantic.py` + `symbol_table.py` | `AST` | Scoped `SymbolTable` + type-annotated `AST` | Yes (skips Phases 4–6 + VM) |
| **4. Intermediate Code Generation** | `backend/compiler/ir_generator.py` | Type-annotated `AST` | Unoptimized `TACInstruction` stream | Yes (skips Phases 5–6 + VM) |
| **5. Code Optimization** | `backend/compiler/optimizer.py` | Unoptimized `TAC` | Optimized `TAC` + `OptimizationChange` & pass logs | Yes (skips Phase 6 + VM) |
| **6. Target Code Generation** | `backend/compiler/codegen.py` | Optimized `TAC` | `LensASM` instructions + `FunctionMetadata` table | Yes (skips VM execution) |
| **Runtime Execution** | `backend/compiler/vm.py` | `LensASM` program | `stdout`, `exit_code`, `steps_executed`, or `RUNxxx` trap | Controlled runtime trap |

### Phase 5 Optimizer Passes

When `optimization_enabled` is `true`, `optimizer.py` iteratively runs four structured TAC passes up to a fixed point while preserving observable program semantics and recording every rewrite:

1. **Constant Folding**: Evaluates compile-time constant arithmetic, comparisons, logical ops, unary operations, and `INT_TO_FLOAT` coercions (respecting C-style integer division truncation toward zero, 64-bit integer bounds, and never folding division/modulo by zero).
2. **Constant Propagation**: Propagates known constant bindings inside linear segments while conservatively invalidating across labels, reassignments, global mutations, and calls.
3. **Dead Code Elimination**: Removes side-effect-free assignments and temporaries never live/read downstream.
4. **Unreachable Code Elimination**: Builds explicit control-flow edges (`LABEL`, `JMP`/`GOTO`, conditional branches, `RETURN`) and removes unreachable instructions and labels while keeping active branch targets and side effects intact.

### Phase 6 `LensASM` & Controlled `LensVM` Limits

`codegen.py` lowers optimized TAC into register-based `LensASM` instructions over `R0`, `R1`, `R2`, and `RET` with symbol-ID-keyed global/local frame slots (`GLOBAL:...`, `PARAM:...`, `LOCAL:...`, `TEMP:...`) so shadowed variables never alias each other. Global initializers run cleanly in an initialization prologue before invoking `main()`.

`LensVM` (`backend/compiler/vm.py`) enforces strict runtime bounds:
- **Step Limit**: `default = 10,000` (API configurable `1..50,000`) $\rightarrow$ `RUN002`
- **Call Stack Depth**: `max_call_depth = 64` $\rightarrow$ `RUN003`
- **Active Memory Slots**: `default = 1,024` (API configurable `1..100,000`) + `max_string_length = 65,536` $\rightarrow$ `RUN007`
- **Arithmetic & Type Safety**: Division/modulo by zero (`RUN001`), signed 64-bit integer overflow (`RUN004`), non-finite float `NaN`/`Inf` (`RUN005`), and structural instruction validation (`RUN006`).

---

## Repository Structure

```text
compilerlens/
├── README.md
├── docs/
│   ├── LANGUAGE_SPECIFICATION.md     # LensC lexical, grammar, and semantic rules
│   ├── COMPILER_ARCHITECTURE.md      # Engine internals, API contracts, IDE architecture
│   ├── API_DOCUMENTATION.md          # Full REST endpoint reference & sample catalog
│   └── IMPLEMENTATION_ROADMAP.md     # Milestone roadmap and verification strategy
├── backend/
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py                   # FastAPI application and REST endpoints
│   │   ├── schemas.py                # Pydantic request/response DTO models
│   │   └── samples.py                # Registry of 25 curated valid & invalid LensC samples
│   ├── compiler/
│   │   ├── diagnostics.py            # SourceSpan, PhaseName, CompilerDiagnostic
│   │   ├── lexer.py                  # Phase 1: Lexical Analyzer
│   │   ├── ast_nodes.py              # Typed AST node definitions
│   │   ├── parser.py                 # Phase 2: Recursive Descent Parser
│   │   ├── symbol_table.py           # Hierarchical scoped Symbol Table
│   │   ├── semantic.py               # Phase 3: Semantic Analyzer & Type Checker
│   │   ├── ir_generator.py           # Phase 4: Three-Address Code (TAC) Generator
│   │   ├── optimizer.py              # Phase 5: Fixed-point TAC Optimizer
│   │   ├── codegen.py                # Phase 6: LensASM Target Code Generator
│   │   ├── vm.py                     # Controlled in-memory LensVM engine
│   │   └── pipeline.py               # Six-phase CompilerPipeline orchestrator
│   └── tests/                        # Comprehensive automated test suite (129 tests)
└── frontend/
    ├── package.json
    ├── vite.config.ts                # Dev server (:5173) with /api proxy -> :8000
    └── src/
        ├── App.tsx                   # Top-level IDE layout and state orchestration
        ├── index.css                 # Dark IDE styling and scrollbars
        ├── api/client.ts             # Typed Fetch client matching FastAPI schemas
        ├── types/compiler.ts         # Strict TypeScript DTO definitions
        ├── monaco/lenscLanguage.ts   # LensC Monarch tokenizer, theme & inline markers
        └── components/
            ├── HeaderBar.tsx         # Controls, Optimize/Run toggles, health status
            ├── SampleExplorer.tsx    # Collapsible filterable 25-sample sidebar
            ├── PipelineBar.tsx       # Interactive 6-phase status bar
            ├── CodeEditorPane.tsx    # Monaco editor + Ctrl+Enter + span focus
            ├── PhaseInspector.tsx    # Tabbed artifact inspector container
            ├── BottomDock.tsx        # Diagnostics & Execution Console tabs
            └── panels/               # Tokens, AST, Symbol Table, TAC, Diff/Pass History, LensASM
```

---

## Local Setup & Running

### 1. Backend (FastAPI + Compiler Engine)

```powershell
cd C:\Users\visha\compilerlens\backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -e ".[dev]"
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Verify the backend health endpoint at `http://127.0.0.1:8000/api/health` and OpenAPI docs at `http://127.0.0.1:8000/docs`.

### 2. Frontend (React + Vite + Monaco IDE)

```powershell
cd C:\Users\visha\compilerlens\frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173` (Vite automatically proxies `/api/*` requests to `http://127.0.0.1:8000`).

---

## REST API & Curated Samples

- `GET /api/health` — Backend readiness, engine metadata, and compiler version
- `GET /api/samples` — List curated samples with optional `category`, `difficulty`, and `valid` filters
- `GET /api/samples/{sample_id}` — Fetch full source and expected phase metadata for one sample
- `POST /api/samples/{sample_id}/run` — Compile and optionally execute a curated sample by ID
- `POST /api/compile` — Compile arbitrary `LensC` source through all 6 phases + optional `LensVM` execution

All **25 curated samples** (15 valid programs from `hello-world` to `integrated-demo`, plus 10 targeted error & runtime-trap samples across `lexical_error`, `syntax_error`, `semantic_error`, and `runtime_error`) are documented in [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md).

---

## Running Verification Tests

### Backend Test Suite (`pytest`)

```powershell
cd C:\Users\visha\compilerlens\backend
.\.venv\Scripts\python.exe -m pytest -v
```

### Frontend Type Check & Production Bundle

```powershell
cd C:\Users\visha\compilerlens\frontend
npm run build
```

---

## Documentation Index

- **[Language Specification (`docs/LANGUAGE_SPECIFICATION.md`)](docs/LANGUAGE_SPECIFICATION.md)** — Lexical rules, data types, precedence, EBNF grammar, and semantics of `LensC`
- **[Compiler Architecture (`docs/COMPILER_ARCHITECTURE.md`)](docs/COMPILER_ARCHITECTURE.md)** — Engine data structures, optimization passes, `LensASM`/`LensVM` design, and IDE architecture
- **[API Documentation (`docs/API_DOCUMENTATION.md`)](docs/API_DOCUMENTATION.md)** — Detailed request/response contracts, error shapes, limits, and full curated sample list
- **[Implementation Roadmap (`docs/IMPLEMENTATION_ROADMAP.md`)](docs/IMPLEMENTATION_ROADMAP.md)** — Milestones and per-phase verification plan

---

## IDE Screenshots

### 1. Dark IDE Workspace, Six-Phase Status Strip & Token Inspector (`hello-world`)
![NovaLang IDE compiling Hello World](docs/screenshots/01-ide-hello-world.png)

### 2. Phase 5 Optimized TAC Side-by-Side Comparison (`integrated-demo`)
![NovaLang Optimized TAC side-by-side comparison](docs/screenshots/02-optimized-tac-diff.png)

### 3. Fail-Stop Phase Gating & Inline Monaco Error Marker (`semantic-type-mismatch`)
![NovaLang Semantic error gating and inline diagnostic](docs/screenshots/03-semantic-error-gating.png)

### 4. All Compilation Phases Passed with Controlled LensVM Runtime Trap (`runtime-division-zero`)
![NovaLang Runtime division by zero trap in LensVM](docs/screenshots/04-runtime-trap.png)

