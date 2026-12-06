import { useState } from "react";
import {
  AlertOctagon,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  PauseCircle,
  Terminal,
  XCircle,
} from "lucide-react";
import type {
  CompileResponse,
  CompilerDiagnosticDTO,
  SpanDTO,
} from "../types/compiler";

export type BottomTabKey = "diagnostics" | "console";

interface BottomDockProps {
  compileResult: CompileResponse | null;
  activeTab: BottomTabKey;
  onSelectTab: (tab: BottomTabKey) => void;
  collapsed: boolean;
  onToggleCollapse: () => void;
  onSelectSpan: (span: SpanDTO) => void;
}

function DiagnosticCard({
  diag,
  kindLabel,
  onClick,
}: {
  diag: CompilerDiagnosticDTO;
  kindLabel: string;
  onClick: () => void;
}) {
  const isRuntime = diag.phase === "runtime";

  return (
    <button
      type="button"
      onClick={onClick}
      className={`w-full rounded-md border p-2.5 text-left transition-colors ${
        isRuntime
          ? "border-amber-500/35 bg-amber-500/5 hover:border-amber-400/60"
          : "border-rose-500/35 bg-rose-500/5 hover:border-rose-400/60"
      }`}
      title="Click to jump to offending source location"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span
            className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase ${
              isRuntime
                ? "bg-amber-500/20 text-amber-300"
                : "bg-rose-500/20 text-rose-300"
            }`}
          >
            {kindLabel}
          </span>
          <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-200">
            {diag.code}
          </span>
          <span className="text-xs font-semibold text-slate-100">
            {diag.category}
          </span>
        </div>
        <span className="font-mono text-[11px] text-slate-400">
          Line {diag.line}, Col {diag.column}
        </span>
      </div>

      <p className="mt-1 text-xs text-slate-200">{diag.message}</p>

      {diag.source_snippet && (
        <pre className="mt-1.5 overflow-x-auto rounded bg-slate-950/90 p-2 font-mono text-[11px] text-slate-300">
          {diag.source_snippet}
        </pre>
      )}

      <div className="mt-1.5 grid gap-1 text-[11px] text-slate-400 sm:grid-cols-2">
        <div>
          <span className="font-medium text-slate-300">Why: </span>
          {diag.explanation}
        </div>
        <div>
          <span className="font-medium text-emerald-300">Suggested Fix: </span>
          {diag.suggestion}
        </div>
      </div>
    </button>
  );
}

export function BottomDock({
  compileResult,
  activeTab,
  onSelectTab,
  collapsed,
  onToggleCollapse,
  onSelectSpan,
}: BottomDockProps) {
  const [copiedOutput, setCopiedOutput] = useState(false);

  const compileDiags = compileResult?.diagnostics ?? [];
  const runtimeError = compileResult?.execution.runtime_error ?? null;
  const totalDiags = compileDiags.length + (runtimeError ? 1 : 0);

  const handleCopyOutput = async () => {
    const out = compileResult?.execution.output ?? "";
    if (!out) return;
    try {
      await navigator.clipboard.writeText(out);
      setCopiedOutput(true);
      setTimeout(() => setCopiedOutput(false), 1500);
    } catch {
      // Ignore clipboard failure
    }
  };

  const renderExecutionStatusBadge = () => {
    if (!compileResult) {
      return (
        <span className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-400">
          Not Run
        </span>
      );
    }
    if (!compileResult.success) {
      return (
        <span className="inline-flex items-center gap-1 rounded bg-rose-500/15 px-2 py-0.5 text-[10px] font-medium text-rose-300">
          <XCircle className="h-3 w-3" />
          Compilation Failed (Execution Skipped)
        </span>
      );
    }
    if (compileResult.execution.status === "skipped") {
      return (
        <span className="inline-flex items-center gap-1 rounded bg-slate-800 px-2 py-0.5 text-[10px] font-medium text-slate-300">
          <PauseCircle className="h-3 w-3 text-amber-300" />
          Compiled — Execution Skipped
        </span>
      );
    }
    if (compileResult.execution.status === "runtime_error") {
      return (
        <span className="inline-flex items-center gap-1 rounded bg-amber-500/15 px-2 py-0.5 text-[10px] font-medium text-amber-300">
          <AlertOctagon className="h-3 w-3" />
          Compiled — Runtime Error ({runtimeError?.code ?? "RUNTIME"})
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 rounded bg-emerald-500/15 px-2 py-0.5 text-[10px] font-medium text-emerald-300">
        <CheckCircle2 className="h-3 w-3" />
        Compiled &amp; Executed
      </span>
    );
  };

  return (
    <section className="flex flex-col border-t border-slate-800 bg-slate-900/90">
      {/* Dock Header / Tabs */}
      <div className="flex items-center justify-between border-b border-slate-800 px-3 py-1">
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => {
              if (collapsed) onToggleCollapse();
              onSelectTab("diagnostics");
            }}
            className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium transition-colors ${
              activeTab === "diagnostics" && !collapsed
                ? "bg-slate-800 text-slate-100"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <AlertOctagon
              className={`h-3.5 w-3.5 ${
                totalDiags > 0 ? "text-rose-400" : "text-slate-500"
              }`}
            />
            <span>Diagnostics</span>
            <span
              className={`rounded-full px-1.5 py-0.2 text-[10px] font-semibold ${
                totalDiags > 0
                  ? "bg-rose-600 text-white"
                  : "bg-slate-800 text-slate-400"
              }`}
            >
              {totalDiags}
            </span>
          </button>

          <button
            type="button"
            onClick={() => {
              if (collapsed) onToggleCollapse();
              onSelectTab("console");
            }}
            className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium transition-colors ${
              activeTab === "console" && !collapsed
                ? "bg-slate-800 text-slate-100"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <Terminal className="h-3.5 w-3.5 text-emerald-400" />
            <span>Execution Console</span>
          </button>

          <div className="ml-2 hidden sm:block">
            {renderExecutionStatusBadge()}
          </div>
        </div>

        <button
          type="button"
          onClick={onToggleCollapse}
          title={collapsed ? "Expand bottom panel" : "Collapse bottom panel"}
          className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
        >
          {collapsed ? (
            <ChevronUp className="h-4 w-4" />
          ) : (
            <ChevronDown className="h-4 w-4" />
          )}
        </button>
      </div>

      {/* Dock Body */}
      {!collapsed && (
        <div className="h-56 overflow-y-auto bg-slate-950/90 p-3">
          {activeTab === "diagnostics" ? (
            !compileResult ? (
              <div className="flex h-full items-center justify-center text-xs text-slate-500">
                Run compilation to inspect lexical, syntax, semantic, codegen, and
                runtime diagnostics.
              </div>
            ) : totalDiags === 0 ? (
              <div className="flex h-full items-center justify-center gap-2 text-xs text-emerald-400">
                <CheckCircle2 className="h-4 w-4" />
                Zero compilation or runtime errors detected across all six phases.
              </div>
            ) : (
              <div className="space-y-3">
                {compileDiags.length > 0 && (
                  <div className="space-y-2">
                    <h3 className="text-[11px] font-semibold uppercase tracking-wider text-rose-300">
                      Compile-Time Diagnostics ({compileDiags.length})
                    </h3>
                    {compileDiags.map((diag) => (
                      <DiagnosticCard
                        key={diag.id}
                        diag={diag}
                        kindLabel={`${diag.phase} • ${diag.severity}`}
                        onClick={() =>
                          onSelectSpan({
                            line: diag.line,
                            column: diag.column,
                            end_line: diag.end_line,
                            end_column: diag.end_column,
                          })
                        }
                      />
                    ))}
                  </div>
                )}

                {runtimeError && (
                  <div className="space-y-2">
                    <h3 className="text-[11px] font-semibold uppercase tracking-wider text-amber-300">
                      Runtime Trap (LensVM)
                    </h3>
                    <DiagnosticCard
                      diag={runtimeError}
                      kindLabel="runtime trap"
                      onClick={() =>
                        onSelectSpan({
                          line: runtimeError.line,
                          column: runtimeError.column,
                          end_line: runtimeError.end_line,
                          end_column: runtimeError.end_column,
                        })
                      }
                    />
                  </div>
                )}
              </div>
            )
          ) : !compileResult ? (
            <div className="flex h-full items-center justify-center text-xs text-slate-500">
              LensVM output will appear here after compilation and execution.
            </div>
          ) : (
            <div className="flex h-full flex-col gap-2">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  {renderExecutionStatusBadge()}
                  {compileResult.execution.exit_code !== null && (
                    <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[11px] text-slate-200">
                      exit_code = {compileResult.execution.exit_code}
                    </span>
                  )}
                  {compileResult.execution.executed && (
                    <>
                      <span className="font-mono text-[11px] text-slate-400">
                        steps: {compileResult.execution.steps_executed}
                      </span>
                      <span className="font-mono text-[11px] text-slate-400">
                        time: {compileResult.execution.duration_ms.toFixed(2)}ms
                      </span>
                    </>
                  )}
                </div>

                {compileResult.execution.output && (
                  <button
                    type="button"
                    onClick={handleCopyOutput}
                    className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300 hover:bg-slate-700"
                  >
                    {copiedOutput ? (
                      <>
                        <Check className="h-3 w-3 text-emerald-400" />
                        Copied
                      </>
                    ) : (
                      <>
                        <Copy className="h-3 w-3" />
                        Copy Output
                      </>
                    )}
                  </button>
                )}
              </div>

              {!compileResult.success ? (
                <div className="rounded border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200">
                  Compilation halted at{" "}
                  <strong className="uppercase">
                    {compileResult.failed_phase}
                  </strong>{" "}
                  phase. LensVM execution did not run.
                </div>
              ) : compileResult.execution.status === "skipped" ? (
                <div className="rounded border border-slate-800 bg-slate-900/60 p-3 text-xs text-slate-400">
                  All six compiler phases succeeded, and LensVM execution was
                  skipped (`Run VM` is disabled).
                </div>
              ) : (
                <div className="flex min-h-0 flex-1 flex-col gap-2">
                  <pre className="min-h-0 flex-1 overflow-auto rounded border border-slate-800 bg-[#070b14] p-2.5 font-mono text-xs text-emerald-300">
                    {compileResult.execution.output || "(no stdout emitted)"}
                  </pre>
                  {runtimeError && (
                    <div className="rounded border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
                      <strong className="font-mono">{runtimeError.code}</strong>:{" "}
                      {runtimeError.message} (Line {runtimeError.line}, Col{" "}
                      {runtimeError.column})
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
