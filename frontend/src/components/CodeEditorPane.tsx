import { useEffect, useRef, useState } from "react";
import Editor, { loader, type OnMount } from "@monaco-editor/react";
import * as monaco from "monaco-editor";
import { Check, Copy, Eraser, FileCode2 } from "lucide-react";
import {
  COMPILERLENS_THEME_ID,
  LENSC_LANGUAGE_ID,
  applyDiagnosticMarkers,
  registerLensCLanguage,
} from "../monaco/lenscLanguage";
import type { CompileResponse, SpanDTO } from "../types/compiler";

loader.config({ monaco });

interface CodeEditorPaneProps {
  source: string;
  onChange: (value: string) => void;
  onCompileShortcut: () => void;
  compileResult: CompileResponse | null;
  activeSampleTitle: string | null;
  isModified: boolean;
  focusSpan: SpanDTO | null;
  onClearSource: () => void;
}

export function CodeEditorPane({
  source,
  onChange,
  onCompileShortcut,
  compileResult,
  activeSampleTitle,
  isModified,
  focusSpan,
  onClearSource,
}: CodeEditorPaneProps) {
  const editorRef = useRef<monaco.editor.IStandaloneCodeEditor | null>(null);
  const monacoRef = useRef<typeof monaco | null>(null);
  const onCompileRef = useRef(onCompileShortcut);
  onCompileRef.current = onCompileShortcut;

  const [cursorPos, setCursorPos] = useState<{ line: number; column: number }>({
    line: 1,
    column: 1,
  });
  const [copied, setCopied] = useState(false);
  const [confirmClear, setConfirmClear] = useState(false);

  const handleEditorMount: OnMount = (editor, monacoInstance) => {
    editorRef.current = editor;
    monacoRef.current = monacoInstance;
    registerLensCLanguage(monacoInstance);
    monacoInstance.editor.setTheme(COMPILERLENS_THEME_ID);

    const model = editor.getModel();
    if (model) {
      monacoInstance.editor.setModelLanguage(model, LENSC_LANGUAGE_ID);
      applyDiagnosticMarkers(monacoInstance, model, compileResult);
    }

    editor.onDidChangeCursorPosition((e) => {
      setCursorPos({ line: e.position.lineNumber, column: e.position.column });
    });

    editor.addAction({
      id: "compilerlens.compile",
      label: "Run Compilation",
      keybindings: [monacoInstance.KeyMod.CtrlCmd | monacoInstance.KeyCode.Enter],
      run: () => {
        onCompileRef.current();
      },
    });
  };

  useEffect(() => {
    const editor = editorRef.current;
    const monacoInstance = monacoRef.current;
    if (!editor || !monacoInstance) {
      return;
    }
    applyDiagnosticMarkers(monacoInstance, editor.getModel(), compileResult);
  }, [compileResult]);

  useEffect(() => {
    const editor = editorRef.current;
    if (!editor || !focusSpan) {
      return;
    }
    const model = editor.getModel();
    if (!model) {
      return;
    }
    const maxLine = Math.max(1, model.getLineCount());
    const startLine = Math.min(Math.max(1, focusSpan.line), maxLine);
    const endLine = Math.min(Math.max(startLine, focusSpan.end_line), maxLine);
    const startCol = Math.min(
      Math.max(1, focusSpan.column),
      model.getLineMaxColumn(startLine)
    );
    const endCol = Math.min(
      Math.max(startCol, focusSpan.end_column),
      model.getLineMaxColumn(endLine)
    );

    editor.setSelection({
      startLineNumber: startLine,
      startColumn: startCol,
      endLineNumber: endLine,
      endColumn: endCol,
    });
    editor.revealLineInCenter(startLine);
    editor.focus();
  }, [focusSpan]);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(source);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard API unavailable
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-1 flex-col bg-[#0b1120]">
      <div className="flex items-center justify-between border-b border-slate-800 bg-slate-900/70 px-3 py-1.5 text-xs">
        <div className="flex items-center gap-2 text-slate-300">
          <FileCode2 className="h-3.5 w-3.5 text-sky-400" />
          <span className="font-mono font-medium">
            {activeSampleTitle ? `${activeSampleTitle}.lc` : "program.lc"}
          </span>
          <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-medium text-sky-300">
            LensC
          </span>
          {isModified && (
            <span
              className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-medium text-amber-300 ring-1 ring-amber-500/30"
              title="Editor contents differ from the selected sample"
            >
              Modified
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          <span className="mr-2 hidden font-mono text-[11px] text-slate-500 sm:inline">
            Ln {cursorPos.line}, Col {cursorPos.column}
          </span>
          <button
            type="button"
            onClick={handleCopy}
            title="Copy source code"
            className="inline-flex items-center gap-1 rounded border border-slate-700/80 bg-slate-800/70 px-2 py-1 text-[11px] text-slate-300 hover:bg-slate-800 hover:text-white"
          >
            {copied ? (
              <>
                <Check className="h-3 w-3 text-emerald-400" />
                Copied
              </>
            ) : (
              <>
                <Copy className="h-3 w-3" />
                Copy
              </>
            )}
          </button>

          {confirmClear ? (
            <div className="inline-flex items-center gap-1">
              <button
                type="button"
                onClick={() => {
                  onClearSource();
                  setConfirmClear(false);
                }}
                className="rounded bg-rose-600/90 px-2 py-1 text-[11px] font-medium text-white hover:bg-rose-500"
              >
                Confirm Clear
              </button>
              <button
                type="button"
                onClick={() => setConfirmClear(false)}
                className="rounded border border-slate-700 bg-slate-800 px-2 py-1 text-[11px] text-slate-300 hover:bg-slate-700"
              >
                Cancel
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setConfirmClear(true)}
              title="Clear editor (asks confirmation)"
              className="inline-flex items-center gap-1 rounded border border-slate-700/80 bg-slate-800/70 px-2 py-1 text-[11px] text-slate-300 hover:border-rose-500/40 hover:text-rose-300"
            >
              <Eraser className="h-3 w-3" />
              Clear
            </button>
          )}
        </div>
      </div>

      <div className="relative flex min-h-0 flex-1 flex-col">
        <Editor
          height="100%"
          language={LENSC_LANGUAGE_ID}
          theme={COMPILERLENS_THEME_ID}
          value={source}
          onChange={(val) => onChange(val ?? "")}
          onMount={handleEditorMount}
          beforeMount={registerLensCLanguage}
          options={{
            fontSize: 13,
            fontFamily:
              "JetBrains Mono, Fira Code, Cascadia Code, Consolas, monospace",
            lineNumbers: "on",
            minimap: { enabled: false },
            scrollBeyondLastLine: false,
            automaticLayout: true,
            tabSize: 4,
            insertSpaces: true,
            autoIndent: "full",
            matchBrackets: "always",
            renderLineHighlight: "line",
            padding: { top: 10, bottom: 10 },
          }}
        />
      </div>
    </div>
  );
}
