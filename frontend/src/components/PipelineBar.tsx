import { CheckCircle2, Circle, Lock, XCircle } from "lucide-react";
import type {
  CompileResponse,
  CompilerPhaseKey,
  PhaseResultDTO,
} from "../types/compiler";

import type { InspectorTabKey } from "./PhaseInspector";

export type { InspectorTabKey };

const PHASE_TO_TAB: Record<CompilerPhaseKey, InspectorTabKey> = {
  lexical: "tokens",
  syntax: "ast",
  semantic: "symbols",
  ir_generation: "tac",
  optimization: "optimized",
  target_codegen: "asm",
};

const DEFAULT_PHASES: { phase: CompilerPhaseKey; order: number; title: string }[] = [
  { phase: "lexical", order: 1, title: "Lexical" },
  { phase: "syntax", order: 2, title: "Syntax" },
  { phase: "semantic", order: 3, title: "Semantic" },
  { phase: "ir_generation", order: 4, title: "TAC IR" },
  { phase: "optimization", order: 5, title: "Optimize" },
  { phase: "target_codegen", order: 6, title: "LensASM" },
];

interface PipelineBarProps {
  compileResult: CompileResponse | null;
  activeTab: InspectorTabKey;
  onSelectTab: (tab: InspectorTabKey) => void;
}

export function PipelineBar({
  compileResult,
  activeTab,
  onSelectTab,
}: PipelineBarProps) {
  const phaseMap = new Map<CompilerPhaseKey, PhaseResultDTO>();
  if (compileResult) {
    for (const p of compileResult.phases) {
      phaseMap.set(p.phase, p);
    }
  }

  return (
    <nav
      aria-label="Six-phase compilation pipeline"
      className="flex items-center justify-between gap-3 overflow-x-auto border-b border-slate-800 bg-slate-900/60 px-4 py-2"
    >
      <div className="flex items-center gap-1.5">
        {DEFAULT_PHASES.map((def, idx) => {
          const actual = phaseMap.get(def.phase);
          const targetTab = PHASE_TO_TAB[def.phase];
          const isActive = activeTab === targetTab;
          const status = actual?.status ?? "idle";
          const errCount = actual?.errors.length ?? 0;

          let statusStyle =
            "border-slate-800 bg-slate-900/90 text-slate-400 hover:border-slate-700";
          let icon = <Circle className="h-3.5 w-3.5 text-slate-500" />;

          if (status === "passed") {
            statusStyle =
              "border-emerald-500/35 bg-emerald-500/10 text-emerald-200 hover:border-emerald-400/60";
            icon = <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />;
          } else if (status === "failed") {
            statusStyle =
              "border-rose-500/50 bg-rose-500/15 text-rose-200 hover:border-rose-400";
            icon = <XCircle className="h-3.5 w-3.5 text-rose-400" />;
          } else if (status === "skipped") {
            statusStyle =
              "border-slate-800 bg-slate-950/60 text-slate-500 opacity-80 hover:border-slate-700";
            icon = <Lock className="h-3.5 w-3.5 text-amber-400/70" />;
          }

          return (
            <div key={def.phase} className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => onSelectTab(targetTab)}
                title={
                  actual
                    ? `${actual.title} (${actual.status}) — ${actual.summary}`
                    : `${def.title} (pending compilation)`
                }
                className={`flex items-center gap-1.5 rounded-md border px-2 py-1 text-[11px] transition-colors ${statusStyle} ${
                  isActive ? "ring-2 ring-sky-500/60" : ""
                }`}
              >
                {icon}
                <span className="font-mono text-[10px] text-slate-400">
                  {def.order}.
                </span>
                <span className="whitespace-nowrap font-medium">
                  {def.title}
                </span>
                {actual && actual.status !== "skipped" && (
                  <span className="font-mono text-[10px] text-slate-400">
                    {actual.duration_ms.toFixed(2)}ms
                  </span>
                )}
                {errCount > 0 && (
                  <span className="rounded-full bg-rose-600 px-1.5 py-0.2 text-[10px] font-semibold text-white">
                    {errCount}
                  </span>
                )}
              </button>
              {idx < DEFAULT_PHASES.length - 1 && (
                <span className="text-xs text-slate-700">→</span>
              )}
            </div>
          );
        })}
      </div>

      {compileResult && (
        <div className="hidden shrink-0 items-center gap-2 font-mono text-[11px] text-slate-400 xl:flex">
          <span>
            Total:{" "}
            <strong className="text-slate-200">
              {compileResult.total_duration_ms.toFixed(2)} ms
            </strong>
          </span>
        </div>
      )}
    </nav>
  );
}
