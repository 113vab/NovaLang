"""Phase 5: Semantics-preserving TAC Optimizer (Constant Folding, Propagation, DCE, Unreachable)."""

from __future__ import annotations

import ast as py_ast
import json
import math
from dataclasses import dataclass, field, replace
from typing import Any, Literal

from compiler.diagnostics import CompilerDiagnostic, Severity
from compiler.ir_generator import (
    BINARY_OP_SYMBOL,
    IRResult,
    TACInstruction,
    TACOp,
    encode_literal,
    format_tac_instruction,
)
from compiler.pipeline import PhaseOutcome

OptimizationTechnique = Literal[
    "constant_folding",
    "constant_propagation",
    "dead_code_elimination",
    "unreachable_code_elimination",
]

INT64_MIN = -9_223_372_036_854_775_808
INT64_MAX = 9_223_372_036_854_775_807

PURE_VALUE_OPS: frozenset[TACOp] = frozenset(
    {
        TACOp.ASSIGN,
        TACOp.ADD,
        TACOp.SUB,
        TACOp.MUL,
        TACOp.DIV,
        TACOp.MOD,
        TACOp.NEG,
        TACOp.NOT,
        TACOp.EQ,
        TACOp.NEQ,
        TACOp.LT,
        TACOp.LTE,
        TACOp.GT,
        TACOp.GTE,
        TACOp.INT_TO_FLOAT,
    }
)


def parse_tac_literal(operand: str | None) -> tuple[Any, str] | None:
    """Parse an encoded TAC literal operand into `(python_value, lensc_type)` or None."""
    if operand is None or operand == "":
        return None
    if operand == "true":
        return True, "bool"
    if operand == "false":
        return False, "bool"
    if operand.startswith('"') and operand.endswith('"') and len(operand) >= 2:
        try:
            decoded = json.loads(operand)
            if isinstance(decoded, str):
                return decoded, "string"
        except json.JSONDecodeError:
            return None
    if operand.startswith("'") and operand.endswith("'") and len(operand) >= 3:
        try:
            decoded = py_ast.literal_eval(operand)
            if isinstance(decoded, str) and len(decoded) == 1:
                return decoded, "char"
        except (SyntaxError, ValueError):
            return None

    # Numeric literal check (never treat identifier names as numbers)
    num_str = operand[1:] if operand.startswith("-") else operand
    if not num_str or not num_str[0].isdigit():
        return None

    if "." in operand or "e" in operand or "E" in operand:
        try:
            fval = float(operand)
            if math.isfinite(fval):
                return fval, "float"
        except ValueError:
            return None
        return None

    try:
        ival = int(operand)
        return ival, "int"
    except ValueError:
        return None


def _is_int_value(val: Any, typ: str) -> bool:
    return typ == "int" and isinstance(val, int) and not isinstance(val, bool)


def _is_numeric_type(typ: str) -> bool:
    return typ in ("int", "float")


def _clone_instr(
    instr: TACInstruction,
    *,
    op: TACOp | None = None,
    arg1: str | None = ...,  # type: ignore[assignment]
    arg2: str | None = ...,  # type: ignore[assignment]
    result: str | None = ...,  # type: ignore[assignment]
    operator: str | None = ...,  # type: ignore[assignment]
    value_type: str | None = ...,  # type: ignore[assignment]
) -> TACInstruction:
    new_op = instr.op if op is None else op
    new_arg1 = instr.arg1 if arg1 is ... else arg1
    new_arg2 = instr.arg2 if arg2 is ... else arg2
    new_result = instr.result if result is ... else result
    new_operator = instr.operator if operator is ... else operator
    new_vtype = instr.value_type if value_type is ... else value_type
    return replace(
        instr,
        op=new_op,
        arg1=new_arg1,
        arg2=new_arg2,
        result=new_result,
        operator=new_operator,
        value_type=new_vtype,
        formatted=format_tac_instruction(
            new_op, new_arg1, new_arg2, new_result, new_operator
        ),
    )


def _reindex_instructions(instructions: list[TACInstruction]) -> list[TACInstruction]:
    return [
        replace(instr, index=idx, id=f"tac_{idx + 1:04d}")
        for idx, instr in enumerate(instructions)
    ]


def _partition_tac(instructions: list[TACInstruction]) -> list[list[TACInstruction]]:
    """Split TAC stream into `<global>` preamble and individual function slices."""
    partitions: list[list[TACInstruction]] = []
    global_slice: list[TACInstruction] = []
    current_fn: list[TACInstruction] | None = None

    for instr in instructions:
        if instr.op == TACOp.FUNC_BEGIN:
            if global_slice:
                partitions.append(global_slice)
                global_slice = []
            current_fn = [instr]
        elif instr.op == TACOp.FUNC_END and current_fn is not None:
            current_fn.append(instr)
            partitions.append(current_fn)
            current_fn = None
        elif current_fn is not None:
            current_fn.append(instr)
        else:
            global_slice.append(instr)

    if global_slice:
        partitions.append(global_slice)
    if current_fn is not None:
        partitions.append(current_fn)
    return partitions


@dataclass(frozen=True)
class OptimizationChange:
    """Single transformation applied by an optimization pass."""

    pass_number: int
    technique: OptimizationTechnique
    instruction_index: int
    before: str
    after: str
    reason: str
    source_line: int
    ast_node_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "pass_number": self.pass_number,
            "technique": self.technique,
            "instruction_index": self.instruction_index,
            "before": self.before,
            "after": self.after,
            "reason": self.reason,
            "source_line": self.source_line,
            "ast_node_id": self.ast_node_id,
        }


@dataclass(frozen=True)
class PassReport:
    """Summary and detailed transformation log for one optimization pass execution."""

    pass_number: int
    pass_name: OptimizationTechnique
    instructions_before: int
    instructions_after: int
    instructions_removed: int
    instructions_changed: int
    explanation: str
    changes: list[OptimizationChange] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "pass_number": self.pass_number,
            "pass_name": self.pass_name,
            "instructions_before": self.instructions_before,
            "instructions_after": self.instructions_after,
            "instructions_removed": self.instructions_removed,
            "instructions_changed": self.instructions_changed,
            "explanation": self.explanation,
            "changes": [c.to_dict() for c in self.changes],
        }


@dataclass
class OptimizationResult:
    """Complete Phase 5 output preserving original TAC, optimized TAC, and pass history."""

    enabled: bool
    original_instructions: list[TACInstruction]
    instructions: list[TACInstruction]
    functions: list[str]
    global_symbols: set[str]
    const_symbols: set[str]
    changes: list[OptimizationChange]
    pass_history: list[PassReport]
    passes_run: int
    before_count: int
    after_count: int
    reduction_percent: float
    diagnostics: list[CompilerDiagnostic] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(d.severity == Severity.ERROR for d in self.diagnostics)

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "before_count": self.before_count,
            "after_count": self.after_count,
            "reduction_percent": self.reduction_percent,
            "passes_run": self.passes_run,
            "original_instructions": [i.to_dict() for i in self.original_instructions],
            "instructions": [i.to_dict() for i in self.instructions],
            "changes": [c.to_dict() for c in self.changes],
            "pass_history": [p.to_dict() for p in self.pass_history],
        }


def _c_int_div(a: int, b: int) -> int:
    """Exact C-style integer division truncating toward zero without float precision loss."""
    q = abs(a) // abs(b)
    return -q if (a < 0) ^ (b < 0) else q


def _c_int_mod(a: int, b: int) -> int:
    """Exact C-style integer remainder matching `_c_int_div`."""
    return a - _c_int_div(a, b) * b


# ---------------------------------------------------------------------------
# Pass A: Constant Folding
# ---------------------------------------------------------------------------


def _eval_constant_binary(
    op: TACOp, lhs: Any, lhs_type: str, rhs: Any, rhs_type: str
) -> tuple[Any, str] | None:
    if op == TACOp.ADD and lhs_type == "string" and rhs_type == "string":
        return lhs + rhs, "string"

    if op in (TACOp.EQ, TACOp.NEQ):
        if _is_numeric_type(lhs_type) and _is_numeric_type(rhs_type):
            return (lhs == rhs if op == TACOp.EQ else lhs != rhs), "bool"
        if lhs_type == rhs_type:
            return (lhs == rhs if op == TACOp.EQ else lhs != rhs), "bool"
        return None

    if op in (TACOp.LT, TACOp.LTE, TACOp.GT, TACOp.GTE):
        if (_is_numeric_type(lhs_type) and _is_numeric_type(rhs_type)) or (
            lhs_type == "char" and rhs_type == "char"
        ):
            if op == TACOp.LT:
                return lhs < rhs, "bool"
            if op == TACOp.LTE:
                return lhs <= rhs, "bool"
            if op == TACOp.GT:
                return lhs > rhs, "bool"
            return lhs >= rhs, "bool"
        return None

    if not (_is_numeric_type(lhs_type) and _is_numeric_type(rhs_type)):
        return None

    # Integer-only arithmetic with exact C-style division/modulo and int64 overflow guard
    if _is_int_value(lhs, lhs_type) and _is_int_value(rhs, rhs_type):
        if op == TACOp.ADD:
            res = lhs + rhs
        elif op == TACOp.SUB:
            res = lhs - rhs
        elif op == TACOp.MUL:
            res = lhs * rhs
        elif op == TACOp.DIV:
            if rhs == 0:
                return None
            res = _c_int_div(lhs, rhs)
        elif op == TACOp.MOD:
            if rhs == 0:
                return None
            res = _c_int_mod(lhs, rhs)
        else:
            return None

        if INT64_MIN <= res <= INT64_MAX:
            return res, "int"
        return None

    # Floating-point arithmetic
    f_lhs = float(lhs)
    f_rhs = float(rhs)
    if op == TACOp.ADD:
        f_res = f_lhs + f_rhs
    elif op == TACOp.SUB:
        f_res = f_lhs - f_rhs
    elif op == TACOp.MUL:
        f_res = f_lhs * f_rhs
    elif op == TACOp.DIV:
        if f_rhs == 0.0:
            return None
        f_res = f_lhs / f_rhs
    else:
        return None

    if math.isfinite(f_res):
        return f_res, "float"
    return None


def _run_constant_folding(
    instructions: list[TACInstruction], pass_number: int
) -> tuple[list[TACInstruction], PassReport]:
    out: list[TACInstruction] = []
    changes: list[OptimizationChange] = []
    removed = 0
    changed = 0

    for instr in instructions:
        if instr.op in BINARY_OP_SYMBOL:
            lhs_parsed = parse_tac_literal(instr.arg1)
            rhs_parsed = parse_tac_literal(instr.arg2)
            if lhs_parsed is not None and rhs_parsed is not None:
                folded = _eval_constant_binary(
                    instr.op,
                    lhs_parsed[0],
                    lhs_parsed[1],
                    rhs_parsed[0],
                    rhs_parsed[1],
                )
                if folded is not None:
                    val, val_type = folded
                    encoded = encode_literal(val, val_type)
                    new_instr = _clone_instr(
                        instr,
                        op=TACOp.ASSIGN,
                        arg1=encoded,
                        arg2=None,
                        operator="=",
                        value_type=val_type,
                    )
                    out.append(new_instr)
                    changed += 1
                    changes.append(
                        OptimizationChange(
                            pass_number=pass_number,
                            technique="constant_folding",
                            instruction_index=instr.index,
                            before=instr.formatted,
                            after=new_instr.formatted,
                            reason=f"Evaluated constant expression '{instr.arg1} {instr.operator} {instr.arg2}' to {encoded}",
                            source_line=instr.source_line,
                            ast_node_id=instr.ast_node_id,
                        )
                    )
                    continue

        elif instr.op == TACOp.NEG:
            parsed = parse_tac_literal(instr.arg1)
            if parsed is not None:
                val, typ = parsed
                if _is_int_value(val, typ):
                    neg_val = -val
                    if INT64_MIN <= neg_val <= INT64_MAX:
                        encoded = encode_literal(neg_val, "int")
                        new_instr = _clone_instr(
                            instr, op=TACOp.ASSIGN, arg1=encoded, arg2=None, operator="=", value_type="int"
                        )
                        out.append(new_instr)
                        changed += 1
                        changes.append(
                            OptimizationChange(
                                pass_number=pass_number,
                                technique="constant_folding",
                                instruction_index=instr.index,
                                before=instr.formatted,
                                after=new_instr.formatted,
                                reason=f"Folded unary negation '-{instr.arg1}' to {encoded}",
                                source_line=instr.source_line,
                                ast_node_id=instr.ast_node_id,
                            )
                        )
                        continue
                elif typ == "float":
                    encoded = encode_literal(-float(val), "float")
                    new_instr = _clone_instr(
                        instr, op=TACOp.ASSIGN, arg1=encoded, arg2=None, operator="=", value_type="float"
                    )
                    out.append(new_instr)
                    changed += 1
                    changes.append(
                        OptimizationChange(
                            pass_number=pass_number,
                            technique="constant_folding",
                            instruction_index=instr.index,
                            before=instr.formatted,
                            after=new_instr.formatted,
                            reason=f"Folded unary negation '-{instr.arg1}' to {encoded}",
                            source_line=instr.source_line,
                            ast_node_id=instr.ast_node_id,
                        )
                    )
                    continue

        elif instr.op == TACOp.NOT:
            parsed = parse_tac_literal(instr.arg1)
            if parsed is not None and parsed[1] == "bool":
                encoded = encode_literal(not parsed[0], "bool")
                new_instr = _clone_instr(
                    instr, op=TACOp.ASSIGN, arg1=encoded, arg2=None, operator="=", value_type="bool"
                )
                out.append(new_instr)
                changed += 1
                changes.append(
                    OptimizationChange(
                        pass_number=pass_number,
                        technique="constant_folding",
                        instruction_index=instr.index,
                        before=instr.formatted,
                        after=new_instr.formatted,
                        reason=f"Folded logical negation '!{instr.arg1}' to {encoded}",
                        source_line=instr.source_line,
                        ast_node_id=instr.ast_node_id,
                    )
                )
                continue

        elif instr.op == TACOp.INT_TO_FLOAT:
            parsed = parse_tac_literal(instr.arg1)
            if parsed is not None and _is_int_value(parsed[0], parsed[1]):
                encoded = encode_literal(float(parsed[0]), "float")
                new_instr = _clone_instr(
                    instr, op=TACOp.ASSIGN, arg1=encoded, arg2=None, operator="=", value_type="float"
                )
                out.append(new_instr)
                changed += 1
                changes.append(
                    OptimizationChange(
                        pass_number=pass_number,
                        technique="constant_folding",
                        instruction_index=instr.index,
                        before=instr.formatted,
                        after=new_instr.formatted,
                        reason=f"Folded constant int-to-float widening of {instr.arg1} to {encoded}",
                        source_line=instr.source_line,
                        ast_node_id=instr.ast_node_id,
                    )
                )
                continue

        elif instr.op == TACOp.IF_FALSE_GOTO:
            parsed = parse_tac_literal(instr.arg1)
            if parsed is not None and parsed[1] == "bool":
                if parsed[0] is True:
                    # IF_FALSE true GOTO L -> never jumps (no-op)
                    removed += 1
                    changes.append(
                        OptimizationChange(
                            pass_number=pass_number,
                            technique="constant_folding",
                            instruction_index=instr.index,
                            before=instr.formatted,
                            after="(removed)",
                            reason=f"Branch condition is constant true; jump to {instr.result} is never taken",
                            source_line=instr.source_line,
                            ast_node_id=instr.ast_node_id,
                        )
                    )
                    continue
                # IF_FALSE false GOTO L -> unconditional GOTO L
                new_instr = _clone_instr(
                    instr, op=TACOp.GOTO, arg1=instr.result, arg2=None, result=None, operator=None
                )
                out.append(new_instr)
                changed += 1
                changes.append(
                    OptimizationChange(
                        pass_number=pass_number,
                        technique="constant_folding",
                        instruction_index=instr.index,
                        before=instr.formatted,
                        after=new_instr.formatted,
                        reason=f"Branch condition is constant false; simplified to unconditional jump to {instr.result}",
                        source_line=instr.source_line,
                        ast_node_id=instr.ast_node_id,
                    )
                )
                continue

        out.append(instr)

    report = PassReport(
        pass_number=pass_number,
        pass_name="constant_folding",
        instructions_before=len(instructions),
        instructions_after=len(out),
        instructions_removed=removed,
        instructions_changed=changed,
        explanation=(
            f"Evaluated {changed} constant operation(s) and simplified {removed} constant branch(es)."
            if (changed or removed)
            else "No constant expressions or constant branches available to fold."
        ),
        changes=changes,
    )
    return _reindex_instructions(out), report


# ---------------------------------------------------------------------------
# Pass B: Constant Propagation
# ---------------------------------------------------------------------------


def _run_constant_propagation(
    instructions: list[TACInstruction],
    pass_number: int,
    *,
    global_symbols: set[str],
    const_symbols: set[str],
) -> tuple[list[TACInstruction], PassReport]:
    out: list[TACInstruction] = []
    changes: list[OptimizationChange] = []
    changed = 0

    # Immutable global constants folded during <global> initialization stay valid everywhere
    global_const_env: dict[str, str] = {}

    for partition in _partition_tac(instructions):
        is_global_partition = partition[0].op != TACOp.FUNC_BEGIN
        env: dict[str, str] = dict(global_const_env) if not is_global_partition else {}

        for instr in partition:
            # Control-flow join point: conservatively discard non-const bindings
            if instr.op == TACOp.LABEL:
                env = dict(global_const_env)
                out.append(instr)
                continue

            if instr.op in (TACOp.FUNC_BEGIN, TACOp.FUNC_END, TACOp.FUNC_PARAM, TACOp.GOTO, TACOp.PRINT_NEWLINE):
                out.append(instr)
                continue

            # Substitute known constant operands where safe
            new_arg1 = instr.arg1
            new_arg2 = instr.arg2
            subst_reasons: list[str] = []

            if instr.op != TACOp.CALL:
                if instr.arg1 is not None and instr.arg1 in env:
                    new_arg1 = env[instr.arg1]
                    subst_reasons.append(f"{instr.arg1} -> {new_arg1}")
                if instr.arg2 is not None and instr.arg2 in env:
                    new_arg2 = env[instr.arg2]
                    subst_reasons.append(f"{instr.arg2} -> {new_arg2}")

            updated_instr = instr
            if new_arg1 != instr.arg1 or new_arg2 != instr.arg2:
                updated_instr = _clone_instr(instr, arg1=new_arg1, arg2=new_arg2)
                changed += 1
                changes.append(
                    OptimizationChange(
                        pass_number=pass_number,
                        technique="constant_propagation",
                        instruction_index=instr.index,
                        before=instr.formatted,
                        after=updated_instr.formatted,
                        reason="Propagated known constant(s): " + ", ".join(subst_reasons),
                        source_line=instr.source_line,
                        ast_node_id=instr.ast_node_id,
                    )
                )

            # Update environment after instruction executes
            if updated_instr.op == TACOp.CALL:
                # Function call may read/write any mutable global variable
                for g_name in list(env.keys()):
                    if g_name in global_symbols and g_name not in const_symbols:
                        del env[g_name]
                if updated_instr.result:
                    env.pop(updated_instr.result, None)
            elif updated_instr.op == TACOp.ASSIGN and updated_instr.result is not None:
                if parse_tac_literal(updated_instr.arg1) is not None:
                    env[updated_instr.result] = updated_instr.arg1  # type: ignore[assignment]
                    if (
                        is_global_partition
                        and updated_instr.result in global_symbols
                        and updated_instr.result in const_symbols
                    ):
                        global_const_env[updated_instr.result] = updated_instr.arg1  # type: ignore[assignment]
                else:
                    env.pop(updated_instr.result, None)
            elif updated_instr.result is not None and updated_instr.op != TACOp.IF_FALSE_GOTO:
                env.pop(updated_instr.result, None)

            out.append(updated_instr)

    report = PassReport(
        pass_number=pass_number,
        pass_name="constant_propagation",
        instructions_before=len(instructions),
        instructions_after=len(out),
        instructions_removed=0,
        instructions_changed=changed,
        explanation=(
            f"Substituted known constant values into {changed} instruction(s)."
            if changed
            else "No constant propagation opportunities found."
        ),
        changes=changes,
    )
    return _reindex_instructions(out), report


# ---------------------------------------------------------------------------
# Pass C: Unreachable Code Elimination (CFG Reachability BFS)
# ---------------------------------------------------------------------------


def _build_partition_cfg(
    partition: list[TACInstruction],
) -> tuple[dict[str, int], list[list[int]]]:
    """Build instruction-level CFG adjacency list for a partition (`<global>` or function)."""
    n = len(partition)
    label_to_idx: dict[str, int] = {
        instr.arg1: idx
        for idx, instr in enumerate(partition)
        if instr.op == TACOp.LABEL and instr.arg1 is not None
    }
    succs: list[list[int]] = [[] for _ in range(n)]
    for idx, instr in enumerate(partition):
        if instr.op == TACOp.GOTO:
            if instr.arg1 in label_to_idx:
                succs[idx].append(label_to_idx[instr.arg1])
        elif instr.op == TACOp.IF_FALSE_GOTO:
            if idx + 1 < n:
                succs[idx].append(idx + 1)
            if instr.result in label_to_idx:
                succs[idx].append(label_to_idx[instr.result])
        elif instr.op in (TACOp.RETURN, TACOp.FUNC_END):
            pass
        else:
            if idx + 1 < n:
                succs[idx].append(idx + 1)
    return label_to_idx, succs


def _run_unreachable_code_elimination(
    instructions: list[TACInstruction], pass_number: int
) -> tuple[list[TACInstruction], PassReport]:
    out: list[TACInstruction] = []
    changes: list[OptimizationChange] = []
    removed = 0

    for partition in _partition_tac(instructions):
        n = len(partition)
        if n == 0:
            continue

        # Step 1: Genuine CFG reachability traversal (BFS from entry index 0)
        _, succs = _build_partition_cfg(partition)
        reachable: set[int] = set()
        worklist: list[int] = [0]
        while worklist:
            cur = worklist.pop()
            if cur in reachable:
                continue
            reachable.add(cur)
            for nxt in succs[cur]:
                if nxt not in reachable:
                    worklist.append(nxt)

        # Always preserve structural FUNC_BEGIN and FUNC_END delimiters
        is_fn = partition[0].op == TACOp.FUNC_BEGIN
        if is_fn:
            reachable.add(0)
            if partition[-1].op == TACOp.FUNC_END:
                reachable.add(n - 1)

        surviving: list[TACInstruction] = []
        for idx, instr in enumerate(partition):
            if idx not in reachable:
                removed += 1
                changes.append(
                    OptimizationChange(
                        pass_number=pass_number,
                        technique="unreachable_code_elimination",
                        instruction_index=instr.index,
                        before=instr.formatted,
                        after="(removed)",
                        reason="Instruction is unreachable from entry along any control-flow path",
                        source_line=instr.source_line,
                        ast_node_id=instr.ast_node_id,
                    )
                )
                continue
            surviving.append(instr)

        # Step 2: Remove redundant GOTOs targeting the immediately following surviving LABEL
        after_trivial_goto: list[TACInstruction] = []
        s_len = len(surviving)
        for idx, instr in enumerate(surviving):
            if (
                instr.op == TACOp.GOTO
                and idx + 1 < s_len
                and surviving[idx + 1].op == TACOp.LABEL
                and surviving[idx + 1].arg1 == instr.arg1
            ):
                removed += 1
                changes.append(
                    OptimizationChange(
                        pass_number=pass_number,
                        technique="unreachable_code_elimination",
                        instruction_index=instr.index,
                        before=instr.formatted,
                        after="(removed)",
                        reason=f"Removed redundant jump to immediately following label '{instr.arg1}'",
                        source_line=instr.source_line,
                        ast_node_id=instr.ast_node_id,
                    )
                )
                continue
            after_trivial_goto.append(instr)

        # Step 3: Strip LABELs no longer targeted by any surviving reachable jump
        referenced_labels: set[str] = set()
        for instr in after_trivial_goto:
            if instr.op == TACOp.GOTO and instr.arg1 is not None:
                referenced_labels.add(instr.arg1)
            elif instr.op == TACOp.IF_FALSE_GOTO and instr.result is not None:
                referenced_labels.add(instr.result)

        for instr in after_trivial_goto:
            if instr.op == TACOp.LABEL and instr.arg1 not in referenced_labels:
                removed += 1
                changes.append(
                    OptimizationChange(
                        pass_number=pass_number,
                        technique="unreachable_code_elimination",
                        instruction_index=instr.index,
                        before=instr.formatted,
                        after="(removed)",
                        reason=f"Removed unreferenced label '{instr.arg1}'",
                        source_line=instr.source_line,
                        ast_node_id=instr.ast_node_id,
                    )
                )
                continue
            out.append(instr)

    report = PassReport(
        pass_number=pass_number,
        pass_name="unreachable_code_elimination",
        instructions_before=len(instructions),
        instructions_after=len(out),
        instructions_removed=removed,
        instructions_changed=0,
        explanation=(
            f"Removed {removed} unreachable instruction(s) or unreferenced label(s) via CFG reachability."
            if removed
            else "No unreachable code or dead labels detected."
        ),
        changes=changes,
    )
    return _reindex_instructions(out), report


# ---------------------------------------------------------------------------
# Pass D: Dead Code Elimination (CFG Backward Liveness)
# ---------------------------------------------------------------------------


def _operand_uses(instr: TACInstruction) -> set[str]:
    uses: set[str] = set()
    if instr.op in (
        TACOp.FUNC_BEGIN,
        TACOp.FUNC_END,
        TACOp.FUNC_PARAM,
        TACOp.LABEL,
        TACOp.GOTO,
        TACOp.PRINT_NEWLINE,
    ):
        return uses

    if instr.op == TACOp.CALL:
        # arg1 is function name, arg2 is argument count (not variable reads)
        return uses

    for opnd in (instr.arg1, instr.arg2):
        if opnd is not None and parse_tac_literal(opnd) is None:
            uses.add(opnd)
    return uses


def _is_pure_eliminable(instr: TACInstruction, global_symbols: set[str]) -> bool:
    if instr.op not in PURE_VALUE_OPS or instr.result is None:
        return False
    # Global writes are observable across function calls
    if instr.result in global_symbols:
        return False
    # DIV/MOD may trap on zero unless divisor is proven to be a non-zero literal
    if instr.op in (TACOp.DIV, TACOp.MOD):
        rhs = parse_tac_literal(instr.arg2)
        if rhs is None or rhs[0] == 0:
            return False
    return True


def _compute_function_liveness(
    fn_instrs: list[TACInstruction],
    *,
    exit_live: set[str] | None = None,
) -> tuple[list[set[str]], list[set[str]]]:
    """Compute backward live_in / live_out sets across a partition's instruction CFG."""
    n = len(fn_instrs)
    _, succs = _build_partition_cfg(fn_instrs)

    uses_list = [_operand_uses(instr) for instr in fn_instrs]
    defs_list: list[set[str]] = [
        {instr.result}
        if (instr.result is not None and instr.op != TACOp.IF_FALSE_GOTO)
        else set()
        for instr in fn_instrs
    ]

    live_in: list[set[str]] = [set() for _ in range(n)]
    live_out: list[set[str]] = [set() for _ in range(n)]
    boundary_live = set(exit_live) if exit_live else set()

    changed = True
    while changed:
        changed = False
        for idx in range(n - 1, -1, -1):
            new_out: set[str] = set()
            if succs[idx]:
                for s in succs[idx]:
                    new_out.update(live_in[s])
            elif boundary_live:
                new_out.update(boundary_live)
            new_in = uses_list[idx] | (new_out - defs_list[idx])
            if new_out != live_out[idx] or new_in != live_in[idx]:
                live_out[idx] = new_out
                live_in[idx] = new_in
                changed = True

    return live_in, live_out


def _run_dead_code_elimination(
    instructions: list[TACInstruction],
    pass_number: int,
    *,
    global_symbols: set[str],
) -> tuple[list[TACInstruction], PassReport]:
    partitions = _partition_tac(instructions)
    out: list[TACInstruction] = []
    changes: list[OptimizationChange] = []
    removed = 0

    # Collect variables/temps read inside any function (protects <global> definitions)
    cross_fn_reads: set[str] = set()
    for part in partitions:
        if part[0].op == TACOp.FUNC_BEGIN:
            for instr in part:
                cross_fn_reads.update(_operand_uses(instr))

    for part in partitions:
        if part[0].op != TACOp.FUNC_BEGIN:
            # Global preamble: use full CFG backward liveness so && / || branches stay sound
            exit_live = set(cross_fn_reads) | (global_symbols & cross_fn_reads)
            _, live_out = _compute_function_liveness(part, exit_live=exit_live)
            for idx, instr in enumerate(part):
                if (
                    instr.op in PURE_VALUE_OPS
                    and instr.result is not None
                    and instr.result not in live_out[idx]
                    and (
                        instr.op not in (TACOp.DIV, TACOp.MOD)
                        or ((p := parse_tac_literal(instr.arg2)) is not None and p[0] != 0)
                    )
                ):
                    removed += 1
                    changes.append(
                        OptimizationChange(
                            pass_number=pass_number,
                            technique="dead_code_elimination",
                            instruction_index=instr.index,
                            before=instr.formatted,
                            after="(removed)",
                            reason=f"Result '{instr.result}' is never read anywhere in the program",
                            source_line=instr.source_line,
                            ast_node_id=instr.ast_node_id,
                        )
                    )
                    continue
                out.append(instr)
            continue

        # Function partition: full CFG backward liveness analysis
        _, live_out = _compute_function_liveness(part)
        for idx, instr in enumerate(part):
            if _is_pure_eliminable(instr, global_symbols) and instr.result not in live_out[idx]:
                removed += 1
                changes.append(
                    OptimizationChange(
                        pass_number=pass_number,
                        technique="dead_code_elimination",
                        instruction_index=instr.index,
                        before=instr.formatted,
                        after="(removed)",
                        reason=f"Assigned value '{instr.result}' is never used along any reachable path",
                        source_line=instr.source_line,
                        ast_node_id=instr.ast_node_id,
                    )
                )
                continue
            out.append(instr)

    report = PassReport(
        pass_number=pass_number,
        pass_name="dead_code_elimination",
        instructions_before=len(instructions),
        instructions_after=len(out),
        instructions_removed=removed,
        instructions_changed=0,
        explanation=(
            f"Eliminated {removed} dead store(s) / unused temporary assignment(s)."
            if removed
            else "No dead assignments found."
        ),
        changes=changes,
    )
    return _reindex_instructions(out), report


# ---------------------------------------------------------------------------
# Optimizer Driver
# ---------------------------------------------------------------------------


class TACOptimizer:
    """Iterative multi-pass optimizer operating purely on TACInstruction sequences."""

    def __init__(self, ir_result: IRResult, *, max_iterations: int = 6) -> None:
        self._ir = ir_result
        self._max_iterations = max_iterations

    def optimize(self, *, enabled: bool = True) -> OptimizationResult:
        original = _reindex_instructions(list(self._ir.instructions))
        before_count = len(original)

        if not enabled:
            return OptimizationResult(
                enabled=False,
                original_instructions=original,
                instructions=list(original),
                functions=list(self._ir.functions),
                global_symbols=set(self._ir.global_symbols),
                const_symbols=set(self._ir.const_symbols),
                changes=[],
                pass_history=[],
                passes_run=0,
                before_count=before_count,
                after_count=before_count,
                reduction_percent=0.0,
            )

        current = list(original)
        pass_history: list[PassReport] = []
        all_changes: list[OptimizationChange] = []
        pass_seq = 0

        for _ in range(self._max_iterations):
            iteration_changed = False

            pass_seq += 1
            current, fold_report = _run_constant_folding(current, pass_seq)
            if fold_report.changes:
                pass_history.append(fold_report)
                all_changes.extend(fold_report.changes)
                iteration_changed = True

            pass_seq += 1
            current, prop_report = _run_constant_propagation(
                current,
                pass_seq,
                global_symbols=self._ir.global_symbols,
                const_symbols=self._ir.const_symbols,
            )
            if prop_report.changes:
                pass_history.append(prop_report)
                all_changes.extend(prop_report.changes)
                iteration_changed = True

            pass_seq += 1
            current, unreach_report = _run_unreachable_code_elimination(current, pass_seq)
            if unreach_report.changes:
                pass_history.append(unreach_report)
                all_changes.extend(unreach_report.changes)
                iteration_changed = True

            pass_seq += 1
            current, dce_report = _run_dead_code_elimination(
                current,
                pass_seq,
                global_symbols=self._ir.global_symbols,
            )
            if dce_report.changes:
                pass_history.append(dce_report)
                all_changes.extend(dce_report.changes)
                iteration_changed = True

            if not iteration_changed:
                break

        after_count = len(current)
        reduction = (
            round(((before_count - after_count) / before_count) * 100.0, 2)
            if before_count > 0
            else 0.0
        )

        return OptimizationResult(
            enabled=True,
            original_instructions=original,
            instructions=current,
            functions=list(self._ir.functions),
            global_symbols=set(self._ir.global_symbols),
            const_symbols=set(self._ir.const_symbols),
            changes=all_changes,
            pass_history=pass_history,
            passes_run=len(pass_history),
            before_count=before_count,
            after_count=after_count,
            reduction_percent=reduction,
        )


def run_optimization_phase(
    _source: str,
    ir_artifact: Any,
    options: dict[str, Any],
) -> PhaseOutcome:
    """Pipeline handler for Phase 5: Code Optimization."""
    ir_result: IRResult = ir_artifact
    enabled = bool(options.get("optimization_enabled", True))
    opt_result = TACOptimizer(ir_result).optimize(enabled=enabled)

    if not enabled:
        summary = f"Optimization disabled ({opt_result.before_count} TAC instructions unchanged)"
    elif opt_result.changes:
        summary = (
            f"{len(opt_result.changes)} optimization(s) applied "
            f"({opt_result.before_count} -> {opt_result.after_count} instructions, "
            f"{opt_result.reduction_percent}% reduced)"
        )
    else:
        summary = f"0 optimizations applicable ({opt_result.after_count} instructions)"

    return PhaseOutcome(
        artifact=opt_result,
        data=opt_result.to_dict(),
        summary=summary,
        diagnostics=opt_result.diagnostics,
    )
