import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, ChevronDown, ChevronRight, Layers, X } from "lucide-react";
import {
  compileSource,
  fetchHealth,
  fetchSampleById,
  fetchSamples,
} from "./api/client";
import { BottomDock, type BottomTabKey } from "./components/BottomDock";
import { CodeEditorPane } from "./components/CodeEditorPane";
import { HeaderBar, type WorkspaceView } from "./components/HeaderBar";
import {
  PhaseInspector,
  type InspectorTabKey,
} from "./components/PhaseInspector";
import { SampleExplorer } from "./components/SampleExplorer";
import { TestLabView } from "./components/TestLabView";
import type {
  CompileResponse,
  CompilerPhaseKey,
  HealthResponse,
  SampleProgramDTO,
  SpanDTO,
} from "./types/compiler";

const PHASE_TO_INSPECTOR_TAB: Record<CompilerPhaseKey, InspectorTabKey> = {
  lexical: "tokens",
  syntax: "ast",
  semantic: "symbols",
  ir_generation: "tac",
  optimization: "optimized",
  target_codegen: "asm",
};

const STARTER_FALLBACK_SOURCE = `// Welcome to NovaLang (LensC IDE)
int main() {
    print("Hello, NovaLang!");
    return 0;
}
`;

export default function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);

  const [samples, setSamples] = useState<SampleProgramDTO[]>([]);
  const [samplesLoading, setSamplesLoading] = useState<boolean>(true);
  const [samplesError, setSamplesError] = useState<string | null>(null);

  const [selectedSampleId, setSelectedSampleId] = useState<string | null>(null);
  const [loadingSampleId, setLoadingSampleId] = useState<string | null>(null);
  const [loadedSampleSource, setLoadedSampleSource] = useState<string | null>(
    null
  );

  const [source, setSource] = useState<string>("");
  const [optimizeEnabled, setOptimizeEnabled] = useState<boolean>(true);
  const [executeEnabled, setExecuteEnabled] = useState<boolean>(true);

  const [isCompiling, setIsCompiling] = useState<boolean>(false);
  const [compileResult, setCompileResult] = useState<CompileResponse | null>(
    null
  );
  const [bannerError, setBannerError] = useState<string | null>(null);

  const [activeInspectorTab, setActiveInspectorTab] =
    useState<InspectorTabKey>("tokens");
  const [compilationDetailsOpen, setCompilationDetailsOpen] =
    useState<boolean>(false);
  const [activeBottomTab, setActiveBottomTab] =
    useState<BottomTabKey>("console");
  const [explorerCollapsed, setExplorerCollapsed] = useState<boolean>(false);
  const [bottomCollapsed, setBottomCollapsed] = useState<boolean>(false);
  const [focusSpan, setFocusSpan] = useState<SpanDTO | null>(null);
  const [activeView, setActiveView] = useState<WorkspaceView>("ide");

  const hasUserEditedRef = useRef<boolean>(false);
  const isCompilingRef = useRef<boolean>(false);
  const latestCompileStateRef = useRef({
    source,
    optimizeEnabled,
    executeEnabled,
  });

  latestCompileStateRef.current = {
    source,
    optimizeEnabled,
    executeEnabled,
  };

  const activeSample = useMemo(
    () => samples.find((s) => s.id === selectedSampleId) ?? null,
    [samples, selectedSampleId]
  );

  const isModified = useMemo(() => {
    if (selectedSampleId === null || loadedSampleSource === null) {
      return false;
    }
    return source !== loadedSampleSource;
  }, [selectedSampleId, loadedSampleSource, source]);

  const compilationDetailsBadge = useMemo(() => {
    if (!compileResult) {
      return (
        <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[10px] text-slate-400">
          Not compiled
        </span>
      );
    }
    if (compileResult.success) {
      const passedCount = compileResult.phases.filter(
        (p) => p.status === "passed"
      ).length;
      return (
        <span className="rounded bg-emerald-500/15 px-2 py-0.5 font-mono text-[10px] font-medium text-emerald-300">
          {passedCount}/{compileResult.phases.length} phases •{" "}
          {compileResult.total_duration_ms.toFixed(2)} ms
        </span>
      );
    }
    const failedPhase = compileResult.phases.find((p) => p.status === "failed");
    return (
      <span className="rounded bg-rose-500/15 px-2 py-0.5 font-mono text-[10px] font-medium text-rose-300">
        {failedPhase ? `Stopped at ${failedPhase.title}` : "Compilation failed"} •{" "}
        {compileResult.total_duration_ms.toFixed(2)} ms
      </span>
    );
  }, [compileResult]);

  const loadHealth = useCallback(async () => {
    try {
      const data = await fetchHealth();
      setHealth(data);
      setHealthError(null);
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Backend health check failed";
      setHealthError(message);
      setHealth(null);
    }
  }, []);

  const handleSelectSample = useCallback(async (sampleId: string) => {
    setLoadingSampleId(sampleId);
    setBannerError(null);
    try {
      const sample = await fetchSampleById(sampleId);
      setSamples((prev) =>
        prev.map((item) => (item.id === sample.id ? sample : item))
      );
      setSelectedSampleId(sample.id);
      setLoadedSampleSource(sample.source);
      setSource(sample.source);
      hasUserEditedRef.current = false;
      setCompileResult(null);
      setFocusSpan(null);
    } catch (err) {
      const message =
        err instanceof Error
          ? err.message
          : `Failed to load sample '${sampleId}'`;
      setBannerError(message);
    } finally {
      setLoadingSampleId(null);
    }
  }, []);

  const loadSamplesList = useCallback(async () => {
    setSamplesLoading(true);
    setSamplesError(null);
    try {
      const data = await fetchSamples();
      setSamples(data.samples);

      if (!hasUserEditedRef.current && data.samples.length > 0) {
        const defaultSample =
          data.samples.find((s) => s.id === "hello-world") ?? data.samples[0];
        const fullSample = await fetchSampleById(defaultSample.id);
        if (!hasUserEditedRef.current) {
          setSelectedSampleId(fullSample.id);
          setLoadedSampleSource(fullSample.source);
          setSource(fullSample.source);
          setCompileResult(null);
        }
      }
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Failed to load sample registry";
      setSamplesError(message);
      if (!hasUserEditedRef.current) {
        setSource((prev) => (prev ? prev : STARTER_FALLBACK_SOURCE));
      }
    } finally {
      setSamplesLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadHealth();
    void loadSamplesList();
  }, [loadHealth, loadSamplesList]);

  const handleSourceChange = useCallback((nextValue: string) => {
    hasUserEditedRef.current = true;
    setSource(nextValue);
  }, []);

  const handleClearSource = useCallback(() => {
    hasUserEditedRef.current = true;
    setSource("");
  }, []);

  const handleCompile = useCallback(async () => {
    if (isCompilingRef.current) {
      return;
    }
    const {
      source: currentSource,
      optimizeEnabled: opt,
      executeEnabled: exec,
    } = latestCompileStateRef.current;

    isCompilingRef.current = true;
    setIsCompiling(true);
    setBannerError(null);

    try {
      const result = await compileSource({
        source: currentSource,
        execute: exec,
        optimization_enabled: opt,
      });

      // Stale results and markers are completely replaced atomically.
      setCompileResult(result);
      setBottomCollapsed(false);

      if (!result.success) {
        setActiveBottomTab("diagnostics");
        const failedPhase = result.phases.find((p) => p.status === "failed");
        if (failedPhase) {
          setActiveInspectorTab(PHASE_TO_INSPECTOR_TAB[failedPhase.phase]);
        }
      } else if (result.execution.runtime_error) {
        setActiveBottomTab("diagnostics");
      } else {
        setActiveBottomTab("console");
      }
    } catch (err) {
      // Preserve previous compileResult on network/HTTP failures.
      const message =
        err instanceof Error
          ? err.message
          : "Compilation request failed due to a network or server error.";
      setBannerError(message);
    } finally {
      isCompilingRef.current = false;
      setIsCompiling(false);
    }
  }, []);

  const handleSelectSpan = useCallback((span: SpanDTO) => {
    setFocusSpan({ ...span });
  }, []);

  const handleOpenTestSourceInIde = useCallback((testSource: string) => {
    setSelectedSampleId(null);
    setLoadedSampleSource(null);
    setSource(testSource);
    hasUserEditedRef.current = true;
    setCompileResult(null);
    setFocusSpan(null);
    setActiveView("ide");
  }, []);

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-slate-950 text-slate-100 antialiased">
      <HeaderBar
        activeView={activeView}
        onChangeView={setActiveView}
        health={health}
        healthError={healthError}
        onRetryHealth={() => {
          void loadHealth();
        }}
        samples={samples}
        selectedSampleId={selectedSampleId}
        isModified={isModified}
        onSelectSample={(id) => {
          void handleSelectSample(id);
        }}
        optimizeEnabled={optimizeEnabled}
        onToggleOptimize={setOptimizeEnabled}
        executeEnabled={executeEnabled}
        onToggleExecute={setExecuteEnabled}
        isCompiling={isCompiling}
        onCompile={() => {
          void handleCompile();
        }}
      />

      {activeView === "ide" && bannerError && (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 border-b border-rose-500/30 bg-rose-950/60 px-4 py-1.5 text-xs text-rose-200"
        >
          <div className="flex items-center gap-2 min-w-0">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-rose-400" />
            <span className="truncate font-medium">{bannerError}</span>
            {compileResult && (
              <span className="hidden sm:inline text-rose-300/75">
                — Showing last successful compiler response below.
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={() => setBannerError(null)}
            className="rounded p-0.5 text-rose-300 hover:bg-rose-900/60 hover:text-rose-100"
            title="Dismiss notification"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      <div
        className={
          activeView === "ide" ? "flex min-h-0 flex-1 overflow-hidden" : "hidden"
        }
      >
        <SampleExplorer
          samples={samples}
          loading={samplesLoading}
          error={samplesError}
          selectedSampleId={selectedSampleId}
          loadingSampleId={loadingSampleId}
          isModified={isModified}
          collapsed={explorerCollapsed}
          onToggleCollapse={() => setExplorerCollapsed((c) => !c)}
          onSelectSample={(id) => {
            void handleSelectSample(id);
          }}
          onRetryFetch={() => {
            void loadSamplesList();
          }}
        />

        <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
          <div className="flex min-h-0 flex-1 flex-col lg:flex-row overflow-hidden">
            <div
              className={`flex min-h-[260px] flex-1 flex-col overflow-hidden ${
                compilationDetailsOpen
                  ? "border-b border-slate-800 lg:basis-1/2 lg:border-b-0 lg:border-r"
                  : ""
              }`}
            >
              <CodeEditorPane
                source={source}
                onChange={handleSourceChange}
                onCompileShortcut={() => {
                  void handleCompile();
                }}
                compileResult={compileResult}
                activeSampleTitle={activeSample?.title ?? null}
                isModified={isModified}
                focusSpan={focusSpan}
                onClearSource={handleClearSource}
              />
            </div>

            {compilationDetailsOpen && (
              <aside
                aria-label="Compilation Details"
                className="flex min-h-[240px] flex-1 basis-1/2 flex-col overflow-hidden bg-slate-950"
              >
                <div className="flex items-center justify-between gap-2 border-b border-slate-800 bg-slate-900/80 px-3 py-1.5">
                  <div className="flex min-w-0 items-center gap-2">
                    <Layers className="h-3.5 w-3.5 shrink-0 text-sky-400" />
                    <span className="text-xs font-semibold text-slate-200">
                      Compilation Details
                    </span>
                    <span className="hidden truncate text-[11px] text-slate-400 sm:inline">
                      Phase Inspector
                    </span>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    {compilationDetailsBadge}
                    <button
                      type="button"
                      onClick={() => setCompilationDetailsOpen(false)}
                      aria-expanded={true}
                      className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800/80 px-2 py-0.5 text-[11px] font-medium text-slate-300 transition-colors hover:border-slate-600 hover:bg-slate-800 hover:text-white"
                      title="Collapse Compilation Details"
                    >
                      <ChevronDown className="h-3.5 w-3.5" />
                      <span>Hide</span>
                    </button>
                  </div>
                </div>

                <PhaseInspector
                  compileResult={compileResult}
                  activeTab={activeInspectorTab}
                  onSelectTab={setActiveInspectorTab}
                  onSelectSpan={handleSelectSpan}
                />
              </aside>
            )}
          </div>

          {!compilationDetailsOpen && (
            <div className="border-t border-slate-800 bg-slate-900/75 px-3 py-1.5">
              <button
                type="button"
                onClick={() => setCompilationDetailsOpen(true)}
                aria-expanded={false}
                className="group flex w-full items-center justify-between gap-3 text-left"
              >
                <div className="flex min-w-0 items-center gap-2">
                  <ChevronRight className="h-3.5 w-3.5 shrink-0 text-slate-400 transition-colors group-hover:text-sky-300" />
                  <Layers className="h-3.5 w-3.5 shrink-0 text-sky-400" />
                  <span className="text-xs font-semibold text-slate-200 group-hover:text-white">
                    Compilation Details
                  </span>
                  <span className="hidden truncate text-[11px] text-slate-400 sm:inline">
                    Phase Inspector — Tokens, AST, Symbol Table, Original TAC,
                    Optimized TAC &amp; LensASM
                  </span>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  {compilationDetailsBadge}
                  <span className="rounded border border-slate-700/80 bg-slate-800/80 px-2 py-0.5 text-[11px] font-medium text-slate-300 transition-colors group-hover:border-sky-500/50 group-hover:text-sky-200">
                    Inspect Phases
                  </span>
                </div>
              </button>
            </div>
          )}

          <BottomDock
            compileResult={compileResult}
            activeTab={activeBottomTab}
            onSelectTab={setActiveBottomTab}
            collapsed={bottomCollapsed}
            onToggleCollapse={() => setBottomCollapsed((c) => !c)}
            onSelectSpan={handleSelectSpan}
          />
        </div>
      </div>

      {activeView === "test-lab" && (
        <TestLabView onOpenSourceInIde={handleOpenTestSourceInIde} />
      )}
    </div>
  );
}
