"""Export the extra circuits and reject mismatched states before reporting costs."""
import json
import os
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parent
os.environ["JAX_ENABLE_X64"] = "True"
sys.path.insert(0, str(ROOT / "cudaq_comp"))
import cudaq_comp.run_benchmarks as cu
sys.path.insert(0, str(ROOT / "QRISP_comp"))
import run_benchmarks as b
import verify_states as v
import partners

QASM = cu.OUTPUT / "qasm"
NEW = ("qft10", "register_lt", "qsvt_t3")
ADDED = ("givens", "slater", "trotter", "qroam", "pauli_prepare", "pauli_select", "walk", "qsvt")


def logical_state(name, framework):
    path = QASM / f"{name}_{framework}.qasm"
    state = v.simulate(path, prefer_explicit_lowering=framework != "cudaq")
    if name in ("walk", "qsvt", "qsvt_t3"):
        wires = (2, 3) if framework == "silq" else (0, 1)
        branch, _ = v.raw_zero_branch(state, wires)
        return branch, wires
    return v.remove_clean_zero_qubits(state)


def reference(name):
    if name == "qroam":
        return {f"{a:03b}"[::-1] + f"{y:02b}"[::-1]: 8**-.5
                for a, y in enumerate([3, 0, 1, 0, 2, 3, 3, 1])}
    if name == "register_lt":
        return {f"{a:05b}"[::-1] + f"{b:05b}"[::-1] + str(int(a < b)): 1/32
                for a in range(32) for b in range(32)}
    if name == "qsvt_t3":
        # On |00>, ZZ, XI and XZ preserve the second qubit.
        a = np.array([[.5, -.1], [-.1, -.5]])
        return dict(zip(("00", "10"), (4*a@a@a - 3*a)[:, 0]))
    return logical_state(name, "silq")[0]


def check(name, frameworks):
    target = reference(name)
    report = {}
    for k in frameworks:
        observed, wires = logical_state(name, k)
        beta = 1/.99 if (name, k) == ("qsvt_t3", "qrisp") else 1.
        corrected = {s: a * beta for s, a in observed.items()}
        if len(wires) != len(next(iter(target))):
            raise ValueError(f"{name} {k} unexpected output wires {wires}")
        error = v.state_error(target, corrected, tuple(range(len(wires))))
        if not error < 1e-8:
            raise ValueError(f"{name} {k} amplitude error {error}")
        report[k] = dict(wires=wires, max_error=error, beta=beta,
                         probability=sum(abs(z)**2 for z in observed.values()))
    return report


def run():
    base = {r["id"]: r for r in json.loads((cu.OUTPUT/"results.json").read_text())["benchmarks"]}
    data = {}
    for name in NEW + ADDED:
        print("Checking", name, flush=True)
        row = {}
        if name in NEW:
            for k in ("silq", "cudaq"):
                qasm = getattr(cu, "export_" + k)(name)
                (QASM / f"{name}_{k}.qasm").write_text(qasm)
                row[k] = b.common_metrics(qasm)
        width = (row if name in NEW else base[name])["silq"]["width"]
        qasm, workspace, initial = b.compile_qrisp(getattr(partners, name)(), width)
        (QASM / f"{name}_qrisp.qasm").write_text(qasm)
        row["qrisp"] = b.common_metrics(qasm)
        row["verification"] = check(name, tuple(row))
        row["workspace"] = workspace
        row["width_without_workspace"] = initial
        data[name] = row
    (ROOT/"extensions.json").write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    run()
