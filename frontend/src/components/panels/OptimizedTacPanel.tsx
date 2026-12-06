import { useState } from "react";
import type { OptimizationPhaseData, SpanDTO } from "../../types/compiler";

interface OptimizedTacPanelProps {
  data: OptimizationPhaseData;
  onSelectSpan: (span: SpanDTO) => void;
}

const TECHNIQUE_LABEL: Record<string, string> = {
  constant_folding: "Constant Folding",
  constant_propagation: "Constant Propagation",
  dead_code_elimination: "Dead Code Elimination",
  unreachable_code_elimination: "Unreachable Code Elimination",
};

export function OptimizedTacPanel({
  data,
  onSelectSpan,
}: OptimizedTacPanelProps) {
  const [viewMode, setViewMode] = useState<"optimized" | "compare" | "history">(
    "optimized"
  );

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* Stats & View Mode Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-3 py-2 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium text-slate-300">
            {data.enabled ? "Optimized TAC" : "Optimization Disabled"}
          </span>
          <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
            Before: {data.before_count}
          </span>
          <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-emerald-300">
            After: {data.after_count}
          </span>
          <span className="rounded bg-emerald-500/10 px-1.5 py-0.5 font-mono text-[10px] text-emerald-300 ring-1 ring-emerald-500/25">
            -{data.reduction_percent.toFixed(1)}%
          </span>
          <span className="rounded bg-sky-500/10 px-1.5 py-0.5 font-mono text-[10px] text-sky-300">
            {data.changes.length} change(s) / {data.passes_run} pass(es)
          </span>
        </div>

        <div className="flex items-center gap-1 rounded border border-slate-800 bg-slate-950 p-0.5 text-[11px]">
          <button
            type="button"
            onClick={() => setViewMode("optimized")}
            className={`rounded px-2 py-0.5 ${
              viewMode === "optimized"
                ? "bg-slate-800 font-medium text-white"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Optimized
          </button>
          <button
            type="button"
            onClick={() => setViewMode("compare")}
            className={`rounded px-2 py-0.5 ${
              viewMode === "compare"
                ? "bg-slate-800 font-medium text-white"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Compare Original
          </button>
          <button
            type="button"
            onClick={() => setViewMode("history")}
            className={`rounded px-2 py-0.5 ${
              viewMode === "history"
                ? "bg-slate-800 font-medium text-white"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Pass History ({data.pass_history.length})
          </button>
        </div>
      </div>

      {/* Content */}
      <div className="min-h-0 flex-1 overflow-auto">
        {viewMode === "optimized" && (
          <table className="w-full border-collapse text-left text-xs">
            <thead className="sticky top-0 bg-slate-900 text-[11px] uppercase tracking-wider text-slate-400">
              <tr className="border-b border-slate-800">
                <th className="px-3 py-1.5 font-medium">#</th>
                <th className="px-3 py-1.5 font-medium">Context</th>
                <th className="px-3 py-1.5 font-medium">Optimized Instruction</th>
                <th className="px-3 py-1.5 font-medium">Line</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70 font-mono">
              {data.instructions.map((ins) => (
                <tr
                  key={ins.id}
                  onClick={() => ins.span && onSelectSpan(ins.span)}
                  className={ins.span ? "cursor-pointer hover:bg-slate-900/80" : ""}
                >
                  <td className="px-3 py-1.5 text-slate-500">{ins.index}</td>
                  <td className="px-3 py-1.5 text-purple-300">
                    {ins.function_context}
                  </td>
                  <td className="px-3 py-1.5 text-emerald-200">
                    {ins.formatted}
                  </td>
                  <td className="px-3 py-1.5 text-slate-400">
                    {ins.source_line > 0 ? `L${ins.source_line}` : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        {viewMode === "compare" && (
          <div className="grid grid-cols-1 divide-y divide-slate-800 md:grid-cols-2 md:divide-x md:divide-y-0">
            <div>
              <div className="border-b border-slate-800 bg-slate-900/70 px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Original TAC ({data.before_count})
              </div>
              <div className="divide-y divide-slate-800/60 p-2 font-mono text-xs">
                {data.original_instructions.map((ins) => (
                  <div key={`orig-${ins.id}`} className="flex gap-2 py-1">
                    <span className="w-6 shrink-0 text-slate-500">
                      {ins.index}
                    </span>
                    <span className="text-slate-300">{ins.formatted}</span>
                  </div>
                ))}
              </div>
            </div>
            <div>
              <div className="border-b border-slate-800 bg-slate-900/70 px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-emerald-400">
                Optimized TAC ({data.after_count})
              </div>
              <div className="divide-y divide-slate-800/60 p-2 font-mono text-xs">
                {data.instructions.map((ins) => (
                  <div key={`opt-${ins.id}`} className="flex gap-2 py-1">
                    <span className="w-6 shrink-0 text-slate-500">
                      {ins.index}
                    </span>
                    <span className="text-emerald-200">{ins.formatted}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {viewMode === "history" && (
          <div className="space-y-3 p-3">
            {data.pass_history.length === 0 ? (
              <div className="py-8 text-center text-xs text-slate-500">
                {data.enabled
                  ? "No optimization transformations were needed for this program."
                  : "Optimization pass execution was disabled."}
              </div>
            ) : (
              data.pass_history.map((pass) => (
                <div
                  key={`${pass.pass_number}-${pass.pass_name}`}
                  className="rounded-md border border-slate-800 bg-slate-900/60"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-3 py-2 text-xs">
                    <div className="flex items-center gap-2">
                      <span className="rounded bg-sky-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-sky-300">
                        Pass {pass.pass_number}
                      </span>
                      <span className="font-semibold text-slate-200">
                        {TECHNIQUE_LABEL[pass.pass_name] ?? pass.pass_name}
                      </span>
                    </div>
                    <div className="flex items-center gap-2 font-mono text-[11px] text-slate-400">
                      <span>
                        {pass.instructions_before} → {pass.instructions_after}
                      </span>
                      {pass.instructions_changed > 0 && (
                        <span className="text-amber-300">
                          {pass.instructions_changed} changed
                        </span>
                      )}
                      {pass.instructions_removed > 0 && (
                        <span className="text-rose-300">
                          {pass.instructions_removed} removed
                        </span>
                      )}
                    </div>
                  </div>
                  <p className="border-b border-slate-800/70 px-3 py-1.5 text-[11px] text-slate-400">
                    {pass.explanation}
                  </p>
                  <div className="divide-y divide-slate-800/60 px-3 py-1 text-xs">
                    {pass.changes.map((chg, idx) => (
                      <div key={idx} className="py-1.5">
                        <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                          <span className="text-slate-500">
                            #{chg.instruction_index}
                          </span>
                          <span className="rounded bg-rose-500/10 px-1.5 py-0.5 text-rose-300 line-through">
                            {chg.before}
                          </span>
                          <span className="text-slate-500">→</span>
                          <span className="rounded bg-emerald-500/10 px-1.5 py-0.5 text-emerald-300">
                            {chg.after}
                          </span>
                          {chg.source_line > 0 && (
                            <span className="ml-auto text-slate-500">
                              L{chg.source_line}
                            </span>
                          )}
                        </div>
                        <p className="mt-0.5 text-[11px] text-slate-400">
                          {chg.reason}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              ))
            )}
          </div>
        )}
      </div>
    </div>
  );
}
