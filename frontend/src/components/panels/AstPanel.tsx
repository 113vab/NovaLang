import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import type { ASTNodeDTO, SpanDTO } from "../../types/compiler";

interface AstPanelProps {
  ast: ASTNodeDTO;
  nodeCount: number;
  onSelectSpan: (span: SpanDTO) => void;
}

interface TreeNodeProps {
  node: ASTNodeDTO;
  depth: number;
  expandAllSignal: number | null;
  onSelectSpan: (span: SpanDTO) => void;
}

function AstTreeNode({
  node,
  depth,
  expandAllSignal,
  onSelectSpan,
}: TreeNodeProps) {
  const [expanded, setExpanded] = useState(depth < 3);
  const [lastSignal, setLastSignal] = useState<number | null>(expandAllSignal);

  if (expandAllSignal !== lastSignal) {
    setLastSignal(expandAllSignal);
    if (expandAllSignal !== null) {
      setExpanded(expandAllSignal > 0);
    }
  }

  const hasChildren = node.children.length > 0;
  const propEntries = Object.entries(node.properties).filter(
    ([, val]) => val !== null && val !== ""
  );

  return (
    <div>
      <div
        className="group flex items-center gap-1.5 rounded px-1.5 py-1 text-xs hover:bg-slate-900"
        style={{ paddingLeft: `${depth * 16 + 6}px` }}
      >
        {hasChildren ? (
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="rounded p-0.5 text-slate-400 hover:bg-slate-800 hover:text-slate-200"
            aria-label={expanded ? "Collapse node" : "Expand node"}
          >
            {expanded ? (
              <ChevronDown className="h-3.5 w-3.5" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5" />
            )}
          </button>
        ) : (
          <span className="inline-block w-4 text-center text-[10px] text-slate-700">
            •
          </span>
        )}

        <button
          type="button"
          onClick={() => onSelectSpan(node.span)}
          className="flex flex-1 flex-wrap items-center gap-1.5 text-left"
          title={`Highlight ${node.node_type} (L${node.span.line}:${node.span.column}) in editor`}
        >
          <span className="font-mono font-semibold text-sky-300">
            {node.node_type}
          </span>

          {propEntries.map(([key, val]) => (
            <span
              key={key}
              className="rounded bg-slate-800/90 px-1.5 py-0.5 font-mono text-[10px] text-slate-300"
            >
              <span className="text-slate-500">{key}=</span>
              <span className="text-amber-300">{String(val)}</span>
            </span>
          ))}

          {node.inferred_type && (
            <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 font-mono text-[10px] text-emerald-300 ring-1 ring-emerald-500/25">
              :{node.inferred_type}
            </span>
          )}

          {node.symbol_id && (
            <span className="rounded bg-purple-500/15 px-1.5 py-0.5 font-mono text-[10px] text-purple-300">
              {node.symbol_id}
            </span>
          )}

          <span className="ml-auto font-mono text-[10px] text-slate-500">
            L{node.span.line}:{node.span.column}
          </span>
        </button>
      </div>

      {hasChildren && expanded && (
        <div>
          {node.children.map((child) => (
            <AstTreeNode
              key={child.node_id}
              node={child}
              depth={depth + 1}
              expandAllSignal={expandAllSignal}
              onSelectSpan={onSelectSpan}
            />
          ))}
        </div>
      )}
    </div>
  );
}

export function AstPanel({ ast, nodeCount, onSelectSpan }: AstPanelProps) {
  const [signal, setSignal] = useState<number | null>(null);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center justify-between border-b border-slate-800 px-3 py-2 text-xs">
        <span className="font-medium text-slate-300">
          Abstract Syntax Tree ({nodeCount} nodes)
        </span>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setSignal((s) => (s && s > 0 ? s + 1 : 1))}
            className="rounded border border-slate-700 bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300 hover:bg-slate-700"
          >
            Expand All
          </button>
          <button
            type="button"
            onClick={() => setSignal((s) => (s && s < 0 ? s - 1 : -1))}
            className="rounded border border-slate-700 bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300 hover:bg-slate-700"
          >
            Collapse All
          </button>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-auto p-2">
        <AstTreeNode
          node={ast}
          depth={0}
          expandAllSignal={signal}
          onSelectSpan={onSelectSpan}
        />
      </div>
    </div>
  );
}
