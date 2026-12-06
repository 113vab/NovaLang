import {
  AlertTriangle,
  CheckCircle2,
  Code2,
  Cpu,
  FlaskConical,
  Loader2,
  Play,
  RefreshCw,
} from "lucide-react";
import type { HealthResponse, SampleProgramDTO } from "../types/compiler";

export type WorkspaceView = "ide" | "test-lab";

interface HeaderBarProps {
  activeView: WorkspaceView;
  onChangeView: (view: WorkspaceView) => void;
  health: HealthResponse | null;
  healthError: string | null;
  onRetryHealth: () => void;
  samples: SampleProgramDTO[];
  selectedSampleId: string | null;
  isModified: boolean;
  onSelectSample: (sampleId: string) => void;
  optimizeEnabled: boolean;
  onToggleOptimize: (enabled: boolean) => void;
  executeEnabled: boolean;
  onToggleExecute: (enabled: boolean) => void;
  isCompiling: boolean;
  onCompile: () => void;
}

export function HeaderBar({
  activeView,
  onChangeView,
  health,
  healthError,
  onRetryHealth,
  samples,
  selectedSampleId,
  isModified,
  onSelectSample,
  optimizeEnabled,
  onToggleOptimize,
  executeEnabled,
  onToggleExecute,
  isCompiling,
  onCompile,
}: HeaderBarProps) {
  const validSamples = samples.filter((s) => s.is_valid);
  const invalidSamples = samples.filter((s) => !s.is_valid);

  return (
    <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-slate-900/95 px-4 py-2">
      {/* Brand + Language Badge */}
      <div className="flex items-center gap-3">
        <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-sky-500/15 text-sky-400 ring-1 ring-sky-500/35">
          <Cpu className="h-4 w-4" />
        </div>
        <div className="flex items-center gap-2.5">
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-sm font-semibold tracking-wide text-slate-100">
                NovaLang
              </h1>
              <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] font-medium text-sky-300 ring-1 ring-slate-700">
                LensC
              </span>
            </div>
            <p className="text-[11px] text-slate-400">
              Six-Phase Visual Compiler &amp; Error Detection System
            </p>
          </div>
        </div>

        {/* Workspace Navigation Switch */}
        <nav
          aria-label="Workspace Navigation"
          className="ml-2 flex items-center gap-1 rounded-md border border-slate-800 bg-slate-950 p-0.5 text-xs"
        >
          <button
            type="button"
            onClick={() => onChangeView("ide")}
            className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 font-medium transition-colors ${
              activeView === "ide"
                ? "bg-slate-800 text-slate-100 shadow-sm"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <Code2 className="h-3.5 w-3.5 text-sky-400" />
            <span>IDE Workspace</span>
          </button>
          <button
            type="button"
            onClick={() => onChangeView("test-lab")}
            className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 font-medium transition-colors ${
              activeView === "test-lab"
                ? "bg-slate-800 text-slate-100 shadow-sm"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <FlaskConical className="h-3.5 w-3.5 text-emerald-400" />
            <span>Test Lab</span>
          </button>
        </nav>
      </div>

      {/* Controls: Sample Selector, Options, Compile Button, Backend Status */}
      <div className="flex flex-wrap items-center gap-2.5">
        {activeView === "ide" && (
          <>
            <div className="flex items-center gap-1.5">
              <label
                htmlFor="sample-select"
                className="hidden text-[11px] font-medium text-slate-400 md:inline"
              >
                Sample:
              </label>
              <select
                id="sample-select"
                value={selectedSampleId ?? ""}
                onChange={(e) => {
                  if (e.target.value) {
                    onSelectSample(e.target.value);
                  }
                }}
                className="max-w-[210px] rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-sky-500 focus:outline-none"
                title="Load a curated LensC sample program"
              >
                <option value="" disabled>
                  Select sample...
                </option>
                {validSamples.length > 0 && (
                  <optgroup label="Valid LensC Programs">
                    {validSamples.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.title}
                      </option>
                    ))}
                  </optgroup>
                )}
                {invalidSamples.length > 0 && (
                  <optgroup label="Error & Runtime Trap Demos">
                    {invalidSamples.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.title}
                      </option>
                    ))}
                  </optgroup>
                )}
              </select>
              {isModified && (
                <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-medium text-amber-300 ring-1 ring-amber-500/30">
                  Edited
                </span>
              )}
            </div>

            <label
              className="flex cursor-pointer items-center gap-1.5 rounded border border-slate-800 bg-slate-950/70 px-2.5 py-1.5 text-xs text-slate-300 hover:border-slate-700"
              title="Enable Phase 5 Constant Folding, Propagation, DCE, and CFG Unreachable Elimination"
            >
              <input
                type="checkbox"
                checked={optimizeEnabled}
                onChange={(e) => onToggleOptimize(e.target.checked)}
                className="h-3.5 w-3.5 rounded border-slate-600 bg-slate-900 text-sky-500 focus:ring-0"
              />
              <span>Optimize</span>
            </label>

            <label
              className="flex cursor-pointer items-center gap-1.5 rounded border border-slate-800 bg-slate-950/70 px-2.5 py-1.5 text-xs text-slate-300 hover:border-slate-700"
              title="Execute compiled LensASM inside controlled LensVM"
            >
              <input
                type="checkbox"
                checked={executeEnabled}
                onChange={(e) => onToggleExecute(e.target.checked)}
                className="h-3.5 w-3.5 rounded border-slate-600 bg-slate-900 text-emerald-500 focus:ring-0"
              />
              <span>Run VM</span>
            </label>

            <button
              type="button"
              onClick={onCompile}
              disabled={isCompiling}
              title="Compile source (Ctrl+Enter)"
              className="inline-flex items-center gap-1.5 rounded bg-sky-600 px-3.5 py-1.5 text-xs font-semibold text-white shadow-sm transition-colors hover:bg-sky-500 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isCompiling ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Compiling...
                </>
              ) : (
                <>
                  <Play className="h-3.5 w-3.5 fill-current" />
                  Compile
                  <kbd className="ml-1 hidden rounded bg-sky-700/80 px-1 py-0.5 font-mono text-[10px] text-sky-100 xl:inline">
                    Ctrl+↵
                  </kbd>
                </>
              )}
            </button>
          </>
        )}

        {/* Backend Connection Status */}
        {health ? (
          <span
            className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/10 px-2.5 py-1 text-[11px] font-medium text-emerald-400 ring-1 ring-emerald-500/30"
            title={`${health.engine} v${health.version} (${health.language}) connected`}
          >
            <CheckCircle2 className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">Connected</span>
          </span>
        ) : (
          <button
            type="button"
            onClick={onRetryHealth}
            title={healthError ? `${healthError} — Click to retry` : "Checking backend..."}
            className="inline-flex items-center gap-1.5 rounded-full bg-rose-500/10 px-2.5 py-1 text-[11px] font-medium text-rose-300 ring-1 ring-rose-500/30 hover:bg-rose-500/20"
          >
            <AlertTriangle className="h-3.5 w-3.5" />
            <span>{healthError ? "Backend Offline" : "Connecting..."}</span>
            <RefreshCw className="h-3 w-3" />
          </button>
        )}
      </div>
    </header>
  );
}
