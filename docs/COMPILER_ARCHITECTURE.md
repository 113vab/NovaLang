# NovaLang System Architecture & Design

This document defines the end-to-end architecture of **NovaLang**, its internal compiler data structures, phase-gating semantics, FastAPI REST contracts, controlled educational execution engine, and dark-themed React + Monaco IDE.

---

## 1. High-Level System Architecture

```mermaid
flowchart LR
    UI["React + TypeScript + Monaco IDE"] -->|"POST /api/compile"| API["FastAPI Backend"]
    API --> Pipe["CompilerPipeline Orchestrator"]

    subgraph Engine["Six-Phase Original Python Compiler"]
        P1["1. Lexical Analyzer"] --> P2["2. Syntax Parser & AST"]
        P2 --> P3["3. Semantic Analyzer & Symbol Table"]
        P3 --> P4["4. Intermediate Code Generator (TAC)"]
        P4 --> P5["5. Optimizer (Fold / Prop / DCE)"]
        P5 --> P6["6. Target Codegen (LensASM)"]
    end

    Pipe --> Engine
    P6 -->|"Valid LensASM"| VM["Controlled LensVM Execution Engine"]
    Engine -->|"Phase Results + Structured Diagnostics"| Pipe
    VM -->|"stdout + exit_code + steps"| Pipe
    Pipe -->|"CompileResponse JSON"| API
    API -->|"Markers + Phase Artifacts + Console"| UI
```

### Key Architectural Principles
1. **Strict Phase Separation**: Each compiler phase lives in its own module with pure, typed inputs and outputs, allowing independent unit testing and inspection.
2. **Fail-Stop Downstream Gating**: If Phase $k$ reports any error (`status = "failed"`), Phases $k+1 \dots 6$ and VM execution **do not run** and are explicitly marked `"skipped"` with a reason explaining which upstream phase blocked them.
3. **Zero Silent Failures**: Invalid source code always surfaces structured `CompilerDiagnostic` objects containing exact `line`, `column`, `phase`, `category`, `explanation`, and `suggestion`.
4. **Traceability Across Representations**: Source spans (`line`, `column`, `end_line`, `end_column`) flow from Tokens $\rightarrow$ AST Nodes $\rightarrow$ TAC Instructions $\rightarrow$ Optimized TAC $\rightarrow$ `LensASM` Instructions $\rightarrow$ `LensVM` runtime traps.

---

## 2. Internal Compiler Data Structures

All compiler data structures live in `backend/compiler/` using Python `dataclasses` and `Enum`s, serialized cleanly to Pydantic DTOs at the API boundary.

### 2.1 Source Location & Diagnostics (`diagnostics.py`)

```python
class PhaseName(str, Enum):
    LEXICAL = "lexical"
    SYNTAX = "syntax"
    SEMANTIC = "semantic"
    IR_GENERATION = "ir_generation"
    OPTIMIZATION = "optimization"
    TARGET_CODEGEN = "target_codegen"
    RUNTIME = "runtime"

@dataclass(frozen=True)
class SourceSpan:
    line: int        # 1-based start line
    column: int      # 1-based start column
    end_line: int    # 1-based end line
    end_column: int  # 1-based end column (exclusive)
    offset: int      # 0-based character offset in source
    length: int      # Character length

@dataclass
class CompilerDiagnostic:
    id: str
    phase: PhaseName
    severity: Literal["error", "warning"]
    code: str                 # e.g. "LEX001", "SYN002", "SEM003"
    category: str             # e.g. "Type Mismatch"
    message: str              # Concise error summary
    span: SourceSpan
    source_snippet: str       # Offending source line + caret pointer
    explanation: str          # Why the compiler rejected this construct
    suggestion: str           # Actionable fix for the student
```

### 2.2 Phase 1 — Tokens (`lexer.py`)

```python
class TokenType(str, Enum):
    # Keywords
    KW_INT = "KW_INT"; KW_FLOAT = "KW_FLOAT"; KW_BOOL = "KW_BOOL"
    KW_CHAR = "KW_CHAR"; KW_STRING = "KW_STRING"; KW_VOID = "KW_VOID"
    KW_CONST = "KW_CONST"; KW_IF = "KW_IF"; KW_ELSE = "KW_ELSE"
    KW_WHILE = "KW_WHILE"; KW_FOR = "KW_FOR"; KW_RETURN = "KW_RETURN"
    KW_BREAK = "KW_BREAK"; KW_CONTINUE = "KW_CONTINUE"; KW_PRINT = "KW_PRINT"
    # Literals & Identifiers
    IDENT = "IDENT"
    INT_LIT = "INT_LIT"; FLOAT_LIT = "FLOAT_LIT"; BOOL_LIT = "BOOL_LIT"
    CHAR_LIT = "CHAR_LIT"; STRING_LIT = "STRING_LIT"
    # Operators
    PLUS = "PLUS"; MINUS = "MINUS"; STAR = "STAR"; SLASH = "SLASH"; PERCENT = "PERCENT"
    EQ = "EQ"; NEQ = "NEQ"; LT = "LT"; LTE = "LTE"; GT = "GT"; GTE = "GTE"
    AND = "AND"; OR = "OR"; NOT = "NOT"; ASSIGN = "ASSIGN"
    # Delimiters
    LPAREN = "LPAREN"; RPAREN = "RPAREN"; LBRACE = "LBRACE"; RBRACE = "RBRACE"
    SEMICOLON = "SEMICOLON"; COMMA = "COMMA"
    EOF = "EOF"

@dataclass(frozen=True)
class Token:
    index: int
    type: TokenType
    lexeme: str
    literal: int | float | bool | str | None
    span: SourceSpan
```

### 2.3 Phase 2 — Abstract Syntax Tree (`ast_nodes.py`)

Every AST node inherits from a base `ASTNode` containing:
- `node_id: str` (e.g. `"ast_0014"`, used for UI highlighting and IR mapping)
- `node_type: str` (e.g. `"BinaryExpr"`, `"VarDecl"`, `"IfStmt"`)
- `span: SourceSpan`
- `inferred_type: str | None` (populated in Phase 3)
- `symbol_id: str | None` (populated in Phase 3 for variable/function references)

Core node classes:
- `Program(declarations: list[ASTNode])`
- `FunctionDecl(name, return_type, params: list[ParamNode], body: BlockStmt)`
- `ParamNode(name, param_type)`
- `VarDecl(name, var_type, is_const, initializer: Expr | None)`
- `BlockStmt(statements: list[Stmt])`
- `IfStmt(condition: Expr, then_branch: BlockStmt, else_branch: BlockStmt | IfStmt | None)`
- `WhileStmt(condition: Expr, body: BlockStmt)`
- `ForStmt(init: Stmt | None, condition: Expr | None, update: AssignStmt | None, body: BlockStmt)`
- `ReturnStmt(value: Expr | None)`
- `PrintStmt(arguments: list[Expr])`
- `BreakStmt()`, `ContinueStmt()`
- `AssignStmt(target_name: str, value: Expr)`
- `ExprStmt(expression: Expr)`
- `BinaryExpr(op: str, left: Expr, right: Expr)`
- `UnaryExpr(op: str, operand: Expr)`
- `CallExpr(callee: str, arguments: list[Expr])`
- `IdentifierExpr(name: str)`
- `LiteralExpr(value: int | float | bool | str, literal_type: str)`

**Error Recovery**: The recursive descent parser uses panic-mode synchronization (`;`, `}`, and top-level type/function keywords) so multiple independent syntax errors can be surfaced accurately without cascading false positives.

### 2.4 Phase 3 — Symbol Table (`symbol_table.py` & `semantic.py`)

```python
@dataclass
class SymbolEntry:
    symbol_id: str           # Unique ID e.g. "sym_003"
    name: str
    kind: Literal["variable", "constant", "parameter", "function"]
    data_type: str           # "int" | "float" | "bool" | "char" | "string" | "void"
    scope_id: str
    is_const: bool
    initialized: bool
    param_types: list[str]   # Non-empty only for kind == "function"
    declared_span: SourceSpan
    read_count: int = 0
    write_count: int = 0

@dataclass
class Scope:
    scope_id: str            # e.g. "scope_0_global", "scope_1_main"
    name: str                # Human-readable label e.g. "function:main", "if_block@L12"
    parent_id: str | None
    depth: int
    symbols: dict[str, SymbolEntry]
```

The `SymbolTable` maintains a stack of active scopes during traversal while retaining the full list of all created `Scope` objects so the frontend can display the complete scope hierarchy even after exiting local blocks.

### 2.5 Phase 4 — Three-Address Code (`ir_generator.py`)

Each TAC instruction is a structured quadruple with metadata:

```python
class TACOp(str, Enum):
    ASSIGN = "ASSIGN"           # result = arg1
    ADD = "ADD"; SUB = "SUB"; MUL = "MUL"; DIV = "DIV"; MOD = "MOD"
    NEG = "NEG"; NOT = "NOT"
    EQ = "EQ"; NEQ = "NEQ"; LT = "LT"; LTE = "LTE"; GT = "GT"; GTE = "GTE"
    AND = "AND"; OR = "OR"
    INT_TO_FLOAT = "INT_TO_FLOAT"
    LABEL = "LABEL"             # arg1: label name
    GOTO = "GOTO"               # arg1: label name
    IF_FALSE_GOTO = "IF_FALSE_GOTO"  # arg1: cond, result: target label
    PARAM = "PARAM"             # arg1: argument value
    CALL = "CALL"               # arg1: func name, arg2: arg_count, result: temp
    RETURN = "RETURN"           # arg1: optional return value
    PRINT = "PRINT"             # arg1: value to print
    PRINT_NEWLINE = "PRINT_NEWLINE"
    FUNC_BEGIN = "FUNC_BEGIN"   # arg1: function name
    FUNC_PARAM = "FUNC_PARAM"   # arg1: parameter name
    FUNC_END = "FUNC_END"       # arg1: function name

@dataclass
class TACInstruction:
    index: int
    op: TACOp
    arg1: str | None
    arg2: str | None
    result: str | None
    formatted: str             # Human-readable form e.g. "t0 = 2 + 3"
    source_line: int
    ast_node_id: str | None
    value_type: str | None     # "int" | "float" | "bool" | "char" | "string"
```

### 2.6 Phase 5 — Optimizer (`optimizer.py`)

Runs fixed-point optimization passes over TAC per function (respecting basic block boundaries at `LABEL`, `GOTO`, `IF_FALSE_GOTO`, `CALL`, `RETURN`):

1. **Constant Folding**: Evaluates pure constant binary/unary/coercion instructions at compile time (e.g., `t0 = 2 + 3` $\rightarrow$ `t0 = 5`, `!true` $\rightarrow$ `false`, `INT_TO_FLOAT 5` $\rightarrow$ `5.0`). Never folds division/modulo by `0`.
2. **Constant Propagation**: Tracks known constant bindings (`env: dict[str, str]`) sequentially within a basic block; replaces variable/temporary operands with their constant literals. Clears or invalidates bindings across labels, loop headers, reassignments, and function calls to guarantee soundness.
3. **Dead Code Elimination (DCE)**:
   - **Dead Store / Unused Variable & Temporary Removal**: Backwards liveness scan inside each function removes pure `ASSIGN` / arithmetic / comparison instructions whose `result` is never read on any reachable path (never removes side-effecting `CALL`, `PRINT`, `RETURN`, `GOTO`, `IF_FALSE_GOTO`, `PARAM`).
   - **Constant Branch & Unreachable Code Removal**: Rewrites `IF_FALSE_GOTO true L1` to a no-op, `IF_FALSE_GOTO false L1` to `GOTO L1`, and removes unreachable instructions immediately following `GOTO`/`RETURN` before the next referenced `LABEL`.

Records every change in an `OptimizationChange` log:
```python
@dataclass
class OptimizationChange:
    pass_number: int
    technique: Literal["constant_folding", "constant_propagation", "dead_code_elimination", "unreachable_code_elimination"]
    instruction_index: int
    before: str
    after: str        # "(removed)" when eliminated
    reason: str
    source_line: int
```

### 2.7 Phase 6 — Target Code Generation (`codegen.py`)

Translates optimized TAC into **LensASM**, an educational register-and-frame virtual assembly language:
- **Virtual Registers**: `R0`, `R1`, `R2` (scratch/expression registers), `RET` (function return register).
- **Variable & Slot Addressing**: Symbol-ID-keyed global slots and frame-local slots (e.g., `GLOBAL:<name>`, `PARAM:<name>@<sym_id>`, `LOCAL:<name>@<sym_id>`, `TEMP:<id>`) so shadowed variables in nested blocks never collide.
- **Instruction Set**:
  - Data movement: `LOAD_CONST`, `LOAD`, `STORE`, `MOV`
  - Arithmetic / Logic: `ADD`, `SUB`, `MUL`, `DIV`, `MOD`, `NEG`, `NOT`, `I2F`
  - Comparisons: `CMP_EQ`, `CMP_NEQ`, `CMP_LT`, `CMP_LTE`, `CMP_GT`, `CMP_GTE`
  - Control flow: `JMP`, `JZ`, `CALL`, `PUSH_ARG`, `ENTER`, `LEAVE`, `RET`
  - I/O & System: `OUT`, `OUT_NL`, `HALT`

```python
@dataclass
class TargetInstruction:
    address: int                 # 0-based instruction PC
    opcode: str
    operands: list[str]
    formatted: str               # e.g. "0004: ADD R0, R1, R2"
    comment: str                 # e.g. "; t0 = a + b"
    source_line: int
    span: SourceSpan | None
    tac_id: str | None           # Link back to originating TAC instruction
    target_address: int | None   # Resolved PC for JMP / JZ / CALL
```

### 2.8 Controlled Educational Execution Engine (`vm.py`)

`LensVM` executes the generated `TargetInstruction` list inside a purely in-memory Python VM:
- **Zero OS access**: No filesystem, network, `eval`, `exec`, or `subprocess` calls.
- **Bounded execution & runtime traps**:
  - `max_steps` (default `10_000`, configurable up to `50_000`): terminates infinite loops with `RUN002: Execution Step Limit Exceeded`.
  - `max_call_depth` (default `64`): terminates infinite recursion with `RUN003: Call Stack Overflow`.
  - `max_memory_slots` (default `1_024`, configurable up to `100_000`) & string size cap (`65_536` chars): terminates excessive memory/variable allocations with `RUN007: Memory Allocation Limit Exceeded`.
  - Runtime arithmetic & integrity checks (mapped back to `source_line` and `span`):
    - `RUN001: Runtime Division by Zero` on dynamic division or modulo by `0` / `0.0`.
    - `RUN004: Runtime Integer Overflow` when any `int` operation exceeds signed 64-bit bounds `[-2^63, 2^63 - 1]`.
    - `RUN005: Non-Finite Floating-Point Result` when any `float` operation produces `NaN` or `±Infinity`.
    - `RUN006: Invalid Target Instruction / VM State` on malformed opcodes, registers, memory slots, jump addresses, or call metadata.
- **Outputs**: Captured `stdout` lines, `exit_code` returned by `main()`, `steps_executed`, `duration_ms`, and an optional step-count breakdown.

---

## 3. Backend–Frontend REST API Contracts

Base URL (local dev): `http://127.0.0.1:8000` (proxied via Vite `/api`).

### 3.1 `GET /api/health`
Returns service readiness and compiler metadata.
```json
{
  "status": "ok",
  "engine": "NovaLang",
  "language": "LensC",
  "version": "0.1.0"
}
```

### 3.2 `GET /api/samples` & `GET /api/samples/{sample_id}`
Returns the 25 curated sample programs (`SampleListResponse`: `{ "total": 25, "samples": [...] }`) with optional `category`, `difficulty`, and `valid` filters, or fetches a single sample by ID (plus `POST /api/samples/{sample_id}/run` to compile/execute directly). Categories: `"valid"`, `"lexical_error"`, `"syntax_error"`, `"semantic_error"`, `"runtime_error"`. See [docs/API_DOCUMENTATION.md](API_DOCUMENTATION.md) for the complete catalog and payload contracts.

### 3.3 `POST /api/compile`

**Request Body:**
```json
{
  "source": "int main() { int x = 2 + 3; print(x); return 0; }",
  "execute": true,
  "optimization_enabled": true,
  "max_steps": 10000,
  "max_memory_slots": 1024
}
```

**Response Body (`CompileResponse`):**
```json
{
  "success": true,
  "failed_phase": null,
  "total_duration_ms": 4.82,
  "phases": [
    {
      "phase": "lexical",
      "order": 1,
      "title": "Lexical Analysis",
      "status": "passed",
      "duration_ms": 0.45,
      "summary": "20 tokens generated",
      "errors": [],
      "data": {
        "token_count": 20,
        "tokens": [
          {
            "index": 0,
            "type": "KW_INT",
            "lexeme": "int",
            "literal": null,
            "line": 1,
            "column": 1,
            "end_line": 1,
            "end_column": 4
          }
        ]
      }
    },
    {
      "phase": "syntax",
      "order": 2,
      "title": "Syntax Analysis",
      "status": "passed",
      "duration_ms": 0.62,
      "summary": "AST constructed (14 nodes)",
      "errors": [],
      "data": {
        "node_count": 14,
        "ast": { "node_id": "ast_0001", "node_type": "Program", "children": [] }
      }
    },
    {
      "phase": "semantic",
      "order": 3,
      "title": "Semantic Analysis",
      "status": "passed",
      "duration_ms": 0.51,
      "summary": "2 scopes, 2 symbols verified",
      "errors": [],
      "data": {
        "scope_count": 2,
        "symbol_count": 2,
        "scopes": []
      }
    },
    {
      "phase": "ir_generation",
      "order": 4,
      "title": "Intermediate Code Generation",
      "status": "passed",
      "duration_ms": 0.40,
      "summary": "8 TAC instructions generated",
      "errors": [],
      "data": {
        "instruction_count": 8,
        "instructions": []
      }
    },
    {
      "phase": "optimization",
      "order": 5,
      "title": "Code Optimization",
      "status": "passed",
      "duration_ms": 0.55,
      "summary": "2 optimizations applied (8 -> 6 instructions)",
      "errors": [],
      "data": {
        "enabled": true,
        "before_count": 8,
        "after_count": 6,
        "reduction_percent": 25.0,
        "passes_run": 2,
        "instructions": [],
        "changes": []
      }
    },
    {
      "phase": "target_codegen",
      "order": 6,
      "title": "Target Code Generation",
      "status": "passed",
      "duration_ms": 0.38,
      "summary": "11 LensASM instructions emitted",
      "errors": [],
      "data": {
        "instruction_count": 11,
        "registers_used": ["R0", "RET"],
        "instructions": []
      }
    }
  ],
  "diagnostics": [],
  "execution": {
    "executed": true,
    "status": "completed",
    "output": "5\n",
    "exit_code": 0,
    "steps_executed": 11,
    "duration_ms": 0.21,
    "runtime_error": null
  }
}
```

**Failed Phase Response Behavior Example (Phase 2 Failure):**
- `success`: `false`
- `failed_phase`: `"syntax"`
- `phases[0]` (`lexical`): `status: "passed"`, `data: { tokens: [...] }`
- `phases[1]` (`syntax`): `status: "failed"`, `errors: [CompilerDiagnostic]`, `data: null`
- `phases[2..5]` (`semantic` through `target_codegen`): `status: "skipped"`, `summary: "Stopped: Syntax Analysis failed"`, `data: null`
- `diagnostics`: `[ ...Phase 2 errors... ]`
- `execution`: `{ "executed": false, "status": "skipped", "output": "", "exit_code": null, "steps_executed": 0, "duration_ms": 0, "runtime_error": null }`

---

## 4. Frontend IDE Architecture

The production frontend (`frontend/src/`) implements a full-viewport dark developer IDE integrated live with the FastAPI backend:

```text
+-------------------------------------------------------------------------------+
| HeaderBar: NovaLang [LensC] | Sample Dropdown | Optimize | Run VM | [▶ Compile] | Backend OK |
+------------+------------------------------------------------------------------+
| Sample     | PipelineBar: [1 Lexical ✓] -> [2 Syntax ✓] -> ... -> [6 Target ✓] |
| Explorer   +--------------------------------+---------------------------------+
| (25 files, | CodeEditorPane (Monaco)        | PhaseInspector                  |
| search &   | - LensC Monarch highlighting   | Tabs: Tokens | AST | Symbols |  |
| category   | - Inline error squigglies      |   TAC | Optimized TAC | LensASM |
| filters)   | - Ctrl+Enter, Copy, Clear      | - Diff & Pass History views     |
|            +--------------------------------+---------------------------------+
|            | BottomDock (collapsible): [Diagnostics (N)] [Execution Console]  |
|            | - Compile Diagnostics vs Runtime Traps | stdout, exit_code, steps|
+------------+------------------------------------------------------------------+
```

- **Module Layout**:
  - `src/types/compiler.ts`: Strict TypeScript interfaces and discriminated `PhaseResultDTO` unions mirroring `backend/app/schemas.py`
  - `src/api/client.ts`: Typed `fetchHealth`, `fetchSamples`, `fetchSampleById`, `compileSource` helpers with FastAPI error extraction
  - `src/monaco/lenscLanguage.ts`: Custom `lensc` Monarch grammar, `"compilerlens-dark"` Monaco theme, and `applyDiagnosticMarkers` helper
  - `src/components/HeaderBar.tsx`, `SampleExplorer.tsx`, `PipelineBar.tsx`, `CodeEditorPane.tsx`, `PhaseInspector.tsx`, `BottomDock.tsx`, and `panels/*` (`TokensPanel`, `AstPanel`, `SymbolTablePanel`, `OriginalTacPanel`, `OptimizedTacPanel`, `LensAsmPanel`)
- **Interactive Workflows**:
  - Clicking any diagnostic card or token/AST/symbol/TAC/LensASM row highlights and scrolls the Monaco editor to the exact `(line, column, end_line, end_column)` span.
  - Clicking any phase pill in `PipelineBar` switches `PhaseInspector` directly to that phase's artifact tab; skipped downstream phases display explicit upstream halt explanations.
  - Unsaved source edits remain intact until compiled or until the user explicitly chooses another sample; failed network/HTTP compile requests display a dismissible alert banner while preserving the last successful compiler state.
