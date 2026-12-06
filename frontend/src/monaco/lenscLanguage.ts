import type * as Monaco from "monaco-editor";
import type { CompileResponse, CompilerDiagnosticDTO } from "../types/compiler";

export const LENSC_LANGUAGE_ID = "lensc";
export const COMPILERLENS_THEME_ID = "compilerlens-dark";
export const MARKER_OWNER = "compilerlens";

let registered = false;

export function registerLensCLanguage(monaco: typeof Monaco): void {
  if (registered) {
    return;
  }
  registered = true;

  if (!monaco.languages.getLanguages().some((lang) => lang.id === LENSC_LANGUAGE_ID)) {
    monaco.languages.register({
      id: LENSC_LANGUAGE_ID,
      extensions: [".lc"],
      aliases: ["LensC", "lensc"],
    });
  }

  monaco.languages.setLanguageConfiguration(LENSC_LANGUAGE_ID, {
    comments: {
      lineComment: "//",
      blockComment: ["/*", "*/"],
    },
    brackets: [
      ["{", "}"],
      ["(", ")"],
    ],
    autoClosingPairs: [
      { open: "{", close: "}" },
      { open: "(", close: ")" },
      { open: '"', close: '"', notIn: ["string"] },
      { open: "'", close: "'", notIn: ["string", "comment"] },
    ],
    surroundingPairs: [
      { open: "{", close: "}" },
      { open: "(", close: ")" },
      { open: '"', close: '"' },
      { open: "'", close: "'" },
    ],
    indentationRules: {
      increaseIndentPattern: /^.*\{[^}"']*$/,
      decreaseIndentPattern: /^\s*\}.*$/,
    },
  });

  monaco.languages.setMonarchTokensProvider(LENSC_LANGUAGE_ID, {
    defaultToken: "invalid",
    keywords: [
      "const",
      "if",
      "else",
      "while",
      "for",
      "return",
      "break",
      "continue",
      "print",
    ],
    typeKeywords: ["int", "float", "bool", "char", "string", "void"],
    booleanLiterals: ["true", "false"],
    operators: [
      "==",
      "!=",
      "<=",
      ">=",
      "&&",
      "||",
      "+",
      "-",
      "*",
      "/",
      "%",
      "<",
      ">",
      "!",
      "=",
    ],
    symbols: /[=><!+\-*/%&|]+/,
    escapes: /\\[nt\\"0]/,
    charEscapes: /\\[nt\\'0]/,

    tokenizer: {
      root: [
        // Identifiers, keywords, types, booleans
        [
          /[A-Za-z_][A-Za-z0-9_]*/,
          {
            cases: {
              "@typeKeywords": "type",
              "@keywords": "keyword",
              "@booleanLiterals": "constant.language",
              "@default": "identifier",
            },
          },
        ],

        // Whitespace & comments
        { include: "@whitespace" },

        // Delimiters
        [/[{}()]/, "@brackets"],
        [/[;,]/, "delimiter"],

        // Numbers (floats before ints)
        [/[0-9]+\.[0-9]+/, "number.float"],
        [/[0-9]+/, "number"],

        // Character literals
        [/'([^'\\\n]|\\[nt\\'0])'/, "string.char"],
        [/'[^'\n]*'/, "invalid"],

        // String literals
        [/"([^"\\]|\\.)*$/, "string.invalid"],
        [/"/, { token: "string.quote", bracket: "@open", next: "@string" }],

        // Operators
        [
          /@symbols/,
          {
            cases: {
              "@operators": "operator",
              "@default": "invalid",
            },
          },
        ],
      ],

      comment: [
        [/[^/*]+/, "comment"],
        [/\/\*/, "comment", "@push"],
        [/\*\//, "comment", "@pop"],
        [/[/*]/, "comment"],
      ],

      string: [
        [/[^\\"]+/, "string"],
        [/@escapes/, "string.escape"],
        [/\\./, "string.escape.invalid"],
        [/"/, { token: "string.quote", bracket: "@close", next: "@pop" }],
      ],

      whitespace: [
        [/[ \t\r\n]+/, "white"],
        [/\/\*/, "comment", "@comment"],
        [/\/\/.*$/, "comment"],
      ],
    },
  });

  monaco.editor.defineTheme(COMPILERLENS_THEME_ID, {
    base: "vs-dark",
    inherit: true,
    rules: [
      { token: "keyword", foreground: "c084fc", fontStyle: "bold" },
      { token: "type", foreground: "38bdf8", fontStyle: "bold" },
      { token: "constant.language", foreground: "fb923c" },
      { token: "identifier", foreground: "e2e8f0" },
      { token: "number", foreground: "fbbf24" },
      { token: "number.float", foreground: "fbbf24" },
      { token: "string", foreground: "34d399" },
      { token: "string.quote", foreground: "34d399" },
      { token: "string.char", foreground: "6ee7b7" },
      { token: "string.escape", foreground: "22d3ee" },
      { token: "string.escape.invalid", foreground: "f87171", fontStyle: "underline" },
      { token: "string.invalid", foreground: "f87171", fontStyle: "underline" },
      { token: "comment", foreground: "64748b", fontStyle: "italic" },
      { token: "operator", foreground: "93c5fd" },
      { token: "delimiter", foreground: "94a3b8" },
      { token: "invalid", foreground: "f87171", fontStyle: "underline" },
    ],
    colors: {
      "editor.background": "#0b1120",
      "editor.foreground": "#e2e8f0",
      "editorLineNumber.foreground": "#475569",
      "editorLineNumber.activeForeground": "#94a3b8",
      "editorGutter.background": "#0b1120",
      "editor.lineHighlightBackground": "#111c33",
      "editor.selectionBackground": "#334155aa",
      "editorCursor.foreground": "#38bdf8",
      "editorIndentGuide.background1": "#1e293b",
    },
  });
}

function toMarker(
  monaco: typeof Monaco,
  model: Monaco.editor.ITextModel,
  diag: CompilerDiagnosticDTO,
  isRuntime: boolean
): Monaco.editor.IMarkerData {
  const maxLine = Math.max(1, model.getLineCount());
  const startLine = Math.min(Math.max(1, diag.line), maxLine);
  const endLine = Math.min(Math.max(startLine, diag.end_line), maxLine);

  const startMaxCol = model.getLineMaxColumn(startLine);
  const endMaxCol = model.getLineMaxColumn(endLine);

  const startCol = Math.min(Math.max(1, diag.column), startMaxCol);
  let endCol = Math.min(Math.max(1, diag.end_column), endMaxCol);
  if (startLine === endLine && endCol <= startCol) {
    endCol = Math.min(startMaxCol, startCol + 1);
  }

  return {
    severity:
      isRuntime
        ? monaco.MarkerSeverity.Warning
        : diag.severity === "warning"
          ? monaco.MarkerSeverity.Warning
          : monaco.MarkerSeverity.Error,
    startLineNumber: startLine,
    startColumn: startCol,
    endLineNumber: endLine,
    endColumn: endCol,
    code: diag.code,
    source: isRuntime ? "LensVM (Runtime)" : `NovaLang (${diag.phase})`,
    message: `[${diag.code}] ${diag.message}\nFix: ${diag.suggestion}`,
  };
}

export function applyDiagnosticMarkers(
  monaco: typeof Monaco,
  model: Monaco.editor.ITextModel | null,
  result: CompileResponse | null
): void {
  if (!model) {
    return;
  }
  if (!result) {
    monaco.editor.setModelMarkers(model, MARKER_OWNER, []);
    return;
  }

  const markers: Monaco.editor.IMarkerData[] = result.diagnostics.map((d) =>
    toMarker(monaco, model, d, d.phase === "runtime")
  );

  if (result.execution.runtime_error) {
    markers.push(toMarker(monaco, model, result.execution.runtime_error, true));
  }

  monaco.editor.setModelMarkers(model, MARKER_OWNER, markers);
}
