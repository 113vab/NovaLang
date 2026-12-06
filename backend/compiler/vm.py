"""Controlled, deterministic, in-memory Virtual Machine executing LensASM."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any

from compiler.codegen import CodegenResult, TargetInstruction
from compiler.diagnostics import (
    CompilerDiagnostic,
    PhaseName,
    SourceSpan,
    make_diagnostic,
)
from compiler.optimizer import INT64_MAX, INT64_MIN, _c_int_div, _c_int_mod
from compiler.pipeline import ExecutionResult

DEFAULT_MAX_STEPS = 10_000
DEFAULT_MAX_CALL_DEPTH = 64
DEFAULT_MAX_MEMORY_SLOTS = 1_024
DEFAULT_MAX_STRING_LENGTH = 65_536

VALID_REGISTERS: frozenset[str] = frozenset({"R0", "R1", "R2", "RET"})
VALID_CMP_OPCODES: frozenset[str] = frozenset(
    {"CMP_EQ", "CMP_NEQ", "CMP_LT", "CMP_LTE", "CMP_GT", "CMP_GTE"}
)


class _VMTrap(Exception):
    """Internal exception raised when LensVM hits a deterministic runtime guard."""

    def __init__(self, diagnostic: CompilerDiagnostic) -> None:
        super().__init__(diagnostic.message)
        self.diagnostic = diagnostic


@dataclass
class _CallFrame:
    func_name: str
    return_pc: int
    locals_mem: dict[str, Any] = field(default_factory=dict)


def _is_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _is_numeric(val: Any) -> bool:
    return _is_int(val) or isinstance(val, float)


def _format_output_value(val: Any) -> str:
    if isinstance(val, bool):
        return "true" if val else "false"
    return str(val)


class LensVM:
    """Sandboxed virtual machine for executing structured LensASM instructions."""

    def __init__(
        self,
        program: CodegenResult,
        source: str = "",
        *,
        max_steps: int = DEFAULT_MAX_STEPS,
        max_call_depth: int = DEFAULT_MAX_CALL_DEPTH,
        max_memory_slots: int = DEFAULT_MAX_MEMORY_SLOTS,
        max_string_length: int = DEFAULT_MAX_STRING_LENGTH,
    ) -> None:
        self._program = program
        self._instructions = program.instructions
        self._source = source
        self._max_steps = max_steps
        self._max_call_depth = max_call_depth
        self._max_memory_slots = max_memory_slots
        self._max_string_length = max_string_length

        self._registers: dict[str, Any] = {
            "R0": None,
            "R1": None,
            "R2": None,
            "RET": None,
        }
        self._globals: dict[str, Any] = {}
        self._call_stack: list[_CallFrame] = []
        self._arg_stack: list[Any] = []
        self._output: list[str] = []
        self._line_has_items = False
        self._steps = 0
        self._pc = program.entry_address

    def _active_memory_slots(self) -> int:
        return (
            len(self._globals)
            + sum(len(frame.locals_mem) for frame in self._call_stack)
            + len(self._arg_stack)
        )

    def _check_memory_capacity(
        self, instr: TargetInstruction, *, additional: int = 1
    ) -> None:
        projected = self._active_memory_slots() + additional
        if projected > self._max_memory_slots:
            raise self._trap(
                instr,
                code="RUN007",
                category="Memory Allocation Limit Exceeded",
                message=(
                    f"Active memory allocation ({projected} slots) exceeded limit "
                    f"of {self._max_memory_slots} slot(s)"
                ),
                explanation=(
                    "LensVM enforces a bounded memory slot limit across global variables, "
                    "call-frame locals/temporaries, and argument passing."
                ),
                suggestion="Reduce active variables, recursion depth, or increase max_memory_slots.",
            )

    def run(self) -> ExecutionResult:
        """Execute the compiled LensASM program within strict step, stack, and memory bounds."""
        start_time = time.perf_counter()

        try:
            exit_code = self._execute_loop()
            duration_ms = round((time.perf_counter() - start_time) * 1000.0, 3)
            return ExecutionResult(
                executed=True,
                status="completed",
                output="".join(self._output),
                exit_code=exit_code if _is_int(exit_code) else 0,
                steps_executed=self._steps,
                duration_ms=duration_ms,
                runtime_error=None,
            )
        except _VMTrap as trap:
            duration_ms = round((time.perf_counter() - start_time) * 1000.0, 3)
            return ExecutionResult(
                executed=True,
                status="runtime_error",
                output="".join(self._output),
                exit_code=None,
                steps_executed=self._steps,
                duration_ms=duration_ms,
                runtime_error=trap.diagnostic,
            )

    def _trap(
        self,
        instr: TargetInstruction | None,
        *,
        code: str,
        category: str,
        message: str,
        explanation: str,
        suggestion: str,
    ) -> _VMTrap:
        if instr is not None:
            span = instr.span or SourceSpan.point(max(1, instr.source_line), 1, 0)
        else:
            span = SourceSpan.point(1, 1, 0)
        return _VMTrap(
            make_diagnostic(
                diag_id="run_0001",
                phase=PhaseName.RUNTIME,
                code=code,
                category=category,
                message=message,
                span=span,
                source=self._source,
                explanation=explanation,
                suggestion=suggestion,
            )
        )

    def _require_arity(self, instr: TargetInstruction, count: int) -> None:
        if len(instr.operands) < count:
            raise self._trap(
                instr,
                code="RUN006",
                category="Malformed Target Instruction",
                message=f"Instruction '{instr.opcode}' expects at least {count} operand(s), got {len(instr.operands)}",
                explanation="LensVM detected an instruction with missing operands.",
                suggestion="Regenerate LensASM code from valid TAC.",
            )

    def _read_reg(self, reg: str, instr: TargetInstruction) -> Any:
        if reg not in VALID_REGISTERS:
            raise self._trap(
                instr,
                code="RUN006",
                category="Invalid Register Access",
                message=f"Unknown register '{reg}' in '{instr.opcode}'",
                explanation=f"Valid LensVM registers are {', '.join(sorted(VALID_REGISTERS))}.",
                suggestion="Regenerate LensASM code from valid TAC.",
            )
        return self._registers[reg]

    def _write_reg(self, reg: str, value: Any, instr: TargetInstruction) -> None:
        if reg not in VALID_REGISTERS:
            raise self._trap(
                instr,
                code="RUN006",
                category="Invalid Register Access",
                message=f"Unknown destination register '{reg}' in '{instr.opcode}'",
                explanation=f"Valid LensVM registers are {', '.join(sorted(VALID_REGISTERS))}.",
                suggestion="Regenerate LensASM code from valid TAC.",
            )
        self._registers[reg] = value

    def _jump_target(self, instr: TargetInstruction) -> int:
        target = instr.target_address
        if target is None or not (0 <= target < len(self._instructions)):
            raise self._trap(
                instr,
                code="RUN006",
                category="Invalid Jump Destination",
                message=f"Instruction '{instr.opcode}' has invalid target address {target!r}",
                explanation="Branch/call target address is unresolved or outside program bounds.",
                suggestion="Ensure Phase 6 target resolution succeeded without errors.",
            )
        return target

    def _load_slot(self, slot_operand: str, instr: TargetInstruction) -> Any:
        if slot_operand.startswith("[GLOBAL:") and slot_operand.endswith("]"):
            name = slot_operand[8:-1]
            if name not in self._globals:
                raise self._trap(
                    instr,
                    code="RUN006",
                    category="Uninitialized Memory Slot",
                    message=f"Read of uninitialized global slot '{name}'",
                    explanation="Attempted to read a global slot before a value was stored.",
                    suggestion="Ensure the global variable is initialized before reading it.",
                )
            return self._globals[name]
        if slot_operand.startswith("[FP:") and slot_operand.endswith("]"):
            name = slot_operand[4:-1]
            if not self._call_stack:
                raise self._trap(
                    instr,
                    code="RUN006",
                    category="Invalid Frame Access",
                    message=f"Attempted frame read '{name}' outside of an active function frame",
                    explanation="Local frame slot accessed without an active call frame.",
                    suggestion="Ensure local variables are accessed only inside functions.",
                )
            locals_mem = self._call_stack[-1].locals_mem
            if name not in locals_mem:
                raise self._trap(
                    instr,
                    code="RUN006",
                    category="Uninitialized Memory Slot",
                    message=f"Read of uninitialized local slot '{name}'",
                    explanation="Attempted to read a local slot before a value was stored.",
                    suggestion="Initialize the variable before reading it.",
                )
            return locals_mem[name]
        raise self._trap(
            instr,
            code="RUN006",
            category="Invalid Operand",
            message=f"Invalid memory slot operand '{slot_operand}'",
            explanation="LensVM encountered an unrecognized memory slot operand.",
            suggestion="Regenerate LensASM code from valid TAC.",
        )

    def _store_slot(self, slot_operand: str, value: Any, instr: TargetInstruction) -> None:
        if slot_operand.startswith("[GLOBAL:") and slot_operand.endswith("]"):
            name = slot_operand[8:-1]
            if name not in self._globals:
                self._check_memory_capacity(instr, additional=1)
            self._globals[name] = value
            return
        if slot_operand.startswith("[FP:") and slot_operand.endswith("]"):
            if not self._call_stack:
                raise self._trap(
                    instr,
                    code="RUN006",
                    category="Invalid Frame Access",
                    message="Attempted frame write outside of an active function frame",
                    explanation="Local frame slot written without an active call frame.",
                    suggestion="Ensure local slots are written inside functions.",
                )
            name = slot_operand[4:-1]
            locals_mem = self._call_stack[-1].locals_mem
            if name not in locals_mem:
                self._check_memory_capacity(instr, additional=1)
            locals_mem[name] = value
            return
        raise self._trap(
            instr,
            code="RUN006",
            category="Invalid Operand",
            message=f"Invalid memory slot operand '{slot_operand}'",
            explanation="LensVM encountered an unrecognized memory slot operand.",
            suggestion="Regenerate LensASM code from valid TAC.",
        )

    def _check_int64(self, value: int, instr: TargetInstruction, op_desc: str) -> int:
        if value < INT64_MIN or value > INT64_MAX:
            raise self._trap(
                instr,
                code="RUN004",
                category="Runtime Integer Overflow",
                message=f"Signed 64-bit integer overflow in {op_desc} (result {value})",
                explanation=(
                    f"LensC 'int' values must remain within [{INT64_MIN}, {INT64_MAX}]; "
                    f"the runtime result {value} exceeded 64-bit signed bounds."
                ),
                suggestion="Use smaller integer operands or 'float' for larger magnitudes.",
            )
        return value

    def _check_finite(self, value: float, instr: TargetInstruction, op_desc: str) -> float:
        if not math.isfinite(value):
            raise self._trap(
                instr,
                code="RUN005",
                category="Non-Finite Floating-Point Result",
                message=f"Non-finite floating-point result ({value}) in {op_desc}",
                explanation="Floating-point arithmetic produced NaN or infinity.",
                suggestion="Check operands to avoid overflow or indeterminate floating-point operations.",
            )
        return value

    def _execute_loop(self) -> Any:
        n_instr = len(self._instructions)
        if not (0 <= self._pc < n_instr):
            raise self._trap(
                None,
                code="RUN006",
                category="Invalid Program Entry",
                message=f"Program entry address {self._pc} is outside instruction bounds [0, {n_instr - 1}]",
                explanation="LensVM cannot start execution without a valid instruction stream.",
                suggestion="Ensure target code generation produced executable instructions.",
            )

        while 0 <= self._pc < n_instr:
            instr = self._instructions[self._pc]
            self._steps += 1
            if self._steps > self._max_steps:
                raise self._trap(
                    instr,
                    code="RUN002",
                    category="Execution Step Limit Exceeded",
                    message=f"Program exceeded maximum execution limit of {self._max_steps} step(s)",
                    explanation=(
                        "LensVM terminated execution to guard against an infinite loop or runaway computation."
                    ),
                    suggestion="Check loop termination conditions or increase max_steps.",
                )

            op = instr.opcode
            args = instr.operands

            if op == "HALT":
                return self._registers.get("RET")

            if op == "LABEL":
                self._pc += 1
                continue

            if op == "LOAD_CONST":
                self._require_arity(instr, 2)
                self._write_reg(args[0], instr.imm_value, instr)
                self._pc += 1
                continue

            if op == "LOAD":
                self._require_arity(instr, 2)
                self._write_reg(args[0], self._load_slot(args[1], instr), instr)
                self._pc += 1
                continue

            if op == "STORE":
                self._require_arity(instr, 2)
                self._store_slot(args[0], self._read_reg(args[1], instr), instr)
                self._pc += 1
                continue

            if op == "MOV":
                self._require_arity(instr, 2)
                self._write_reg(args[0], self._read_reg(args[1], instr), instr)
                self._pc += 1
                continue

            if op in ("ADD", "SUB", "MUL", "DIV", "MOD"):
                self._require_arity(instr, 3)
                dst, r1, r2 = args[0], args[1], args[2]
                a = self._read_reg(r1, instr)
                b = self._read_reg(r2, instr)
                if op == "ADD":
                    if isinstance(a, str) and isinstance(b, str):
                        combined = a + b
                        if len(combined) > self._max_string_length:
                            raise self._trap(
                                instr,
                                code="RUN007",
                                category="Memory Allocation Limit Exceeded",
                                message=f"String length {len(combined)} exceeded limit of {self._max_string_length} chars",
                                explanation="String concatenation exceeded LensVM's string memory cap.",
                                suggestion="Reduce concatenated string size.",
                            )
                        self._write_reg(dst, combined, instr)
                    elif _is_int(a) and _is_int(b):
                        self._write_reg(dst, self._check_int64(a + b, instr, "addition"), instr)
                    elif _is_numeric(a) and _is_numeric(b):
                        self._write_reg(dst, self._check_finite(float(a) + float(b), instr, "addition"), instr)
                    else:
                        raise self._trap(
                            instr,
                            code="RUN006",
                            category="Runtime Type Error",
                            message=f"Invalid operand types for ADD: {type(a).__name__}, {type(b).__name__}",
                            explanation="ADD requires numeric operands or two strings.",
                            suggestion="Ensure type checking passed before execution.",
                        )
                elif op == "SUB":
                    if _is_int(a) and _is_int(b):
                        self._write_reg(dst, self._check_int64(a - b, instr, "subtraction"), instr)
                    elif _is_numeric(a) and _is_numeric(b):
                        self._write_reg(dst, self._check_finite(float(a) - float(b), instr, "subtraction"), instr)
                    else:
                        raise self._trap(
                            instr,
                            code="RUN006",
                            category="Runtime Type Error",
                            message=f"Invalid operand types for SUB: {type(a).__name__}, {type(b).__name__}",
                            explanation="SUB requires numeric operands.",
                            suggestion="Ensure type checking passed before execution.",
                        )
                elif op == "MUL":
                    if _is_int(a) and _is_int(b):
                        self._write_reg(dst, self._check_int64(a * b, instr, "multiplication"), instr)
                    elif _is_numeric(a) and _is_numeric(b):
                        self._write_reg(dst, self._check_finite(float(a) * float(b), instr, "multiplication"), instr)
                    else:
                        raise self._trap(
                            instr,
                            code="RUN006",
                            category="Runtime Type Error",
                            message=f"Invalid operand types for MUL: {type(a).__name__}, {type(b).__name__}",
                            explanation="MUL requires numeric operands.",
                            suggestion="Ensure type checking passed before execution.",
                        )
                elif op == "DIV":
                    if not (_is_numeric(a) and _is_numeric(b)):
                        raise self._trap(
                            instr,
                            code="RUN006",
                            category="Runtime Type Error",
                            message=f"Invalid operand types for DIV: {type(a).__name__}, {type(b).__name__}",
                            explanation="DIV requires numeric operands.",
                            suggestion="Ensure type checking passed before execution.",
                        )
                    if b == 0 or b == 0.0:
                        raise self._trap(
                            instr,
                            code="RUN001",
                            category="Runtime Division by Zero",
                            message="Division by zero encountered during program execution",
                            explanation="The divisor evaluated to 0 at runtime, which is undefined.",
                            suggestion="Ensure the divisor is non-zero before performing '/'.",
                        )
                    if _is_int(a) and _is_int(b):
                        self._write_reg(dst, self._check_int64(_c_int_div(a, b), instr, "division"), instr)
                    else:
                        self._write_reg(dst, self._check_finite(float(a) / float(b), instr, "division"), instr)
                elif op == "MOD":
                    if not (_is_int(a) and _is_int(b)):
                        raise self._trap(
                            instr,
                            code="RUN006",
                            category="Runtime Type Error",
                            message=f"Invalid operand types for MOD: {type(a).__name__}, {type(b).__name__}",
                            explanation="MOD requires integer operands.",
                            suggestion="Ensure type checking passed before execution.",
                        )
                    if b == 0:
                        raise self._trap(
                            instr,
                            code="RUN001",
                            category="Runtime Division by Zero",
                            message="Modulo by zero encountered during program execution",
                            explanation="The divisor of '%' evaluated to 0 at runtime.",
                            suggestion="Ensure the modulo divisor is non-zero before performing '%'.",
                        )
                    self._write_reg(dst, self._check_int64(_c_int_mod(a, b), instr, "modulo"), instr)
                self._pc += 1
                continue

            if op == "NEG":
                self._require_arity(instr, 2)
                dst, r1 = args[0], args[1]
                val = self._read_reg(r1, instr)
                if _is_int(val):
                    self._write_reg(dst, self._check_int64(-val, instr, "unary negation"), instr)
                elif isinstance(val, float):
                    self._write_reg(dst, self._check_finite(-val, instr, "unary negation"), instr)
                else:
                    raise self._trap(
                        instr,
                        code="RUN006",
                        category="Runtime Type Error",
                        message=f"Invalid operand type for NEG: {type(val).__name__}",
                        explanation="NEG requires a numeric operand.",
                        suggestion="Ensure type checking passed before execution.",
                    )
                self._pc += 1
                continue

            if op == "NOT":
                self._require_arity(instr, 2)
                dst, r1 = args[0], args[1]
                self._write_reg(dst, not bool(self._read_reg(r1, instr)), instr)
                self._pc += 1
                continue

            if op == "I2F":
                self._require_arity(instr, 2)
                dst, r1 = args[0], args[1]
                val = self._read_reg(r1, instr)
                if not _is_numeric(val):
                    raise self._trap(
                        instr,
                        code="RUN006",
                        category="Runtime Type Error",
                        message=f"Invalid operand type for I2F: {type(val).__name__}",
                        explanation="I2F requires a numeric operand.",
                        suggestion="Ensure type checking passed before execution.",
                    )
                self._write_reg(dst, float(val), instr)
                self._pc += 1
                continue

            if op in VALID_CMP_OPCODES:
                self._require_arity(instr, 3)
                dst, r1, r2 = args[0], args[1], args[2]
                a = self._read_reg(r1, instr)
                b = self._read_reg(r2, instr)
                if op == "CMP_EQ":
                    res = a == b
                elif op == "CMP_NEQ":
                    res = a != b
                elif op == "CMP_LT":
                    res = a < b
                elif op == "CMP_LTE":
                    res = a <= b
                elif op == "CMP_GT":
                    res = a > b
                else:  # CMP_GTE
                    res = a >= b
                self._write_reg(dst, res, instr)
                self._pc += 1
                continue

            if op == "JMP":
                self._pc = self._jump_target(instr)
                continue

            if op == "JZ":
                self._require_arity(instr, 2)
                cond = self._read_reg(args[0], instr)
                if not cond:
                    self._pc = self._jump_target(instr)
                else:
                    self._pc += 1
                continue

            if op == "PUSH_ARG":
                self._require_arity(instr, 1)
                self._check_memory_capacity(instr, additional=1)
                self._arg_stack.append(self._read_reg(args[0], instr))
                self._pc += 1
                continue

            if op == "CALL":
                self._require_arity(instr, 2)
                fn_name = args[0]
                try:
                    expected_argc = int(args[1])
                except ValueError as exc:
                    raise self._trap(
                        instr,
                        code="RUN006",
                        category="Malformed Function Metadata",
                        message=f"Invalid argument count '{args[1]}' in CALL '{fn_name}'",
                        explanation="CALL expects an integer argument count.",
                        suggestion="Regenerate LensASM code from valid TAC.",
                    ) from exc

                target = self._jump_target(instr)
                target_instr = self._instructions[target]
                if (
                    target_instr.opcode != "ENTER"
                    or not target_instr.operands
                    or target_instr.operands[0] != fn_name
                    or len(target_instr.operands) - 1 != expected_argc
                ):
                    raise self._trap(
                        instr,
                        code="RUN006",
                        category="Malformed Function Metadata",
                        message=f"CALL target at {target} does not match function '{fn_name}/{expected_argc}'",
                        explanation="CALL target instruction must be a matching ENTER header.",
                        suggestion="Verify Phase 6 function table resolution.",
                    )

                if len(self._arg_stack) < expected_argc:
                    raise self._trap(
                        instr,
                        code="RUN006",
                        category="Malformed Call Stack",
                        message=f"CALL '{fn_name}' expects {expected_argc} pushed arg(s), found {len(self._arg_stack)}",
                        explanation="Argument stack underflow prior to function entry.",
                        suggestion="Ensure PUSH_ARG precedes CALL for every parameter.",
                    )

                if len(self._call_stack) >= self._max_call_depth:
                    raise self._trap(
                        instr,
                        code="RUN003",
                        category="Call Stack Overflow",
                        message=f"Call stack depth exceeded limit of {self._max_call_depth} calling '{fn_name}'",
                        explanation=(
                            "Deep or infinite recursion exceeded LensVM's maximum call stack depth."
                        ),
                        suggestion="Ensure recursive functions reach a valid base case.",
                    )
                self._call_stack.append(_CallFrame(func_name=fn_name, return_pc=self._pc + 1))
                self._pc = target
                continue

            if op == "ENTER":
                self._require_arity(instr, 1)
                if not self._call_stack or self._call_stack[-1].func_name != args[0]:
                    raise self._trap(
                        instr,
                        code="RUN006",
                        category="Malformed Call Frame",
                        message=f"ENTER '{args[0]}' executed without matching CALL frame",
                        explanation="ENTER requires an active call frame pushed by CALL.",
                        suggestion="Ensure functions are invoked via CALL.",
                    )
                params = args[1:]
                frame = self._call_stack[-1]
                argc = len(params)
                if argc > 0:
                    if len(self._arg_stack) < argc:
                        raise self._trap(
                            instr,
                            code="RUN006",
                            category="Malformed Call Stack",
                            message=f"ENTER '{args[0]}' expects {argc} arg(s), found {len(self._arg_stack)}",
                            explanation="Argument stack underflow during parameter binding.",
                            suggestion="Ensure PUSH_ARG precedes CALL for every parameter.",
                        )
                    passed = self._arg_stack[-argc:]
                    del self._arg_stack[-argc:]
                    # Transfer from arg_stack to frame locals (net delta = 0, but still guard distinct params)
                    for p_name, p_val in zip(params, passed):
                        frame.locals_mem[p_name] = p_val
                self._pc += 1
                continue

            if op == "LEAVE":
                self._require_arity(instr, 1)
                if not self._call_stack or self._call_stack[-1].func_name != args[0]:
                    raise self._trap(
                        instr,
                        code="RUN006",
                        category="Malformed Call Frame",
                        message=f"LEAVE '{args[0]}' does not match active call frame",
                        explanation="LEAVE encountered without a matching active call frame.",
                        suggestion="Ensure LEAVE pairs with ENTER/CALL.",
                    )
                self._pc += 1
                continue

            if op == "RET":
                if not self._call_stack:
                    raise self._trap(
                        instr,
                        code="RUN006",
                        category="Malformed Call Frame",
                        message="RET executed with empty call stack",
                        explanation="RET requires an active call frame to return from.",
                        suggestion="Ensure RET is only executed inside called functions.",
                    )
                frame = self._call_stack.pop()
                if not (0 <= frame.return_pc < n_instr):
                    raise self._trap(
                        instr,
                        code="RUN006",
                        category="Invalid Return Address",
                        message=f"Invalid return address {frame.return_pc} from '{frame.func_name}'",
                        explanation="Saved return address lies outside program bounds.",
                        suggestion="Ensure CALL/RET integrity.",
                    )
                self._pc = frame.return_pc
                continue

            if op == "OUT":
                self._require_arity(instr, 1)
                if self._line_has_items:
                    self._output.append(" ")
                self._output.append(_format_output_value(self._read_reg(args[0], instr)))
                self._line_has_items = True
                self._pc += 1
                continue

            if op == "OUT_NL":
                self._output.append("\n")
                self._line_has_items = False
                self._pc += 1
                continue

            raise self._trap(
                instr,
                code="RUN006",
                category="Unknown Target Instruction",
                message=f"Unknown LensASM opcode '{op}'",
                explanation="LensVM encountered an opcode without an execution handler.",
                suggestion="Regenerate LensASM code from valid TAC.",
            )

        raise self._trap(
            self._instructions[-1] if self._instructions else None,
            code="RUN006",
            category="Missing HALT Instruction",
            message="Program execution reached end of instruction stream without HALT",
            explanation="Every LensASM program must terminate explicitly with HALT.",
            suggestion="Ensure CodeGenerator emitted bootstrap HALT.",
        )


def run_vm_execution(
    source: str,
    codegen_artifact: Any,
    max_steps: int,
    *,
    max_memory_slots: int = DEFAULT_MAX_MEMORY_SLOTS,
) -> ExecutionResult:
    """Pipeline VM handler executing compiled LensASM target code."""
    program: CodegenResult = codegen_artifact
    return LensVM(
        program,
        source,
        max_steps=max_steps,
        max_memory_slots=max_memory_slots,
    ).run()
