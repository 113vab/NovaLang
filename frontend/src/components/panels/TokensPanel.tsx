import { useMemo, useState } from "react";
import { Search } from "lucide-react";
import type { LexicalPhaseData, SpanDTO } from "../../types/compiler";

interface TokensPanelProps {
  data: LexicalPhaseData;
  onSelectSpan: (span: SpanDTO) => void;
}

export function TokensPanel({ data, onSelectSpan }: TokensPanelProps) {
  const [query, setQuery] = useState("");
  const [hideEof, setHideEof] = useState(false);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return data.tokens.filter((tok) => {
      if (hideEof && tok.type === "EOF") return false;
      if (!q) return true;
      return (
        tok.type.toLowerCase().includes(q) ||
        tok.lexeme.toLowerCase().includes(q) ||
        String(tok.literal ?? "").toLowerCase().includes(q)
      );
    });
  }, [data.tokens, query, hideEof]);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-3 py-2 text-xs">
        <div className="flex items-center gap-2">
          <span className="font-medium text-slate-300">
            Tokens ({filtered.length} / {data.token_count})
          </span>
        </div>
        <div className="flex items-center gap-2">
          <label className="flex cursor-pointer items-center gap-1 text-[11px] text-slate-400">
            <input
              type="checkbox"
              checked={hideEof}
              onChange={(e) => setHideEof(e.target.checked)}
              className="h-3 w-3 rounded border-slate-600 bg-slate-900"
            />
            Hide EOF
          </label>
          <div className="relative">
            <Search className="pointer-events-none absolute left-2 top-1.5 h-3.5 w-3.5 text-slate-500" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter tokens..."
              className="w-40 rounded border border-slate-800 bg-slate-950 py-1 pl-7 pr-2 text-xs text-slate-200 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
            />
          </div>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-auto">
        <table className="w-full border-collapse text-left text-xs">
          <thead className="sticky top-0 bg-slate-900 text-[11px] uppercase tracking-wider text-slate-400">
            <tr className="border-b border-slate-800">
              <th className="px-3 py-1.5 font-medium">#</th>
              <th className="px-3 py-1.5 font-medium">Token Type</th>
              <th className="px-3 py-1.5 font-medium">Lexeme</th>
              <th className="px-3 py-1.5 font-medium">Value</th>
              <th className="px-3 py-1.5 font-medium">Line</th>
              <th className="px-3 py-1.5 font-medium">Column</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70 font-mono">
            {filtered.map((tok) => (
              <tr
                key={tok.index}
                onClick={() =>
                  onSelectSpan({
                    line: tok.line,
                    column: tok.column,
                    end_line: tok.end_line,
                    end_column: tok.end_column,
                  })
                }
                className="cursor-pointer transition-colors hover:bg-slate-900/80"
                title="Click to highlight token in editor"
              >
                <td className="px-3 py-1.5 text-slate-500">{tok.index}</td>
                <td className="px-3 py-1.5">
                  <span
                    className={`rounded px-1.5 py-0.5 text-[11px] ${
                      tok.type.startsWith("KW_")
                        ? "bg-purple-500/15 text-purple-300"
                        : tok.type.endsWith("_LIT")
                          ? "bg-amber-500/15 text-amber-300"
                          : tok.type === "IDENT"
                            ? "bg-sky-500/15 text-sky-300"
                            : "bg-slate-800 text-slate-300"
                    }`}
                  >
                    {tok.type}
                  </span>
                </td>
                <td className="px-3 py-1.5 text-slate-200">
                  {tok.lexeme === "" ? <span className="text-slate-500">&lt;EOF&gt;</span> : tok.lexeme}
                </td>
                <td className="px-3 py-1.5 text-emerald-300">
                  {tok.literal !== null ? JSON.stringify(tok.literal) : (
                    <span className="text-slate-600">—</span>
                  )}
                </td>
                <td className="px-3 py-1.5 text-slate-400">{tok.line}</td>
                <td className="px-3 py-1.5 text-slate-400">{tok.column}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
