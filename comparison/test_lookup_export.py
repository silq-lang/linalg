"""Exhaustively check the compiled 8-word lookup in both HQIR and cost bases.

Run after wide_cases.py lookup with qasmviz on PATH. The sparse simulator
only accepts the gates and positive integer expressions used by this example.
"""
import cmath
import math
import operator
from pathlib import Path
import subprocess
import unittest

from openqasm3 import ast, parse


QASM = Path(__file__).resolve().parent / ".wide_cache/lookup_silq.qasm"
WORDS = (11, 0, 5, 2, 14, 9, 7, 1)
# q[0:3] holds the little-endian address, q[3:7] the word, other wires zero.
TARGET = {i | (word << 3) for i, word in enumerate(WORDS)}
HALF = 1 / math.sqrt(2)
PHASE = {"s": 1j, "sdg": -1j, "t": cmath.exp(1j*math.pi/4),
         "tdg": cmath.exp(-1j*math.pi/4), "z": -1}
OPS = {"+": operator.add, "-": operator.sub, "/": operator.floordiv,
       "%": operator.mod, "==": operator.eq, "^": operator.xor}


def evaluate(expr, memory):
    if isinstance(expr, (ast.BooleanLiteral, ast.IntegerLiteral)):
        return expr.value
    if isinstance(expr, ast.Identifier):
        return memory[expr.name]
    if isinstance(expr, ast.BinaryExpression):
        return OPS[expr.op.name](evaluate(expr.lhs, memory), evaluate(expr.rhs, memory))
    raise ValueError(expr)


def mask(operand):
    return 1 << operand.indices[0][0].value


def apply_gate(item, state):
    bits = tuple(map(mask, item.qubits))
    modifiers = tuple(m.modifier.name for m in item.modifiers)
    if isinstance(item, ast.QuantumPhase):
        if not bits and not modifiers:
            return state  # Whole-branch phase.
        if modifiers == ("negctrl",) and len(bits) == 1:
            factor = cmath.exp(1j * item.argument.value)
            return {x: a if x & bits[0] else a*factor for x, a in state.items()}
        raise ValueError(item)
    gate = item.name.name
    if modifiers:
        if modifiers != ("negctrl",) or gate not in ("x", "z"):
            raise ValueError(item)
        gate = "nc" + gate
    q = bits[-1]
    if gate == "h":
        out = {}
        for x, a in state.items():
            out[x] = out.get(x, 0j) + (-a if x & q else a)*HALF
            out[x ^ q] = out.get(x ^ q, 0j) + a*HALF
        return {x: a for x, a in out.items() if abs(a) > 1e-14}
    if gate == "swap":
        both = bits[0] | q
        return {x ^ both if x & both in bits else x: a for x, a in state.items()}
    controls = sum(bits[:-1])
    enabled = 0 if gate in ("ncx", "ncz") else controls
    if gate in ("x", "cx", "ccx", "ncx"):
        return {x ^ q if x & controls == enabled else x: a for x, a in state.items()}
    factor = -1 if gate in ("cz", "ncz") else PHASE[gate]
    return {x: a*factor if x & (controls | q) == (enabled | q) else a
            for x, a in state.items()}


def leaves(block, state, memory):
    """Branch on each actual measurement, retaining unnormalized amplitudes."""
    for i, item in enumerate(block):
        if isinstance(item, ast.QuantumMeasurementStatement):
            q = mask(item.measure.qubit)
            for bit in (0, 1):
                child = {x: a for x, a in state.items() if bool(x & q) == bit}
                yield from leaves(block[i+1:], child, memory | {item.target.name: bit})
            return
        if isinstance(item, ast.BranchingStatement):
            chosen = item.if_block if evaluate(item.condition, memory) else item.else_block
            state, = leaves(chosen, state, memory)
        elif isinstance(item, ast.ClassicalAssignment) and item.op.name == "=":
            memory[item.lvalue.name] = evaluate(item.rvalue, memory)
        elif isinstance(item, ast.QuantumReset):
            # Each reset here immediately follows a projective measurement.
            q = mask(item.qubits)
            if len({x & q for x in state}) != 1:
                raise ValueError("Reset needs a measured wire")
            state = {x & ~q: a for x, a in state.items()}
        elif isinstance(item, (ast.QuantumGate, ast.QuantumPhase)):
            state = apply_gate(item, state)
        elif not isinstance(item, (ast.Include, ast.QubitDeclaration, ast.ClassicalDeclaration)):
            raise ValueError(item)
    yield state


def verify_lookup(qasm):
    program = parse(qasm).statements
    count = 0
    max_error = 0
    target_probability = 2**-15
    for state in leaves(program, {0: 1+0j}, {}):
        count += 1
        if state.keys() != TARGET:
            raise AssertionError(f"Branch {count} has wrong support or dirty work qubits")
        prob = sum(abs(a)**2 for a in state.values())
        if not math.isclose(prob, target_probability, rel_tol=1e-10):
            raise AssertionError(f"Branch {count} probability {prob}")
        first = state[WORDS[0]<<3]
        ref = first / abs(first) / math.sqrt(len(TARGET))
        max_error = max(max_error, max(abs(a/math.sqrt(prob)-ref) for a in state.values()))
    if count != 32768 or max_error > 1e-10:
        raise AssertionError((count, max_error))
    return count, max_error


class LookupExport(unittest.TestCase):
    def test_hqir(self):
        print("HQIR", verify_lookup(QASM.read_text()))

    def test_clifford_t(self):
        lowered = subprocess.check_output(
            ["qasmviz", "--clifford-t", "--eps", "1e-6", "--opt", "3", "--no-cost", "--dump"],
            input=QASM.read_text(), text=True)
        print("Clifford+T", verify_lookup(lowered))


if __name__ == "__main__":
    unittest.main()
