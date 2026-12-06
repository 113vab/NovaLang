import type { SemanticPhaseData, SpanDTO } from "../../types/compiler";

interface SymbolTablePanelProps {
  data: SemanticPhaseData;
  onSelectSpan: (span: SpanDTO) => void;
}

export function SymbolTablePanel({ data, onSelectSpan }: SymbolTablePanelProps) {
  const scopeNameById = new Map(data.scopes.map((s) => [s.scope_id, s.name]));
  const rows = data.scopes.flatMap((scope) =>
    scope.symbols.map((sym) => ({
      ...sym,
      scopeName: scopeNameById.get(sym.scope_id) ?? sym.scope_id,
      depth: scope.depth,
    }))
  );

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-3 py-2 text-xs">
        <span className="font-medium text-slate-300">
          Symbol Table ({data.symbol_count} symbols across {data.scope_count} scopes)
        </span>
        <div className="flex flex-wrap gap-1">
          {data.scopes.map((scope) => (
            <span
              key={scope.scope_id}
              className="rounded bg-slate-800/90 px-1.5 py-0.5 font-mono text-[10px] text-slate-400"
            >
              {scope.name} ({scope.symbols.length})
            </span>
          ))}
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-auto">
        {rows.length === 0 ? (
          <div className="py-10 text-center text-xs text-slate-500">
            No symbols declared.
          </div>
        ) : (
          <table className="w-full border-collapse text-left text-xs">
            <thead className="sticky top-0 bg-slate-900 text-[11px] uppercase tracking-wider text-slate-400">
              <tr className="border-b border-slate-800">
                <th className="px-3 py-1.5 font-medium">Name</th>
                <th className="px-3 py-1.5 font-medium">Type</th>
                <th className="px-3 py-1.5 font-medium">Kind</th>
                <th className="px-3 py-1.5 font-medium">Scope</th>
                <th className="px-3 py-1.5 font-medium">Const</th>
                <th className="px-3 py-1.5 font-medium">Init</th>
                <th className="px-3 py-1.5 font-medium">Reads</th>
                <th className="px-3 py-1.5 font-medium">Writes</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70 font-mono">
              {rows.map((sym) => (
                <tr
                  key={sym.symbol_id}
                  onClick={() =>
                    onSelectSpan({
                      line: sym.declared_line,
                      column: sym.declared_column,
                      end_line: sym.declared_line,
                      end_column: sym.declared_column + sym.name.length,
                    })
                  }
                  className="cursor-pointer transition-colors hover:bg-slate-900/80"
                  title={`Declared at L${sym.declared_line}:${sym.declared_column} (${sym.symbol_id})`}
                >
                  <td className="px-3 py-1.5 font-semibold text-slate-100">
                    {sym.name}
                    {sym.const_value !== null && (
                      <span className="ml-1.5 text-[10px] font-normal text-amber-300">
                        ={JSON.stringify(sym.const_value)}
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-1.5 text-sky-300">
                    {sym.data_type}
                    {sym.kind === "function" && (
                      <span className="text-slate-500">
                        ({sym.param_types.join(", ")})
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-1.5">
                    <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                      {sym.kind}
                    </span>
                  </td>
                  <td className="px-3 py-1.5 text-slate-400">{sym.scopeName}</td>
                  <td className="px-3 py-1.5">
                    {sym.is_const ? (
                      <span className="text-amber-300">yes</span>
                    ) : (
                      <span className="text-slate-600">no</span>
                    )}
                  </td>
                  <td className="px-3 py-1.5">
                    {sym.initialized ? (
                      <span className="text-emerald-400">yes</span>
                    ) : (
                      <span className="text-rose-400">no</span>
                    )}
                  </td>
                  <td className="px-3 py-1.5 text-slate-300">{sym.read_count}</td>
                  <td className="px-3 py-1.5 text-slate-300">{sym.write_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
