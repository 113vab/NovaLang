import type { IRPhaseData, SpanDTO } from "../../types/compiler";

interface OriginalTacPanelProps {
  data: IRPhaseData;
  onSelectSpan: (span: SpanDTO) => void;
}

export function OriginalTacPanel({ data, onSelectSpan }: OriginalTacPanelProps) {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center justify-between border-b border-slate-800 px-3 py-2 text-xs">
        <span className="font-medium text-slate-300">
          Original Three-Address Code ({data.instruction_count} instructions)
        </span>
        <span className="font-mono text-[11px] text-slate-500">
          Functions: {data.functions.join(", ") || "none"}
        </span>
      </div>

      <div className="min-h-0 flex-1 overflow-auto">
        <table className="w-full border-collapse text-left text-xs">
          <thead className="sticky top-0 bg-slate-900 text-[11px] uppercase tracking-wider text-slate-400">
            <tr className="border-b border-slate-800">
              <th className="px-3 py-1.5 font-medium">#</th>
              <th className="px-3 py-1.5 font-medium">Context</th>
              <th className="px-3 py-1.5 font-medium">Op</th>
              <th className="px-3 py-1.5 font-medium">Instruction</th>
              <th className="px-3 py-1.5 font-medium">Line</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70 font-mono">
            {data.instructions.map((ins) => (
              <tr
                key={ins.id}
                onClick={() => ins.span && onSelectSpan(ins.span)}
                className={`${ins.span ? "cursor-pointer hover:bg-slate-900/80" : ""}`}
                title={ins.ast_node_id ? `AST Node: ${ins.ast_node_id}` : undefined}
              >
                <td className="px-3 py-1.5 text-slate-500">{ins.index}</td>
                <td className="px-3 py-1.5 text-purple-300">
                  {ins.function_context}
                </td>
                <td className="px-3 py-1.5 text-slate-400">{ins.op}</td>
                <td className="px-3 py-1.5 text-slate-100">{ins.formatted}</td>
                <td className="px-3 py-1.5 text-slate-400">
                  {ins.source_line > 0 ? `L${ins.source_line}` : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
