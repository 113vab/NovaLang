"""Phase 6: Target Code Generator translating optimized TAC into LensASM."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from compiler.diagnostics import (
    CompilerDiagnostic,
    PhaseName,
    Severity,
    SourceSpan,
    make_diagnostic,
)
from compiler.ir_generator import TACInstruction, TACOp
from compiler.optimizer import OptimizationResult, _partition_tac, parse_tac_literal
from compiler.pipeline import PhaseOutcome

TAC_BINARY_TO_ASM: dict[TACOp, str] = {
    TACOp.ADD: "ADD",
    TACOp.SUB: "SUB",
    TACOp.MUL: "MUL",
    TACOp.DIV: "DIV",
    TACOp.MOD: "MOD",
    TACOp.EQ: "CMP_EQ",
    TACOp.NEQ: "CMP_NEQ",
    TACOp.LT: "CMP_LT",
    TACOp.LTE: "CMP_LTE",
    TACOp.GT: "CMP_GT",
    TACOp.GTE: "CMP_GTE",
}


@dataclass(frozen=True)
class FunctionMetadata:
    """Target function table entry."""

    name: str
    entry_address: int
    params: list[str]
    local_slots: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "entry_address": self.entry_address,
            "params": list(self.params),
            "local_slots": list(self.local_slots),
        }


@dataclass
class TargetInstruction:
    """Single executable LensASM virtual-machine instruction."""

    address: int
    opcode: str
    operands: list[str]
    formatted: str
    comment: str
    source_line: int
    function_context: str
    span: SourceSpan | None = None
    tac_id: str | None = None
    target_address: int | None = None
    imm_value: int | float | bool | str | None = None
    imm_type: str | None = None
    value_type: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "address": self.address,
            "opcode": self.opcode,
            "operands": list(self.operands),
            "target_address": self.target_address,
            "formatted": self.formatted,
            "comment": self.comment,
            "source_line": self.source_line,
            "function_context": self.function_context,
            "tac_id": self.tac_id,
            "span": (
                {
                    "line": self.span.line,
                    "column": self.span.column,
                    "end_line": self.span.end_line,
                    "end_column": self.span.end_column,
                }
                if self.span is not None
                else None
            ),
        }


@dataclass
class CodegenResult:
    """Complete Phase 6 output: executable LensASM program and metadata."""

    instructions: list[TargetInstruction]
    function_table: dict[str, FunctionMetadata]
    label_table: dict[str, int]
    global_slots: list[str]
    registers_used: list[str]
    entry_address: int
    main_address: int | None
    diagnostics: list[CompilerDiagnostic] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(d.severity == Severity.ERROR for d in self.diagnostics)

    def to_dict(self) -> dict[str, Any]:
        return {
            "instruction_count": len(self.instructions),
            "entry_address": self.entry_address,
            "main_address": self.main_address,
            "registers_used": list(self.registers_used),
            "global_slots": list(self.global_slots),
            "function_table": {
                name: meta.to_dict() for name, meta in self.function_table.items()
            },
            "label_table": dict(self.label_table),
            "instructions": [ins.to_dict() for ins in self.instructions],
        }


class CodeGenerator:
    """Translates optimized TAC into register-and-frame LensASM instructions."""

    def __init__(self, opt_result: OptimizationResult, source: str = "") -> None:
        self._opt = opt_result
        self._source = source
        self._instructions: list[TargetInstruction] = []
        self._function_table: dict[str, FunctionMetadata] = {}
        self._scoped_labels: dict[tuple[str, str], int] = {}
        self._label_table: dict[str, int] = {}
        self._pending_label_refs: list[tuple[int, str, str]] = []  # (addr, ctx, label)
        self._pending_call_refs: list[tuple[int, str]] = []  # (addr, func_name)
        self._global_slots: set[str] = set(opt_result.global_symbols)
        self._used_registers: set[str] = set()
        self._diagnostics: list[CompilerDiagnostic] = []
        self._diag_counter = 0

    def generate(self) -> CodegenResult:
        """Emit LensASM instructions, resolve jump/call targets, and build metadata."""
        partitions = _partition_tac(self._opt.instructions)
        global_parts: list[list[TACInstruction]] = []
        function_parts: list[list[TACInstruction]] = []

        for part in partitions:
            if not part:
                continue
            if part[0].op == TACOp.FUNC_BEGIN:
                function_parts.append(part)
            else:
                global_parts.append(part)

        # 1. Emit <global> initialization preamble starting at address 0
        for g_part in global_parts:
            for instr in g_part:
                self._lower_tac_instruction(instr, "<global>")

        # 2. Emit program bootstrap: CALL main, 0 -> HALT
        bootstrap_call_addr = self._emit(
            "CALL",
            ["main", "0"],
            comment="; program entry: invoke main()",
            source_line=0,
            function_context="<bootstrap>",
        )
        self._pending_call_refs.append((bootstrap_call_addr, "main"))
        self._emit(
            "HALT",
            [],
            comment="; terminate program with exit code in RET",
            source_line=0,
            function_context="<bootstrap>",
        )

        # 3. Emit each function body
        for fn_part in function_parts:
            self._emit_function_partition(fn_part)

        # 4. Resolve all label and function call addresses
        self._resolve_references()

        main_meta = self._function_table.get("main")
        ordered_regs = [r for r in ("R0", "R1", "R2", "RET") if r in self._used_registers]

        return CodegenResult(
            instructions=self._instructions,
            function_table=self._function_table,
            label_table=self._label_table,
            global_slots=sorted(self._global_slots),
            registers_used=ordered_regs,
            entry_address=0,
            main_address=main_meta.entry_address if main_meta else None,
            diagnostics=self._diagnostics,
        )

    # ------------------------------------------------------------------
    # Emitters & Operand Lowering
    # ------------------------------------------------------------------

    def _emit(
        self,
        opcode: str,
        operands: list[str],
        *,
        comment: str = "",
        source_line: int = 0,
        function_context: str = "<global>",
        span: SourceSpan | None = None,
        tac_id: str | None = None,
        imm_value: int | float | bool | str | None = None,
        imm_type: str | None = None,
        value_type: str | None = None,
    ) -> int:
        addr = len(self._instructions)
        op_str = ", ".join(operands)
        formatted = f"{addr:04d}: {opcode:<10} {op_str}".rstrip()
        for reg in operands:
            if reg in ("R0", "R1", "R2", "RET"):
                self._used_registers.add(reg)
        self._instructions.append(
            TargetInstruction(
                address=addr,
                opcode=opcode,
                operands=operands,
                formatted=formatted,
                comment=comment,
                source_line=source_line,
                function_context=function_context,
                span=span,
                tac_id=tac_id,
                imm_value=imm_value,
                imm_type=imm_type,
                value_type=value_type,
            )
        )
        return addr

    def _slot_operand(self, name: str, fn_ctx: str) -> str:
        if fn_ctx == "<global>" or name in self._opt.global_symbols:
            self._global_slots.add(name)
            return f"[GLOBAL:{name}]"
        return f"[FP:{name}]"

    def _emit_load(
        self,
        dst_reg: str,
        operand: str,
        tac: TACInstruction,
        fn_ctx: str,
    ) -> None:
        lit = parse_tac_literal(operand)
        if lit is not None:
            val, typ = lit
            self._emit(
                "LOAD_CONST",
                [dst_reg, operand],
                comment=f"; {tac.formatted}" if tac.formatted else "",
                source_line=tac.source_line,
                function_context=fn_ctx,
                span=tac.span,
                tac_id=tac.id,
                imm_value=val,
                imm_type=typ,
            )
        else:
            self._emit(
                "LOAD",
                [dst_reg, self._slot_operand(operand, fn_ctx)],
                comment=f"; {tac.formatted}" if tac.formatted else "",
                source_line=tac.source_line,
                function_context=fn_ctx,
                span=tac.span,
                tac_id=tac.id,
            )

    def _emit_store(
        self,
        target_name: str,
        src_reg: str,
        tac: TACInstruction,
        fn_ctx: str,
    ) -> None:
        self._emit(
            "STORE",
            [self._slot_operand(target_name, fn_ctx), src_reg],
            comment=f"; {tac.formatted}",
            source_line=tac.source_line,
            function_context=fn_ctx,
            span=tac.span,
            tac_id=tac.id,
        )

    # ------------------------------------------------------------------
    # Function & TAC Lowering
    # ------------------------------------------------------------------

    def _emit_function_partition(self, fn_part: list[TACInstruction]) -> None:
        begin_instr = fn_part[0]
        fn_name = begin_instr.arg1 or "<unknown>"

        params: list[str] = []
        local_slots: list[str] = []
        seen_locals: set[str] = set()

        for instr in fn_part:
            if instr.op == TACOp.FUNC_PARAM and instr.arg1:
                params.append(instr.arg1)
                if instr.arg1 not in seen_locals:
                    seen_locals.add(instr.arg1)
                    local_slots.append(instr.arg1)
            if (
                instr.result is not None
                and instr.op != TACOp.IF_FALSE_GOTO
                and instr.result not in self._opt.global_symbols
                and instr.result not in seen_locals
            ):
                seen_locals.add(instr.result)
                local_slots.append(instr.result)

        entry_addr = self._emit(
            "ENTER",
            [fn_name, *params],
            comment=f"; function {fn_name}({', '.join(params)})",
            source_line=begin_instr.source_line,
            function_context=fn_name,
            span=begin_instr.span,
            tac_id=begin_instr.id,
        )
        if fn_name in self._function_table:
            self._emit_codegen_error(
                code="CGN004",
                category="Duplicate Function Definition",
                message=f"Duplicate function definition '{fn_name}' in target codegen",
                span=begin_instr.span or SourceSpan.point(max(1, begin_instr.source_line), 1, 0),
                explanation=f"Function '{fn_name}' already has an entry point in the target function table.",
                suggestion="Ensure each function name is emitted once.",
            )
            return
        self._function_table[fn_name] = FunctionMetadata(
            name=fn_name,
            entry_address=entry_addr,
            params=params,
            local_slots=local_slots,
        )

        for instr in fn_part[1:]:
            if instr.op == TACOp.FUNC_PARAM:
                continue
            if instr.op == TACOp.FUNC_END:
                if not self._instructions or self._instructions[-1].opcode != "RET":
                    self._emit(
                        "LEAVE",
                        [fn_name],
                        comment=f"; implicit return from {fn_name}",
                        source_line=instr.source_line,
                        function_context=fn_name,
                        span=instr.span,
                        tac_id=instr.id,
                    )
                    self._emit(
                        "RET",
                        [],
                        source_line=instr.source_line,
                        function_context=fn_name,
                        span=instr.span,
                        tac_id=instr.id,
                    )
                continue
            self._lower_tac_instruction(instr, fn_name)

    def _lower_tac_instruction(self, tac: TACInstruction, fn_ctx: str) -> None:
        op = tac.op

        if op == TACOp.ASSIGN and tac.result is not None and tac.arg1 is not None:
            self._emit_load("R0", tac.arg1, tac, fn_ctx)
            self._emit_store(tac.result, "R0", tac, fn_ctx)
            return

        if op in TAC_BINARY_TO_ASM and tac.result is not None and tac.arg1 is not None and tac.arg2 is not None:
            self._emit_load("R0", tac.arg1, tac, fn_ctx)
            self._emit_load("R1", tac.arg2, tac, fn_ctx)
            asm_op = TAC_BINARY_TO_ASM[op]
            self._emit(
                asm_op,
                ["R2", "R0", "R1"],
                comment=f"; {tac.formatted}",
                source_line=tac.source_line,
                function_context=fn_ctx,
                span=tac.span,
                tac_id=tac.id,
                value_type=tac.value_type,
            )
            self._emit_store(tac.result, "R2", tac, fn_ctx)
            return

        if op in (TACOp.NEG, TACOp.NOT, TACOp.INT_TO_FLOAT) and tac.result is not None and tac.arg1 is not None:
            self._emit_load("R0", tac.arg1, tac, fn_ctx)
            asm_op = "I2F" if op == TACOp.INT_TO_FLOAT else op.value
            self._emit(
                asm_op,
                ["R1", "R0"],
                comment=f"; {tac.formatted}",
                source_line=tac.source_line,
                function_context=fn_ctx,
                span=tac.span,
                tac_id=tac.id,
                value_type=tac.value_type,
            )
            self._emit_store(tac.result, "R1", tac, fn_ctx)
            return

        if op == TACOp.LABEL and tac.arg1 is not None:
            if (fn_ctx, tac.arg1) in self._scoped_labels:
                self._emit_codegen_error(
                    code="CGN004",
                    category="Duplicate Label",
                    message=f"Duplicate label '{tac.arg1}' in '{fn_ctx}'",
                    span=tac.span or SourceSpan.point(max(1, tac.source_line), 1, 0),
                    explanation=f"Label '{tac.arg1}' is defined more than once inside '{fn_ctx}'.",
                    suggestion="Ensure every control-flow label inside a function is unique.",
                )
                return
            addr = self._emit(
                "LABEL",
                [tac.arg1],
                comment=f"; {tac.formatted}",
                source_line=tac.source_line,
                function_context=fn_ctx,
                span=tac.span,
                tac_id=tac.id,
            )
            self._scoped_labels[(fn_ctx, tac.arg1)] = addr
            self._label_table[f"{fn_ctx}:{tac.arg1}" if fn_ctx != "<global>" else tac.arg1] = addr
            return

        if op == TACOp.GOTO and tac.arg1 is not None:
            addr = self._emit(
                "JMP",
                [tac.arg1],
                comment=f"; {tac.formatted}",
                source_line=tac.source_line,
                function_context=fn_ctx,
                span=tac.span,
                tac_id=tac.id,
            )
            self._pending_label_refs.append((addr, fn_ctx, tac.arg1))
            return

        if op == TACOp.IF_FALSE_GOTO and tac.arg1 is not None and tac.result is not None:
            self._emit_load("R0", tac.arg1, tac, fn_ctx)
            addr = self._emit(
                "JZ",
                ["R0", tac.result],
                comment=f"; {tac.formatted}",
                source_line=tac.source_line,
                function_context=fn_ctx,
                span=tac.span,
                tac_id=tac.id,
            )
            self._pending_label_refs.append((addr, fn_ctx, tac.result))
            return

        if op == TACOp.PARAM and tac.arg1 is not None:
            self._emit_load("R0", tac.arg1, tac, fn_ctx)
            self._emit(
                "PUSH_ARG",
                ["R0"],
                comment=f"; {tac.formatted}",
                source_line=tac.source_line,
                function_context=fn_ctx,
                span=tac.span,
                tac_id=tac.id,
            )
            return

        if op == TACOp.CALL and tac.arg1 is not None:
            argc = tac.arg2 or "0"
            addr = self._emit(
                "CALL",
                [tac.arg1, argc],
                comment=f"; {tac.formatted}",
                source_line=tac.source_line,
                function_context=fn_ctx,
                span=tac.span,
                tac_id=tac.id,
            )
            self._pending_call_refs.append((addr, tac.arg1))
            if tac.result is not None:
                self._emit_store(tac.result, "RET", tac, fn_ctx)
            return

        if op == TACOp.RETURN:
            if tac.arg1 is not None:
                self._emit_load("RET", tac.arg1, tac, fn_ctx)
            self._emit(
                "LEAVE",
                [fn_ctx],
                comment=f"; {tac.formatted}",
                source_line=tac.source_line,
                function_context=fn_ctx,
                span=tac.span,
                tac_id=tac.id,
            )
            self._emit(
                "RET",
                [],
                source_line=tac.source_line,
                function_context=fn_ctx,
                span=tac.span,
                tac_id=tac.id,
            )
            return

        if op == TACOp.PRINT and tac.arg1 is not None:
            self._emit_load("R0", tac.arg1, tac, fn_ctx)
            self._emit(
                "OUT",
                ["R0"],
                comment=f"; {tac.formatted}",
                source_line=tac.source_line,
                function_context=fn_ctx,
                span=tac.span,
                tac_id=tac.id,
            )
            return

        if op == TACOp.PRINT_NEWLINE:
            self._emit(
                "OUT_NL",
                [],
                comment="; newline",
                source_line=tac.source_line,
                function_context=fn_ctx,
                span=tac.span,
                tac_id=tac.id,
            )
            return

        self._emit_codegen_error(
            code="CGN003",
            category="Unsupported TAC Operation",
            message=f"Unsupported TAC operation '{op.value}' in code generation",
            span=tac.span or SourceSpan.point(max(1, tac.source_line), 1, 0),
            explanation=f"The code generator does not have a lowering rule for '{op.value}'.",
            suggestion="Ensure TAC only uses supported LensC intermediate operations.",
        )

    # ------------------------------------------------------------------
    # Resolution & Diagnostics
    # ------------------------------------------------------------------

    def _emit_codegen_error(
        self,
        *,
        code: str,
        category: str,
        message: str,
        span: SourceSpan,
        explanation: str,
        suggestion: str,
    ) -> None:
        self._diag_counter += 1
        self._diagnostics.append(
            make_diagnostic(
                diag_id=f"cgn_{self._diag_counter:04d}",
                phase=PhaseName.TARGET_CODEGEN,
                code=code,
                category=category,
                message=message,
                span=span,
                source=self._source,
                explanation=explanation,
                suggestion=suggestion,
            )
        )

    def _resolve_references(self) -> None:
        for addr, ctx, label in self._pending_label_refs:
            target = self._scoped_labels.get((ctx, label))
            if target is None:
                instr = self._instructions[addr]
                self._emit_codegen_error(
                    code="CGN001",
                    category="Unresolved Branch Label",
                    message=f"Jump target label '{label}' not found in '{ctx}'",
                    span=instr.span or SourceSpan.point(max(1, instr.source_line), 1, 0),
                    explanation=f"A branch instruction attempted to target undefined label '{label}'.",
                    suggestion="Verify control-flow label generation and optimization.",
                )
            else:
                self._instructions[addr].target_address = target

        for addr, fn_name in self._pending_call_refs:
            meta = self._function_table.get(fn_name)
            if meta is None:
                instr = self._instructions[addr]
                self._emit_codegen_error(
                    code="CGN002",
                    category="Unresolved Function Target",
                    message=f"Call target function '{fn_name}' has no emitted entry point",
                    span=instr.span or SourceSpan.point(max(1, instr.source_line), 1, 0),
                    explanation=f"Function '{fn_name}' was called but not present in the target function table.",
                    suggestion="Ensure the function is defined and passed semantic analysis.",
                )
            else:
                self._instructions[addr].target_address = meta.entry_address


def run_codegen_phase(
    source: str,
    opt_artifact: Any,
    _options: dict[str, Any],
) -> PhaseOutcome:
    """Pipeline handler for Phase 6: Target Code Generation."""
    opt_result: OptimizationResult = opt_artifact
    result = CodeGenerator(opt_result, source).generate()

    if not result.ok:
        err_count = sum(1 for d in result.diagnostics if d.severity == Severity.ERROR)
        return PhaseOutcome(
            artifact=None,
            data=None,
            summary=f"Target Code Generation failed with {err_count} error(s)",
            diagnostics=result.diagnostics,
        )

    return PhaseOutcome(
        artifact=result,
        data=result.to_dict(),
        summary=f"{len(result.instructions)} LensASM instructions emitted",
        diagnostics=result.diagnostics,
    )
