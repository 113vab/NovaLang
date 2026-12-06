# NovaLang REST API Documentation

Base URL (local development): `http://127.0.0.1:8000`  
Frontend dev proxy: Vite proxies `/api/*` requests from `http://127.0.0.1:5173/api/*` to `http://127.0.0.1:8000/api/*`.

Interactive Swagger UI is automatically served by FastAPI at `http://127.0.0.1:8000/docs`.

---

## Endpoints Overview

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Backend readiness and engine metadata |
| `GET` | `/api/samples` | List curated `LensC` samples (filterable by `category`, `difficulty`, `valid`) |
| `GET` | `/api/samples/{sample_id}` | Fetch one curated sample's metadata, expected outcome, and `source` |
| `POST` | `/api/samples/{sample_id}/run` | Compile and optionally execute a curated sample directly by ID |
| `POST` | `/api/compile` | Compile arbitrary `LensC` source and inspect all 6 phases + VM output |

---

## 1. `GET /api/health`

Reports service status and engine identity.

**Example Response (`200 OK`):**

```json
{
  "status": "ok",
  "engine": "NovaLang",
  "language": "LensC",
  "version": "0.1.0"
}
```

---

## 2. `GET /api/samples`

Returns the curated `LensC` sample registry without compiling or executing any sample.

**Query Parameters (all optional):**
- `category`: `"valid" | "lexical_error" | "syntax_error" | "semantic_error" | "runtime_error"`
- `difficulty`: `"beginner" | "intermediate" | "advanced"`
- `valid`: `boolean` (`true` returns only valid executable programs; `false` returns error/trap samples)

**Response Schema (`SampleListResponse`):**

```json
{
  "total": 25,
  "samples": [
    {
      "id": "hello-world",
      "title": "Hello World",
      "description": "Minimal valid LensC program emitting a greeting.",
      "category": "valid",
      "is_valid": true,
      "difficulty": "beginner",
      "source": "int main() {\n    print(\"Hello, NovaLang!\");\n    return 0;\n}\n",
      "expected_phase_status": {
        "lexical": "passed",
        "syntax": "passed",
        "semantic": "passed",
        "ir_generation": "passed",
        "optimization": "passed",
        "target_codegen": "passed"
      },
      "expected_failed_phase": null,
      "expected_error_code": null,
      "expected_execution_status": "completed",
      "expected_stdout": "Hello, NovaLang!\n",
      "expected_exit_code": 0
    }
  ]
}
```

### Curated Sample Catalog (25 Samples)

| ID | Category | Difficulty | Purpose |
| :--- | :--- | :--- | :--- |
| `hello-world` | `valid` | `beginner` | Minimal output program |
| `arithmetic` | `valid` | `beginner` | Arithmetic operators, precedence, constant folding |
| `variables-constants` | `valid` | `beginner` | `const` & variable declarations with optimizer rewrites |
| `conditionals` | `valid` | `beginner` | `if` / `else if` / `else` and comparisons |
| `loops` | `valid` | `beginner` | `while` and C-style `for` loops |
| `break-continue` | `valid` | `intermediate` | Loop control with `break` and `continue` |
| `functions` | `valid` | `beginner` | Functions, parameters, and return values |
| `recursion` | `valid` | `intermediate` | Recursive factorial function |
| `fibonacci` | `valid` | `intermediate` | Recursive Fibonacci computation |
| `type-conversion` | `valid` | `intermediate` | Implicit `int` $\rightarrow$ `float` widening |
| `global-variables` | `valid` | `intermediate` | Global variable initialization before `main()` and mutation |
| `short-circuit` | `valid` | `intermediate` | Short-circuit `&&` and `||` evaluation |
| `nested-expressions` | `valid` | `intermediate` | Nested parenthesized arithmetic & logical expressions |
| `scope-shadowing` | `valid` | `advanced` | Nested block scopes and variable shadowing |
| `integrated-demo` | `valid` | `advanced` | Multi-feature showcase across all 6 phases + VM |
| `lexical-invalid` | `lexical_error` | `beginner` | Illegal character error (`LEX001`) in Phase 1 |
| `syntax-missing-semicolon` | `syntax_error` | `beginner` | Missing semicolon syntax error in Phase 2 |
| `syntax-unclosed-brace` | `syntax_error` | `beginner` | Unclosed block brace syntax error in Phase 2 |
| `semantic-undeclared` | `semantic_error` | `beginner` | Undeclared identifier error in Phase 3 |
| `semantic-type-mismatch` | `semantic_error` | `beginner` | Type mismatch assignment error in Phase 3 |
| `semantic-const-reassignment` | `semantic_error` | `intermediate` | Constant reassignment error in Phase 3 |
| `semantic-invalid-call` | `semantic_error` | `intermediate` | Function arity mismatch error in Phase 3 |
| `runtime-division-zero` | `runtime_error` | `intermediate` | Compiles all 6 phases cleanly; triggers `RUN001` trap in `LensVM` |
| `runtime-overflow` | `runtime_error` | `advanced` | Compiles all 6 phases cleanly; triggers `RUN004` 64-bit overflow trap |
| `runtime-infinite-loop` | `runtime_error` | `beginner` | Compiles all 6 phases cleanly; triggers `RUN002` step-limit trap |

---

## 3. `GET /api/samples/{sample_id}`

Returns a single `SampleProgram` object by ID.

**Error Response (`404 Not Found`):**

```json
{
  "detail": {
    "error": "SampleNotFound",
    "message": "Curated sample 'unknown-id' was not found.",
    "sample_id": "unknown-id"
  }
}
```

---

## 4. `POST /api/samples/{sample_id}/run`

Compiles and optionally executes the curated sample identified by `sample_id` using the same pipeline as `POST /api/compile`. Accepts an optional JSON body (`SampleRunRequest`) with `execute`, `optimization_enabled`, `max_steps`, and `max_memory_slots`.

---

## 5. `POST /api/compile`

Executes the full six-phase compilation pipeline on arbitrary `LensC` source code, halting immediately at the first failing phase and marking downstream phases `skipped`. When all 6 phases pass and `execute` is `true`, executes the resulting `LensASM` program inside `LensVM`.

### Request Body (`CompileRequest`)

| Field | Type | Default | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `source` | `string` | required | Raw `LensC` source code |
| `execute` | `boolean` | `true` | Whether to run `LensVM` when Phase 6 succeeds |
| `optimization_enabled` | `boolean` | `true` | Enable/disable Phase 5 optimization passes |
| `max_steps` | `integer` | `10000` | Valid range `1..50000` |
| `max_memory_slots` | `integer` | `1024` | Valid range `1..100000` |

### Response Body (`CompileResponse`)

- `success: boolean` — `true` iff all 6 compilation phases succeeded (note: a `runtime_error` during `LensVM` execution still has `success: true` for compilation, with `execution.status = "runtime_error"` and `execution.runtime_error` populated)
- `failed_phase: PhaseName | null` — First failing compile phase (`"lexical" | "syntax" | "semantic" | "ir_generation" | "optimization" | "target_codegen"`), or `null`
- `total_duration_ms: number` — End-to-end compilation + optional execution duration
- `phases: PhaseResultDTO[6]` — Ordered array covering `lexical` (1) through `target_codegen` (6). Each entry contains `phase`, `order`, `title`, `status` (`"passed" | "failed" | "skipped"`), `duration_ms`, `summary`, `errors`, and structured `data`:
  1. `lexical`: `{ token_count, tokens[] }`
  2. `syntax`: `{ node_count, ast }`
  3. `semantic`: `{ scope_count, symbol_count, scopes[] }`
  4. `ir_generation`: `{ instruction_count, instructions[] }`
  5. `optimization`: `{ enabled, before_count, after_count, reduction_percent, passes_run, instructions[], changes[], pass_reports[] }`
  6. `target_codegen`: `{ instruction_count, entry_address, registers_used[], function_table, instructions[] }`
- `diagnostics: CompilerDiagnosticDTO[]` — Aggregated compile-time diagnostics with `id`, `phase`, `severity`, `code`, `category`, `message`, 1-based span (`line`, `column`, `end_line`, `end_column`), `source_snippet`, `explanation`, and `suggestion`
- `execution: ExecutionResultDTO` — VM result containing `executed`, `status` (`"completed" | "runtime_error" | "skipped"`), `output`, `exit_code`, `steps_executed`, `duration_ms`, and `runtime_error: CompilerDiagnosticDTO | null`
