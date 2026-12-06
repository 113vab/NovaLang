export type PhaseName =
  | "lexical"
  | "syntax"
  | "semantic"
  | "ir_generation"
  | "optimization"
  | "target_codegen"
  | "runtime";

export type CompilerPhaseKey =
  | "lexical"
  | "syntax"
  | "semantic"
  | "ir_generation"
  | "optimization"
  | "target_codegen";

export type PhaseStatus = "passed" | "failed" | "skipped";

export type Severity = "error" | "warning";

export interface HealthResponse {
  status: "ok";
  engine: string;
  language: string;
  version: string;
}

export interface SpanDTO {
  line: number;
  column: number;
  end_line: number;
  end_column: number;
}

export interface CompilerDiagnosticDTO {
  id: string;
  phase: PhaseName;
  severity: Severity;
  code: string;
  category: string;
  message: string;
  line: number;
  column: number;
  end_line: number;
  end_column: number;
  source_snippet: string;
  explanation: string;
  suggestion: string;
}

export interface TokenDTO {
  index: number;
  type: string;
  lexeme: string;
  literal: string | number | boolean | null;
  line: number;
  column: number;
  end_line: number;
  end_column: number;
}

export interface LexicalPhaseData {
  token_count: number;
  tokens: TokenDTO[];
}

export interface ASTNodeDTO {
  node_id: string;
  node_type: string;
  properties: Record<string, string | number | boolean | null>;
  span: SpanDTO;
  inferred_type: string | null;
  symbol_id: string | null;
  children: ASTNodeDTO[];
}

export interface SyntaxPhaseData {
  node_count: number;
  ast: ASTNodeDTO;
}

export interface SymbolEntryDTO {
  symbol_id: string;
  name: string;
  kind: "variable" | "constant" | "parameter" | "function";
  data_type: string;
  scope_id: string;
  is_const: boolean;
  initialized: boolean;
  const_value: string | number | boolean | null;
  param_types: string[];
  return_type: string | null;
  declared_line: number;
  declared_column: number;
  read_count: number;
  write_count: number;
}

export interface ScopeDTO {
  scope_id: string;
  name: string;
  parent_id: string | null;
  depth: number;
  symbols: SymbolEntryDTO[];
}

export interface SemanticPhaseData {
  scope_count: number;
  symbol_count: number;
  scopes: ScopeDTO[];
  annotated_ast?: ASTNodeDTO;
}

export interface TACInstructionDTO {
  index: number;
  id: string;
  op: string;
  arg1: string | null;
  arg2: string | null;
  result: string | null;
  operator: string | null;
  function_context: string;
  ast_node_id: string | null;
  source_line: number;
  span: SpanDTO | null;
  value_type: string | null;
  formatted: string;
}

export interface IRPhaseData {
  instruction_count: number;
  functions: string[];
  symbol_bindings: Record<string, string>;
  instructions: TACInstructionDTO[];
}

export interface OptimizationChangeDTO {
  pass_number: number;
  technique:
    | "constant_folding"
    | "constant_propagation"
    | "dead_code_elimination"
    | "unreachable_code_elimination";
  instruction_index: number;
  before: string;
  after: string;
  reason: string;
  source_line: number;
  ast_node_id: string | null;
}

export interface PassReportDTO {
  pass_number: number;
  pass_name: OptimizationChangeDTO["technique"];
  instructions_before: number;
  instructions_after: number;
  instructions_removed: number;
  instructions_changed: number;
  explanation: string;
  changes: OptimizationChangeDTO[];
}

export interface OptimizationPhaseData {
  enabled: boolean;
  before_count: number;
  after_count: number;
  reduction_percent: number;
  passes_run: number;
  original_instructions: TACInstructionDTO[];
  instructions: TACInstructionDTO[];
  changes: OptimizationChangeDTO[];
  pass_history: PassReportDTO[];
}

export interface FunctionMetadataDTO {
  name: string;
  entry_address: number;
  params: string[];
  local_slots: string[];
}

export interface TargetInstructionDTO {
  address: number;
  opcode: string;
  operands: string[];
  target_address: number | null;
  formatted: string;
  comment: string;
  source_line: number;
  function_context: string;
  tac_id: string | null;
  span: SpanDTO | null;
}

export interface TargetCodegenPhaseData {
  instruction_count: number;
  entry_address: number;
  main_address: number | null;
  registers_used: string[];
  global_slots: string[];
  function_table: Record<string, FunctionMetadataDTO>;
  label_table: Record<string, number>;
  instructions: TargetInstructionDTO[];
}

interface BasePhaseResult<P extends CompilerPhaseKey, D> {
  phase: P;
  order: number;
  title: string;
  status: PhaseStatus;
  duration_ms: number;
  summary: string;
  errors: CompilerDiagnosticDTO[];
  data: D | null;
}

export type PhaseResultDTO =
  | BasePhaseResult<"lexical", LexicalPhaseData>
  | BasePhaseResult<"syntax", SyntaxPhaseData>
  | BasePhaseResult<"semantic", SemanticPhaseData>
  | BasePhaseResult<"ir_generation", IRPhaseData>
  | BasePhaseResult<"optimization", OptimizationPhaseData>
  | BasePhaseResult<"target_codegen", TargetCodegenPhaseData>;

export interface ExecutionResultDTO {
  executed: boolean;
  status: "completed" | "runtime_error" | "skipped";
  output: string;
  exit_code: number | null;
  steps_executed: number;
  duration_ms: number;
  runtime_error: CompilerDiagnosticDTO | null;
}

export interface CompileRequest {
  source: string;
  execute: boolean;
  optimization_enabled: boolean;
  max_steps?: number;
  max_memory_slots?: number;
}

export interface CompileResponse {
  success: boolean;
  failed_phase: PhaseName | null;
  total_duration_ms: number;
  phases: PhaseResultDTO[];
  diagnostics: CompilerDiagnosticDTO[];
  execution: ExecutionResultDTO;
}

export type SampleCategory =
  | "valid"
  | "lexical_error"
  | "syntax_error"
  | "semantic_error"
  | "runtime_error";

export type SampleDifficulty = "beginner" | "intermediate" | "advanced";

export interface SampleProgramDTO {
  id: string;
  title: string;
  description: string;
  category: SampleCategory;
  is_valid: boolean;
  difficulty: SampleDifficulty;
  source: string;
  expected_phase_status: Record<CompilerPhaseKey, PhaseStatus>;
  expected_failed_phase: PhaseName | null;
  expected_error_code: string | null;
  expected_execution_status: "completed" | "runtime_error" | "skipped";
  expected_stdout: string | null;
  expected_exit_code: number | null;
}

export interface SampleListResponseDTO {
  total: number;
  samples: SampleProgramDTO[];
}

export interface TestCaseMetadataDTO {
  id: string;
  suite_id: string;
  suite_title: string;
  phase: PhaseName;
  title: string;
  description: string;
  category: string;
  source: string | null;
}

export interface TestSuiteMetadataDTO {
  id: string;
  code: string;
  title: string;
  description: string;
  phase: PhaseName;
  test_count: number;
  tests: TestCaseMetadataDTO[];
}

export interface TestSuitesResponseDTO {
  total_suites: number;
  total_tests: number;
  suites: TestSuiteMetadataDTO[];
}

export interface TestCaseResultDTO {
  id: string;
  suite_id: string;
  suite_title: string;
  phase: PhaseName;
  title: string;
  description: string;
  category: string;
  status: "passed" | "failed";
  duration_ms: number;
  expected: string;
  actual: string;
  assertions_summary: string;
  failed_phase: PhaseName | null;
  diagnostic_code: string | null;
  output: string | null;
  exit_code: number | null;
  error_message: string | null;
  source: string | null;
}

export interface TestSuiteSummaryDTO {
  suite_id: string;
  code: string;
  title: string;
  phase: PhaseName;
  total: number;
  passed: number;
  failed: number;
  duration_ms: number;
}

export interface TestRunRequestDTO {
  suite_ids?: string[] | null;
  test_ids?: string[] | null;
}

export interface TestRunResponseDTO {
  success: boolean;
  total: number;
  passed: number;
  failed: number;
  duration_ms: number;
  suite_summaries: TestSuiteSummaryDTO[];
  results: TestCaseResultDTO[];
}
