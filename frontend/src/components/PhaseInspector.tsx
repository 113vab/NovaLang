import { Lock, PlayCircle, XCircle } from "lucide-react";
import type {
  CompileResponse,
  CompilerPhaseKey,
  PhaseResultDTO,
  SpanDTO,
} from "../types/compiler";
import { AstPanel } from "./panels/AstPanel";
import { LensAsmPanel } from "./panels/LensAsmPanel";
import { OptimizedTacPanel } from "./panels/OptimizedTacPanel";
import { OriginalTacPanel } from "./panels/OriginalTacPanel";
import { SymbolTablePanel } from "./panels/SymbolTablePanel";
import { TokensPanel } from "./panels/TokensPanel";

export type InspectorTabKey =
  | "tokens"
  | "ast"
  | "symbols"
  | "tac"
  | "optimized"
  | "asm";

interface PhaseInspectorProps {
  compileResult: CompileResponse | null;
  activeTab: InspectorTabKey;
  onSelectTab: (tab: InspectorTabKey) => void;
  onSelectSpan: (span: SpanDTO) => void;
}

const TABS: {
  key: InspectorTabKey;
  label: string;
  phase: CompilerPhaseKey;
}[] = [
  { key: "tokens", label: "Tokens", phase: "lexical" },
  { key: "ast", label: "AST", phase: "syntax" },
  { key: "symbols", label: "Symbol Table", phase: "semantic" },
  { key: "tac", label: "Original TAC", phase: "ir_generation" },
  { key: "optimized", label: "Optimized TAC", phase: "optimization" },
  { key: "asm", label: "LensASM", phase: "target_codegen" },
];

function EmptyPhaseNotice({
  phaseResult,
  tabLabel,
}: {
  phaseResult: PhaseResultDTO | undefined;
  tabLabel: string;
}) {
  if (!phaseResult) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center p-8 text-center">
        <PlayCircle className="h-8 w-8 text-slate-600" />
        <p className="mt-2 text-sm font-medium text-slate-300">
          Ready to Compile
        </p>
        <p className="mt-1 max-w-sm text-xs text-slate-500">
          Click <strong className="text-slate-300">Compile</strong> (or press{" "}
          <kbd className="rounded bg-slate-800 px-1 py-0.5 font-mono text-[10px] text-slate-300">
            Ctrl+Enter
          </kbd>
          ) to inspect {tabLabel} output from the real six-phase compiler.
        </p>
      </div>
    );
  }

  if (phaseResult.status === "skipped") {
    return (
      <div className="flex flex-1 flex-col items-center justify-center p-8 text-center">
        <Lock className="h-8 w-8 text-amber-400/70" />
        <p className="mt-2 text-sm font-medium text-amber-200">
          {phaseResult.title} Skipped
        </p>
        <p className="mt-1 max-w-md text-xs text-slate-400">
          {phaseResult.summary}
        </p>
      </div>
    );
  }

  return (
    <div className="flex flex-1 flex-col items-center justify-center p-8 text-center">
      <XCircle className="h-8 w-8 text-rose-400" />
      <p className="mt-2 text-sm font-medium text-rose-200">
        {phaseResult.title} Failed
      </p>
      <p className="mt-1 max-w-md text-xs text-slate-400">
        {phaseResult.summary}. See the Diagnostics panel below for exact line,
        column, explanation, and suggested fix.
      </p>
    </div>
  );
}

export function PhaseInspector({
  compileResult,
  activeTab,
  onSelectTab,
  onSelectSpan,
}: PhaseInspectorProps) {
  const findPhase = <K extends CompilerPhaseKey>(key: K) =>
    compileResult?.phases.find((p) => p.phase === key) as
      | Extract<PhaseResultDTO, { phase: K }>
      | undefined;

  const renderActiveContent = () => {
    if (activeTab === "tokens") {
      const p = findPhase("lexical");
      if (p?.status === "passed" && p.data) {
        return <TokensPanel data={p.data} onSelectSpan={onSelectSpan} />;
      }
      return <EmptyPhaseNotice phaseResult={p} tabLabel="Tokens" />;
    }

    if (activeTab === "ast") {
      const p = findPhase("syntax");
      if (p?.status === "passed" && p.data) {
        // Prefer semantic-annotated AST when semantic analysis passed
        const sem = findPhase("semantic");
        const astToRender =
          sem?.status === "passed" && sem.data?.annotated_ast
            ? sem.data.annotated_ast
            : p.data.ast;
        return (
          <AstPanel
            ast={astToRender}
            nodeCount={p.data.node_count}
            onSelectSpan={onSelectSpan}
          />
        );
      }
      return <EmptyPhaseNotice phaseResult={p} tabLabel="AST" />;
    }

    if (activeTab === "symbols") {
      const p = findPhase("semantic");
      if (p && p.data) {
        return <SymbolTablePanel data={p.data} onSelectSpan={onSelectSpan} />;
      }
      return <EmptyPhaseNotice phaseResult={p} tabLabel="Symbol Table" />;
    }

    if (activeTab === "tac") {
      const p = findPhase("ir_generation");
      if (p?.status === "passed" && p.data) {
        return <OriginalTacPanel data={p.data} onSelectSpan={onSelectSpan} />;
      }
      return <EmptyPhaseNotice phaseResult={p} tabLabel="Original TAC" />;
    }

    if (activeTab === "optimized") {
      const p = findPhase("optimization");
      if (p?.status === "passed" && p.data) {
        return <OptimizedTacPanel data={p.data} onSelectSpan={onSelectSpan} />;
      }
      return <EmptyPhaseNotice phaseResult={p} tabLabel="Optimized TAC" />;
    }

    const p = findPhase("target_codegen");
    if (p?.status === "passed" && p.data) {
      return <LensAsmPanel data={p.data} onSelectSpan={onSelectSpan} />;
    }
    return <EmptyPhaseNotice phaseResult={p} tabLabel="LensASM" />;
  };

  return (
    <section className="flex min-h-0 flex-1 flex-col bg-slate-950">
      {/* Inspector Tab Bar */}
      <div className="flex items-center gap-1 overflow-x-auto border-b border-slate-800 bg-slate-900/70 px-2 pt-1.5">
        {TABS.map((tab) => {
          const p = compileResult?.phases.find((x) => x.phase === tab.phase);
          const isActive = activeTab === tab.key;
          const dotCls = !p
            ? "bg-slate-600"
            : p.status === "passed"
              ? "bg-emerald-400"
              : p.status === "failed"
                ? "bg-rose-400"
                : "bg-amber-400/50";

          return (
            <button
              key={tab.key}
              type="button"
              onClick={() => onSelectTab(tab.key)}
              className={`flex items-center gap-1.5 whitespace-nowrap rounded-t border-b-2 px-3 py-1.5 text-xs transition-colors ${
                isActive
                  ? "border-sky-400 bg-slate-950 font-semibold text-slate-100"
                  : "border-transparent text-slate-400 hover:bg-slate-900/60 hover:text-slate-200"
              }`}
            >
              <span className={`h-1.5 w-1.5 rounded-full ${dotCls}`} />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </div>

      {/* Active Panel */}
      <div className="flex min-h-0 flex-1 flex-col">{renderActiveContent()}</div>
    </section>
  );
}
