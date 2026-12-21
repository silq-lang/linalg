"""Run with python QRISP_comp/test_common_lowering.py from comparison/."""

import itertools
import unittest

import numpy as np
from qiskit.circuit.library import PhaseGate, RXGate, RYGate, RZGate, XGate, YGate, ZGate
from qiskit.qasm3 import loads
from qiskit.quantum_info import Operator

from run_benchmarks import (
    canonicalize_symmetric_gates,
    lower_multi_controlled,
    normalize_signed_controls,
)


def lower(qubits, command):
    header = f'OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[{qubits}] q;\n'
    qasm = normalize_signed_controls(header + command)
    return lower_multi_controlled(canonicalize_symmetric_gates(qasm))


class CommonLowering(unittest.TestCase):
    def check_matrix(self, operation, signs, expected_width, gate_matrix):
        """Check every input column, including phases and return of clean wires."""
        k = len(signs)
        is_phase = operation.startswith("gphase")
        n = k if is_phase else k + 1
        # Reverse the wire order so sorting exercises both signed controls
        # and multi-controlled Z with the original target in the first slot.
        wires = ", ".join(f"q[{i}]" for i in reversed(range(n)))
        command = "".join(("ctrl" if s else "negctrl") + " @ " for s in signs)
        qasm = lower(n, f"{command}{operation} {wires};")
        circuit = loads(qasm)
        self.assertEqual(circuit.num_qubits, expected_width)
        expected = np.eye(2**expected_width, 2**n, dtype=complex)
        active = int("".join(map(str, signs)), 2)
        if is_phase:
            expected[active, active] = gate_matrix[1, 1]
        else:
            sub = slice(2 * active, 2 * active + 2)
            expected[sub, sub] = gate_matrix
        actual = Operator(circuit).data[:, :2**n]
        np.testing.assert_allclose(actual, expected, atol=1e-12, rtol=0)

    def test_signed_gates(self):
        for k in (2, 3):
            for signs in itertools.product((0, 1), repeat=k):
                for name, gate in (("x", XGate), ("y", YGate), ("z", ZGate)):
                    with self.subTest(k=k, signs=signs, gate=name):
                        self.check_matrix(name, signs, 2*k - 1, gate().to_matrix())
                for name, gate in (("rx", RXGate), ("ry", RYGate), ("rz", RZGate)):
                    with self.subTest(k=k, signs=signs, gate=name):
                        self.check_matrix(f"{name}(pi/7)", signs, 2*k, gate(np.pi/7).to_matrix())
                for expr, angle, saved in (("pi", np.pi, 3), ("-pi/2", -np.pi/2, 2),
                                           ("pi/2", np.pi/2, 2), ("pi/4", np.pi/4, 1),
                                           ("-0.3", -0.3, 1), ("2*pi", 2*np.pi, None)):
                    for op, n in (("p", k+1), ("gphase", k)):
                        with self.subTest(k=k, signs=signs, gate=op, angle=expr):
                            width = n if saved is None else n + max(n - saved, 0)
                            self.check_matrix(f"{op}({expr})", signs, width, PhaseGate(angle).to_matrix())

    def test_equivalent_syntax(self):
        for k in (2, 3, 4, 9):
            wires = ", ".join(f"q[{i}]" for i in range(k+1))
            for angle in ("pi", "pi/2", "-pi/2", "pi/4", "0.313"):
                for prefix in (f"ctrl({k})", f"negctrl({k})", f"negctrl({k-1}) @ ctrl"):
                    phase = lower(k + 1, f"{prefix} @ p({angle}) {wires};")
                    equivalent = lower(k + 1, f"{prefix} @ ctrl @ gphase({angle}) {wires};")
                    self.assertEqual(phase, equivalent)
                    if angle == "pi":
                        self.assertEqual(phase, lower(k+1, f"{prefix} @ z {wires};"))


if __name__ == "__main__":
    unittest.main()
