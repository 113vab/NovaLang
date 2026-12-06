import type { SpanDTO, TargetCodegenPhaseData } from "../../types/compiler";

interface LensAsmPanelProps {
  data: TargetCodegenPhaseData;
  onSelectSpan: (span: SpanDTO) => void;
}

export function LensAsmPanel({ data, onSelectSpan }: LensAsmPanelProps) {
  const functions = Object.values(data.function_table);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-3 py-2 text-xs">
        <span className="font-medium text-slate-300">
          LensASM Target Instructions ({data.instruction_count})
        </span>
        <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] text-slate-400">
          <span>Entry: {String(data.entry_address).padStart(4, "0")}</span>
          {data.main_address !== null && (
            <span>main@{String(data.main_address).padStart(4, "0")}</span>
          )}
          <span>Regs: {data.registers_used.join(", ") || "none"}</span>
        </div>
      </div>

      {/* Function Table Summary */}
      {functions.length > 0 && (
        <div className="flex flex-wrap gap-1.5 border-b border-slate-800 bg-slate-900/40 px-3 py-1.5 text-[11px]">
          {functions.map((fn) => (
            <span
              key={fn.name}
              className="rounded border border-slate-800 bg-slate-950 px-2 py-0.5 font-mono text-slate-300"
              title={`Local slots: ${fn.local_slots.join(", ") || "none"}`}
            >
              <span className="text-sky-300">{fn.name}</span>(
              {fn.params.join(", ")}) @
              <span className="text-amber-300">
                {String(fn.entry_address).padStart(4, "0")}
              </span>
            </span>
          ))}
        </div>
      )}

      <div className="min-h-0 flex-1 overflow-auto">
        <table className="w-full border-collapse text-left text-xs">
          <thead className="sticky top-0 bg-slate-900 text-[11px] uppercase tracking-wider text-slate-400">
            <tr className="border-b border-slate-800">
              <th className="px-3 py-1.5 font-medium">Addr</th>
              <th className="px-3 py-1.5 font-medium">Opcode</th>
              <th className="px-3 py-1.5 font-medium">Operands</th>
              <th className="px-3 py-1.5 font-medium">Target</th>
              <th className="px-3 py-1.5 font-medium">Line</th>
              <th className="px-3 py-1.5 font-medium">TAC Ref</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70 font-mono">
            {data.instructions.map((ins) => (
              <tr
                key={ins.address}
                onClick={() => ins.span && onSelectSpan(ins.span)}
                className={ins.span ? "cursor-pointer hover:bg-slate-900/80" : ""}
                title={ins.comment || undefined}
              >
                <td className="px-3 py-1.5 text-slate-500">
                  {String(ins.address).padStart(4, "0")}
                </td>
                <td className="px-3 py-1.5 font-semibold text-sky-300">
                  {ins.opcode}
                </td>
                <td className="px-3 py-1.5 text-slate-100">
                  {ins.operands.join(", ") || <span className="text-slate-600">—</span>}
                </td>
                <td className="px-3 py-1.5 text-amber-300">
                  {ins.target_address !== null
                    ? String(ins.target_address).padStart(4, "0")
                    : <span className="text-slate-600">—</span>}
                </td>
                <td className="px-3 py-1.5 text-slate-400">
                  {ins.source_line > 0 ? `L${ins.source_line}` : "—"}
                </td>
                <td className="px-3 py-1.5 text-slate-400">
                  {ins.tac_id ?? <span className="text-slate-600">—</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
