import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertOctagon,
  CheckCircle2,
  Circle,
  Code2,
  FlaskConical,
  Loader2,
  Play,
  RefreshCw,
  RotateCcw,
  Search,
  Square,
  XCircle,
} from "lucide-react";
import { fetchTestLabSuites, runTestLab } from "../api/client";
import type {
  TestCaseMetadataDTO,
  TestCaseResultDTO,
  TestSuiteMetadataDTO,
  TestSuiteSummaryDTO,
} from "../types/compiler";

interface TestLabViewProps {
  onOpenSourceInIde: (source: string) => void;
}

type RunPhaseState = "idle" | "running" | "completed" | "stopped" | "error";
type StatusFilter = "all" | "passed" | "failed" | "pending";

const CATEGORY_OPTIONS = [
  "all",
  "unit",
  "negative",
  "boundary",
  "safety",
  "equivalence",
  "integration",
  "gating",
] as const;

export function TestLabView({ onOpenSourceInIde }: TestLabViewProps) {
  const [suites, setSuites] = useState<TestSuiteMetadataDTO[]>([]);
  const [loadingCatalog, setLoadingCatalog] = useState<boolean>(true);
  const [catalogError, setCatalogError] = useState<string | null>(null);

  const [selectedSuiteId, setSelectedSuiteId] = useState<string>("all");
  const [selectedTestId, setSelectedTestId] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");

  const [runState, setRunState] = useState<RunPhaseState>("idle");
  const [runningSuiteId, setRunningSuiteId] = useState<string | null>(null);
  const [lastRunTarget, setLastRunTarget] = useState<string>("all");
  const [runError, setRunError] = useState<string | null>(null);

  const [resultsById, setResultsById] = useState<
    Record<string, TestCaseResultDTO>
  >({});
  const [summariesBySuite, setSummariesBySuite] = useState<
    Record<string, TestSuiteSummaryDTO>
  >({});
  const [totalRunDurationMs, setTotalRunDurationMs] = useState<number>(0);

  const abortControllerRef = useRef<AbortController | null>(null);

  const loadSuites = useCallback(async () => {
    setLoadingCatalog(true);
    setCatalogError(null);
    try {
      const data = await fetchTestLabSuites();
      setSuites(data.suites);
      const firstCase = data.suites[0]?.tests[0] ?? null;
      setSelectedTestId((prev) => prev ?? firstCase?.id ?? null);
    } catch (err) {
      setCatalogError(
        err instanceof Error ? err.message : "Failed to fetch Test Lab suites"
      );
    } finally {
      setLoadingCatalog(false);
    }
  }, []);

  useEffect(() => {
    void loadSuites();
    return () => {
      abortControllerRef.current?.abort();
    };
  }, [loadSuites]);

  const allCases = useMemo<TestCaseMetadataDTO[]>(
    () => suites.flatMap((s) => s.tests),
    [suites]
  );

  const executeSuites = useCallback(
    async (targetSuiteIds: string[], label: string) => {
      if (targetSuiteIds.length === 0) return;

      abortControllerRef.current?.abort();
      const controller = new AbortController();
      abortControllerRef.current = controller;

      setRunState("running");
      setLastRunTarget(label);
      setRunError(null);

      // Clear previous results only for the suites being executed now
      setResultsById((prev) => {
        if (targetSuiteIds.length === suites.length) return {};
        const next = { ...prev };
        for (const c of allCases) {
          if (targetSuiteIds.includes(c.suite_id)) {
            delete next[c.id];
          }
        }
        return next;
      });
      setSummariesBySuite((prev) => {
        if (targetSuiteIds.length === suites.length) return {};
        const next = { ...prev };
        for (const sid of targetSuiteIds) {
          delete next[sid];
        }
        return next;
      });
      if (targetSuiteIds.length === suites.length) {
        setTotalRunDurationMs(0);
      }

      const batchStart = performance.now();

      try {
        for (const sid of targetSuiteIds) {
          if (controller.signal.aborted) {
            setRunState("stopped");
            return;
          }
          setRunningSuiteId(sid);
          const response = await runTestLab(
            { suite_ids: [sid] },
            controller.signal
          );
          if (controller.signal.aborted) {
            setRunState("stopped");
            return;
          }
          setResultsById((prev) => {
            const next = { ...prev };
            for (const r of response.results) {
              next[r.id] = r;
            }
            return next;
          });
          setSummariesBySuite((prev) => {
            const next = { ...prev };
            for (const sm of response.suite_summaries) {
              next[sm.suite_id] = sm;
            }
            return next;
          });
        }
        setTotalRunDurationMs(
          Math.round((performance.now() - batchStart) * 100) / 100
        );
        setRunState("completed");
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          setRunState("stopped");
        } else {
          setRunError(
            err instanceof Error ? err.message : "Test Lab execution failed"
          );
          setRunState("error");
        }
      } finally {
        setRunningSuiteId(null);
      }
    },
    [allCases, suites.length]
  );

  const handleRunAll = () => {
    void executeSuites(
      suites.map((s) => s.id),
      "all"
    );
  };

  const handleRunSelectedSuite = () => {
    const targetId =
      selectedSuiteId === "all" ? suites[0]?.id : selectedSuiteId;
    if (!targetId) return;
    setSelectedSuiteId(targetId);
    void executeSuites([targetId], targetId);
  };

  const handleRunAgain = () => {
    if (lastRunTarget === "all") {
      handleRunAll();
      return;
    }
    void executeSuites([lastRunTarget], lastRunTarget);
  };

  const handleStopRun = () => {
    abortControllerRef.current?.abort();
  };

  const filteredCases = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return allCases.filter((tc) => {
      if (selectedSuiteId !== "all" && tc.suite_id !== selectedSuiteId) {
        return false;
      }
      if (categoryFilter !== "all" && tc.category !== categoryFilter) {
        return false;
      }
      const res = resultsById[tc.id];
      if (statusFilter === "passed" && res?.status !== "passed") return false;
      if (statusFilter === "failed" && res?.status !== "failed") return false;
      if (statusFilter === "pending" && res !== undefined) return false;
      if (!q) return true;
      return (
        tc.title.toLowerCase().includes(q) ||
        tc.id.toLowerCase().includes(q) ||
        tc.description.toLowerCase().includes(q) ||
        (res?.diagnostic_code?.toLowerCase().includes(q) ?? false)
      );
    });
  }, [
    allCases,
    selectedSuiteId,
    categoryFilter,
    statusFilter,
    searchQuery,
    resultsById,
  ]);

  const totalCatalogCount = allCases.length;
  const executedList = Object.values(resultsById);
  const passedCount = executedList.filter((r) => r.status === "passed").length;
  const failedCount = executedList.filter((r) => r.status === "failed").length;
  const passRate =
    executedList.length > 0
      ? Math.round((passedCount / executedList.length) * 1000) / 10
      : 0;

  const activeCase =
    allCases.find((c) => c.id === selectedTestId) ?? filteredCases[0] ?? null;
  const activeResult = activeCase ? resultsById[activeCase.id] : undefined;

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden bg-slate-950 text-slate-100">
      {/* Test Lab Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-slate-900/90 px-4 py-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <div className="mr-2 flex items-center gap-2">
            <FlaskConical className="h-4 w-4 text-emerald-400" />
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
              Six-Phase Compiler Test Lab
            </h2>
          </div>

          <button
            type="button"
            onClick={handleRunAll}
            disabled={runState === "running" || suites.length === 0}
            className="inline-flex items-center gap-1.5 rounded bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-emerald-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {runState === "running" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Play className="h-3.5 w-3.5 fill-current" />
            )}
            Run All Tests
          </button>

          <button
            type="button"
            onClick={handleRunSelectedSuite}
            disabled={runState === "running" || suites.length === 0}
            className="inline-flex items-center gap-1.5 rounded border border-sky-500/40 bg-sky-500/15 px-3 py-1.5 text-xs font-medium text-sky-200 transition-colors hover:bg-sky-500/25 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Play className="h-3 w-3" />
            Run Selected Suite
          </button>

          <button
            type="button"
            onClick={handleRunAgain}
            disabled={runState === "running" || executedList.length === 0}
            className="inline-flex items-center gap-1.5 rounded border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Run Again
          </button>

          <button
            type="button"
            onClick={handleStopRun}
            disabled={runState !== "running"}
            className="inline-flex items-center gap-1.5 rounded border border-rose-500/40 bg-rose-500/15 px-2.5 py-1.5 text-xs font-medium text-rose-300 hover:bg-rose-500/25 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Square className="h-3 w-3 fill-current" />
            Stop Test Run
          </button>
        </div>

        {/* Filter Controls */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1 rounded border border-slate-800 bg-slate-950 p-0.5 text-[11px]">
            {(["all", "passed", "failed", "pending"] as const).map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => setStatusFilter(st)}
                className={`rounded px-2 py-0.5 capitalize ${
                  statusFilter === st
                    ? "bg-slate-800 font-semibold text-white"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {st}
              </button>
            ))}
          </div>

          <select
            aria-label="Filter by test category"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200 focus:border-sky-500 focus:outline-none"
          >
            {CATEGORY_OPTIONS.map((cat) => (
              <option key={cat} value={cat}>
                {cat === "all" ? "All Categories" : `Category: ${cat}`}
              </option>
            ))}
          </select>

          <div className="relative">
            <Search className="pointer-events-none absolute left-2 top-1.5 h-3.5 w-3.5 text-slate-500" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Filter tests..."
              className="w-40 rounded border border-slate-800 bg-slate-950 py-1 pl-7 pr-2 text-xs text-slate-200 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
            />
          </div>
        </div>
      </div>

      {/* Overall Summary Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-slate-900/50 px-4 py-2 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          {runState === "idle" && (
            <span className="inline-flex items-center gap-1.5 rounded bg-slate-800 px-2 py-0.5 font-mono text-[11px] text-slate-300">
              <Circle className="h-3 w-3 text-slate-400" />
              READY ({totalCatalogCount} tests across {suites.length} suites)
            </span>
          )}
          {runState === "running" && (
            <span className="inline-flex items-center gap-1.5 rounded bg-sky-500/15 px-2 py-0.5 font-mono text-[11px] text-sky-300 ring-1 ring-sky-500/30">
              <Loader2 className="h-3 w-3 animate-spin" />
              RUNNING {runningSuiteId ?? "..."}
            </span>
          )}
          {runState === "completed" && failedCount === 0 && (
            <span className="inline-flex items-center gap-1.5 rounded bg-emerald-500/15 px-2 py-0.5 font-mono text-[11px] font-semibold text-emerald-300 ring-1 ring-emerald-500/30">
              <CheckCircle2 className="h-3.5 w-3.5" />
              ALL PASSED ({passedCount}/{executedList.length})
            </span>
          )}
          {runState === "completed" && failedCount > 0 && (
            <span className="inline-flex items-center gap-1.5 rounded bg-rose-500/15 px-2 py-0.5 font-mono text-[11px] font-semibold text-rose-300 ring-1 ring-rose-500/30">
              <XCircle className="h-3.5 w-3.5" />
              {failedCount} FAILED ({passedCount}/{executedList.length} passed)
            </span>
          )}
          {runState === "stopped" && (
            <span className="inline-flex items-center gap-1.5 rounded bg-amber-500/15 px-2 py-0.5 font-mono text-[11px] text-amber-300 ring-1 ring-amber-500/30">
              <AlertOctagon className="h-3.5 w-3.5" />
              STOPPED BY USER ({executedList.length}/{totalCatalogCount} ran)
            </span>
          )}
          {runState === "error" && (
            <span className="inline-flex items-center gap-1.5 rounded bg-rose-500/15 px-2 py-0.5 font-mono text-[11px] text-rose-300">
              <XCircle className="h-3.5 w-3.5" />
              ERROR: {runError}
            </span>
          )}

          <div className="flex items-center gap-3 font-mono text-[11px] text-slate-400">
            <span>
              Passed: <strong className="text-emerald-300">{passedCount}</strong>
            </span>
            <span>
              Failed: <strong className="text-rose-300">{failedCount}</strong>
            </span>
            <span>
              Pending:{" "}
              <strong className="text-slate-300">
                {Math.max(0, totalCatalogCount - executedList.length)}
              </strong>
            </span>
            {executedList.length > 0 && (
              <span>
                Pass Rate: <strong className="text-sky-300">{passRate}%</strong>
              </span>
            )}
            {totalRunDurationMs > 0 && (
              <span>
                Duration:{" "}
                <strong className="text-slate-200">{totalRunDurationMs} ms</strong>
              </span>
            )}
          </div>
        </div>

        <div className="h-1.5 w-40 overflow-hidden rounded-full bg-slate-800">
          <div
            className={`h-full transition-all duration-200 ${
              failedCount > 0 ? "bg-rose-500" : "bg-emerald-500"
            }`}
            style={{
              width: `${
                totalCatalogCount > 0
                  ? Math.round((executedList.length / totalCatalogCount) * 100)
                  : 0
              }%`,
            }}
          />
        </div>
      </div>

      {/* Main 3-Pane Body */}
      {loadingCatalog ? (
        <div className="flex flex-1 items-center justify-center gap-2 text-xs text-slate-400">
          <Loader2 className="h-4 w-4 animate-spin text-sky-400" />
          Loading compiler test suites...
        </div>
      ) : catalogError ? (
        <div className="m-6 rounded-md border border-rose-500/30 bg-rose-950/30 p-4 text-xs text-rose-200">
          <p className="font-semibold">Failed to load Test Lab catalog</p>
          <p className="mt-1 text-rose-300/80">{catalogError}</p>
          <button
            type="button"
            onClick={() => void loadSuites()}
            className="mt-3 inline-flex items-center gap-1.5 rounded bg-rose-600 px-3 py-1 text-xs font-medium text-white hover:bg-rose-500"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Retry
          </button>
        </div>
      ) : (
        <div className="flex min-h-0 flex-1 overflow-hidden">
          {/* Left Rail: Suites */}
          <aside className="flex w-64 shrink-0 flex-col overflow-y-auto border-r border-slate-800 bg-slate-900/50 p-2">
            <button
              type="button"
              onClick={() => setSelectedSuiteId("all")}
              className={`mb-2 flex items-center justify-between rounded-md border px-3 py-2 text-left text-xs transition-colors ${
                selectedSuiteId === "all"
                  ? "border-sky-500/50 bg-sky-500/10 text-slate-100"
                  : "border-slate-800 bg-slate-950/60 text-slate-300 hover:border-slate-700"
              }`}
            >
              <span className="font-semibold">All Test Suites</span>
              <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                {totalCatalogCount}
              </span>
            </button>

            <div className="space-y-1.5">
              {suites.map((suite) => {
                const summary = summariesBySuite[suite.id];
                const isActive = selectedSuiteId === suite.id;
                const isRunningThis = runningSuiteId === suite.id;

                return (
                  <button
                    key={suite.id}
                    type="button"
                    onClick={() => setSelectedSuiteId(suite.id)}
                    className={`w-full rounded-md border p-2.5 text-left transition-colors ${
                      isActive
                        ? "border-sky-500/50 bg-sky-500/10"
                        : "border-slate-800/80 bg-slate-950/60 hover:border-slate-700 hover:bg-slate-900"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[10px] font-semibold uppercase text-sky-400">
                        {suite.code}
                      </span>
                      {isRunningThis ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin text-sky-400" />
                      ) : summary ? (
                        summary.failed === 0 ? (
                          <span className="inline-flex items-center gap-1 font-mono text-[10px] text-emerald-400">
                            <CheckCircle2 className="h-3 w-3" />
                            {summary.passed}/{summary.total}
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 font-mono text-[10px] text-rose-400">
                            <XCircle className="h-3 w-3" />
                            {summary.passed}/{summary.total}
                          </span>
                        )
                      ) : (
                        <span className="font-mono text-[10px] text-slate-500">
                          {suite.test_count} tests
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-xs font-medium text-slate-100">
                      {suite.title}
                    </p>
                    <p className="mt-0.5 line-clamp-2 text-[11px] text-slate-400">
                      {suite.description}
                    </p>
                  </button>
                );
              })}
            </div>
          </aside>

          {/* Center Pane: Test Case List */}
          <div className="flex min-w-0 flex-1 flex-col border-r border-slate-800 bg-slate-950">
            <div className="flex items-center justify-between border-b border-slate-800 bg-slate-900/40 px-3 py-2 text-xs">
              <span className="font-medium text-slate-300">
                Test Cases ({filteredCases.length})
              </span>
              <span className="font-mono text-[11px] text-slate-500">
                Click any test case to inspect assertions &amp; output
              </span>
            </div>

            <div className="min-h-0 flex-1 overflow-y-auto divide-y divide-slate-800/70">
              {filteredCases.length === 0 ? (
                <div className="py-12 text-center text-xs text-slate-500">
                  No test cases match the active filters.
                </div>
              ) : (
                filteredCases.map((tc) => {
                  const res = resultsById[tc.id];
                  const isSelected = activeCase?.id === tc.id;

                  return (
                    <button
                      key={tc.id}
                      type="button"
                      onClick={() => setSelectedTestId(tc.id)}
                      className={`flex w-full items-center justify-between gap-3 px-3 py-2.5 text-left transition-colors ${
                        isSelected
                          ? "bg-sky-500/10"
                          : "hover:bg-slate-900/70"
                      }`}
                    >
                      <div className="flex min-w-0 items-center gap-2.5">
                        {!res ? (
                          <Circle className="h-3.5 w-3.5 shrink-0 text-slate-600" />
                        ) : res.status === "passed" ? (
                          <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
                        ) : (
                          <XCircle className="h-3.5 w-3.5 shrink-0 text-rose-400" />
                        )}
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="truncate text-xs font-medium text-slate-100">
                              {tc.title}
                            </span>
                            <span className="rounded bg-slate-800 px-1.5 py-0.2 font-mono text-[10px] text-slate-400">
                              {tc.category}
                            </span>
                            {res?.diagnostic_code && (
                              <span className="rounded bg-amber-500/15 px-1.5 py-0.2 font-mono text-[10px] text-amber-300">
                                {res.diagnostic_code}
                              </span>
                            )}
                          </div>
                          <p className="mt-0.5 truncate text-[11px] text-slate-400">
                            {tc.description}
                          </p>
                        </div>
                      </div>

                      <div className="flex shrink-0 items-center gap-2 font-mono text-[11px]">
                        {res && (
                          <span className="text-slate-500">
                            {res.duration_ms.toFixed(2)}ms
                          </span>
                        )}
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                            !res
                              ? "bg-slate-800 text-slate-400"
                              : res.status === "passed"
                                ? "bg-emerald-500/15 text-emerald-300"
                                : "bg-rose-500/20 text-rose-300"
                          }`}
                        >
                          {res ? res.status : "idle"}
                        </span>
                      </div>
                    </button>
                  );
                })
              )}
            </div>
          </div>

          {/* Right Pane: Individual Test Result Details */}
          <section className="flex w-[400px] shrink-0 flex-col overflow-y-auto bg-[#0b1120] p-4">
            {!activeCase ? (
              <div className="flex flex-1 items-center justify-center text-xs text-slate-500">
                Select a test case to view details.
              </div>
            ) : (
              <div className="space-y-4">
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] text-sky-400">
                      {activeCase.suite_title}
                    </span>
                    <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] uppercase text-slate-300">
                      {activeCase.phase}
                    </span>
                  </div>
                  <h3 className="mt-1 text-sm font-semibold text-slate-100">
                    {activeCase.title}
                  </h3>
                  <p className="mt-1 text-xs leading-relaxed text-slate-400">
                    {activeCase.description}
                  </p>
                </div>

                {activeResult ? (
                  <div className="space-y-3">
                    <div
                      className={`flex items-center justify-between rounded-md border px-3 py-2 text-xs ${
                        activeResult.status === "passed"
                          ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-200"
                          : "border-rose-500/35 bg-rose-500/10 text-rose-200"
                      }`}
                    >
                      <span className="font-semibold uppercase">
                        {activeResult.status}
                      </span>
                      <span className="font-mono text-[11px]">
                        {activeResult.duration_ms.toFixed(2)} ms
                      </span>
                    </div>

                    <div className="space-y-2 text-xs">
                      <div className="rounded border border-slate-800 bg-slate-900/70 p-2.5">
                        <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                          Expected Outcome
                        </div>
                        <p className="mt-1 font-mono text-[11px] text-slate-200">
                          {activeResult.expected}
                        </p>
                      </div>

                      <div className="rounded border border-slate-800 bg-slate-900/70 p-2.5">
                        <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                          Actual Outcome
                        </div>
                        <p className="mt-1 font-mono text-[11px] text-sky-200">
                          {activeResult.actual}
                        </p>
                      </div>

                      <div className="rounded border border-slate-800 bg-slate-900/70 p-2.5">
                        <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                          Assertions Verified
                        </div>
                        <p className="mt-1 text-[11px] text-slate-300">
                          {activeResult.assertions_summary}
                        </p>
                      </div>

                      {activeResult.output !== null && (
                        <div className="rounded border border-slate-800 bg-slate-950 p-2.5">
                          <div className="flex items-center justify-between text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                            <span>LensVM Console Output</span>
                            {activeResult.exit_code !== null && (
                              <span className="font-mono text-emerald-400">
                                exit_code = {activeResult.exit_code}
                              </span>
                            )}
                          </div>
                          <pre className="mt-1 overflow-x-auto font-mono text-[11px] text-emerald-300">
                            {activeResult.output || "(empty stdout)"}
                          </pre>
                        </div>
                      )}

                      {activeResult.error_message && (
                        <div className="rounded border border-rose-500/35 bg-rose-950/40 p-2.5 text-[11px] text-rose-200">
                          {activeResult.error_message}
                        </div>
                      )}
                    </div>
                  </div>
                ) : (
                  <div className="rounded-md border border-slate-800 bg-slate-900/50 p-3 text-xs text-slate-400">
                    Click <strong className="text-slate-200">Run All Tests</strong>{" "}
                    or{" "}
                    <strong className="text-slate-200">
                      Run Selected Suite
                    </strong>{" "}
                    to execute this real compiler verification case.
                  </div>
                )}

                {activeCase.source && (
                  <div className="space-y-2 border-t border-slate-800 pt-3">
                    <div className="flex items-center justify-between">
                      <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                        LensC Source Program
                      </span>
                      <button
                        type="button"
                        onClick={() => onOpenSourceInIde(activeCase.source ?? "")}
                        className="inline-flex items-center gap-1 rounded border border-sky-500/40 bg-sky-500/15 px-2 py-0.5 text-[11px] font-medium text-sky-300 hover:bg-sky-500/25"
                      >
                        <Code2 className="h-3 w-3" />
                        Open in IDE
                      </button>
                    </div>
                    <pre className="max-h-56 overflow-auto rounded border border-slate-800 bg-slate-950 p-2.5 font-mono text-[11px] text-slate-200">
                      {activeCase.source}
                    </pre>
                  </div>
                )}
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
