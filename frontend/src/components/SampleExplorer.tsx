import { useMemo, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  FolderCode,
  Loader2,
  Search,
} from "lucide-react";
import type { SampleCategory, SampleProgramDTO } from "../types/compiler";

interface SampleExplorerProps {
  samples: SampleProgramDTO[];
  loading: boolean;
  error: string | null;
  selectedSampleId: string | null;
  loadingSampleId: string | null;
  isModified: boolean;
  collapsed: boolean;
  onToggleCollapse: () => void;
  onSelectSample: (sampleId: string) => void;
  onRetryFetch: () => void;
}

const CATEGORY_FILTERS: { key: "all" | SampleCategory; label: string }[] = [
  { key: "all", label: "All" },
  { key: "valid", label: "Valid" },
  { key: "lexical_error", label: "Lexical" },
  { key: "syntax_error", label: "Syntax" },
  { key: "semantic_error", label: "Semantic" },
  { key: "runtime_error", label: "Runtime" },
];

const CATEGORY_BADGE: Record<SampleCategory, { label: string; cls: string }> = {
  valid: {
    label: "Valid",
    cls: "bg-emerald-500/10 text-emerald-400 ring-emerald-500/25",
  },
  lexical_error: {
    label: "Lexical Err",
    cls: "bg-rose-500/10 text-rose-300 ring-rose-500/25",
  },
  syntax_error: {
    label: "Syntax Err",
    cls: "bg-rose-500/10 text-rose-300 ring-rose-500/25",
  },
  semantic_error: {
    label: "Semantic Err",
    cls: "bg-rose-500/10 text-rose-300 ring-rose-500/25",
  },
  runtime_error: {
    label: "Runtime Trap",
    cls: "bg-amber-500/10 text-amber-300 ring-amber-500/25",
  },
};

export function SampleExplorer({
  samples,
  loading,
  error,
  selectedSampleId,
  loadingSampleId,
  isModified,
  collapsed,
  onToggleCollapse,
  onSelectSample,
  onRetryFetch,
}: SampleExplorerProps) {
  const [filter, setFilter] = useState<"all" | SampleCategory>("all");
  const [search, setSearch] = useState("");

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return samples.filter((s) => {
      if (filter !== "all" && s.category !== filter) return false;
      if (!q) return true;
      return (
        s.title.toLowerCase().includes(q) ||
        s.description.toLowerCase().includes(q) ||
        s.id.toLowerCase().includes(q)
      );
    });
  }, [samples, filter, search]);

  if (collapsed) {
    return (
      <aside className="flex flex-col items-center border-r border-slate-800 bg-slate-900/70 py-2">
        <button
          type="button"
          onClick={onToggleCollapse}
          title="Expand Sample Explorer"
          className="rounded p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
        >
          <ChevronRight className="h-4 w-4" />
        </button>
        <div className="mt-4 flex flex-col items-center gap-1 text-[10px] font-medium uppercase tracking-widest text-slate-500 [writing-mode:vertical-rl]">
          Samples ({samples.length})
        </div>
      </aside>
    );
  }

  return (
    <aside className="flex w-64 shrink-0 flex-col border-r border-slate-800 bg-slate-900/60">
      <div className="flex items-center justify-between border-b border-slate-800 px-3 py-2">
        <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-300">
          <FolderCode className="h-3.5 w-3.5 text-sky-400" />
          <span>Samples</span>
          <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-normal text-slate-400">
            {samples.length}
          </span>
        </div>
        <button
          type="button"
          onClick={onToggleCollapse}
          title="Collapse Sample Explorer"
          className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
        >
          <ChevronLeft className="h-3.5 w-3.5" />
        </button>
      </div>

      {/* Search & Category Filter */}
      <div className="space-y-2 border-b border-slate-800 p-2.5">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2 top-2 h-3.5 w-3.5 text-slate-500" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter samples..."
            className="w-full rounded border border-slate-800 bg-slate-950 py-1 pl-7 pr-2 text-xs text-slate-200 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
          />
        </div>
        <div className="flex flex-wrap gap-1">
          {CATEGORY_FILTERS.map((cat) => (
            <button
              key={cat.key}
              type="button"
              onClick={() => setFilter(cat.key)}
              className={`rounded px-1.5 py-0.5 text-[10px] font-medium transition-colors ${
                filter === cat.key
                  ? "bg-sky-600/25 text-sky-300 ring-1 ring-sky-500/40"
                  : "bg-slate-800/70 text-slate-400 hover:bg-slate-800 hover:text-slate-200"
              }`}
            >
              {cat.label}
            </button>
          ))}
        </div>
      </div>

      {/* Sample List */}
      <div className="min-h-0 flex-1 overflow-y-auto p-2">
        {loading ? (
          <div className="flex items-center justify-center gap-2 py-8 text-xs text-slate-400">
            <Loader2 className="h-4 w-4 animate-spin" />
            Loading samples...
          </div>
        ) : error ? (
          <div className="rounded border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300">
            <p className="font-medium">Failed to load samples</p>
            <p className="mt-1 text-[11px] text-rose-200/80">{error}</p>
            <button
              type="button"
              onClick={onRetryFetch}
              className="mt-2 rounded bg-rose-600/80 px-2 py-1 text-[11px] font-medium text-white hover:bg-rose-500"
            >
              Retry
            </button>
          </div>
        ) : filtered.length === 0 ? (
          <div className="py-8 text-center text-xs text-slate-500">
            No matching samples.
          </div>
        ) : (
          <ul className="space-y-1.5">
            {filtered.map((sample) => {
              const isSelected = sample.id === selectedSampleId;
              const badge = CATEGORY_BADGE[sample.category];
              const isItemLoading = loadingSampleId === sample.id;

              return (
                <li key={sample.id}>
                  <button
                    type="button"
                    onClick={() => onSelectSample(sample.id)}
                    className={`w-full rounded-md border p-2 text-left transition-colors ${
                      isSelected
                        ? "border-sky-500/50 bg-sky-500/10"
                        : "border-slate-800/80 bg-slate-950/50 hover:border-slate-700 hover:bg-slate-900"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-1.5">
                      <span className="text-xs font-medium text-slate-100">
                        {sample.title}
                      </span>
                      {isItemLoading && (
                        <Loader2 className="h-3 w-3 shrink-0 animate-spin text-sky-400" />
                      )}
                    </div>
                    <p className="mt-1 line-clamp-2 text-[11px] leading-snug text-slate-400">
                      {sample.description}
                    </p>
                    <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-medium ring-1 ${badge.cls}`}
                      >
                        {badge.label}
                      </span>
                      <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] capitalize text-slate-400">
                        {sample.difficulty}
                      </span>
                      {isSelected && isModified && (
                        <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] text-amber-300">
                          Modified
                        </span>
                      )}
                    </div>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </aside>
  );
}
