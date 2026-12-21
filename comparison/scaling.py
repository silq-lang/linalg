"""Supplementary size checks. Run from comparison/ using the benchmark environment."""
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

from extensions import ROOT, b, cu, v
from run_comparison import METRICS, metrics
from qrisp import QuantumFloat, gidney_adder, h, uint_lt, x
from qrisp.operators import X, Y, Z


def addition(n):
    a, target = QuantumFloat(n), QuantumFloat(n)
    h(a)
    x(target[1])
    gidney_adder(a, target)
    slq = f"""import qq_adder;
def main(){{
    a := 0:uint[{n}] as 𝔹^{n};
    for j in [0..{n}){{a[j] := H(a[j]);}}
    target := 2:uint[{n}] as 𝔹^{n};
    (a,target) := adder_nocarry[{n}](0:𝔹,a,target);
    return a~target;
}}"""
    cuda = (ROOT / "QRISP_comp/qq_adder_cudaq.py").read_text().replace(
        "qvector(4)", f"qvector({n})").replace("range(4)", f"range({n})").replace("Four-bit", f"{n}-bit")
    expected = {f"{i:0{n}b}"[::-1] + f"{(i+2) % (1<<n):0{n}b}"[::-1]: 2**(-n/2)
                for i in range(1 << n)}
    return slq, cuda, (a, target), expected


def comparator(n):
    threshold = 6
    value = QuantumFloat(n)
    h(value)
    flag = uint_lt(value, threshold, gidney_adder)
    slq = f"""def main(){{
    value := 0:uint[{n}] as 𝔹^{n};
    flag := 0:𝔹;
    for j in [0..{n}){{value[j] := H(value[j]);}}
    if (value as uint[{n}])<{threshold}{{flag := X(flag);}}
    return value~(flag,);
}}"""
    bits = list(map(int, f"{(1<<n)-threshold:0{n}b}"[::-1]))
    cuda = (cu.HERE / "comparator.py").read_text().replace("qvector(5)", f"qvector({n})")
    cuda = cuda[:cuda.index("_COMPLEMENT_BITS")] + f"_COMPLEMENT_BITS = {bits}\n\n" + cuda[cuda.index("@cudaq.kernel"):]
    expected = {f"{i:0{n}b}"[::-1] + str(int(i < threshold)): 2**(-n/2)
                for i in range(1 << n)}
    return slq, cuda, (value, flag), expected


def chain_reference(n):
    """Apply two symmetric steps of duration 1/2 directly to |0...0>."""
    index = np.arange(1 << n)
    state = np.zeros(1 << n, complex)
    state[0] = 1
    z = [1 - 2*((index >> i) & 1) for i in range(n)]
    half_step = np.exp(-.125j * sum(z[i]*z[i+1] for i in range(n-1)))
    for _ in range(2):
        state *= half_step
        for i in range(n):
            angle = .1 if i % 2 else .15
            rotated = state[index ^ (1 << i)]
            if i % 2:
                rotated *= -1j * z[i]
            state = np.cos(angle)*state - 1j*np.sin(angle)*rotated
        state *= half_step
    return {f"{i:0{n}b}"[::-1]: amp for i, amp in enumerate(state)}


def chain(n):
    # Extend the original second-order Hamiltonian along an open spin chain.
    state = QuantumFloat(n)
    op = sum(0.5 * Z(i) * Z(i+1) for i in range(n-1))
    op += sum(0.3 * X(i) if i % 2 == 0 else 0.2 * Y(i) for i in range(n))
    op.trotterization(order=2)(state, t=1., steps=2)
    bonds = [*range(0,n-1,2), *range(1,n-1,2)]
    pairs = [(0, 3 << i) for i in bonds]
    pairs += [(1 << i, (1 << i) if i % 2 else 0) for i in range(n)]
    coeffs = [.5]*(n-1) + [.2 if i % 2 else .3 for i in range(n)]
    slq = f"""import trotter;
def main(){{
    qs := 0:uint[{n}] as 𝔹^{n};
    return trotterization[{n},{len(pairs)}](qs,{coeffs},{pairs},1,2:!ℕ,2:!ℕ);
}}"""
    words = ["I"*i + "ZZ" + "I"*(n-i-2) for i in bonds]
    words += ["I"*i + ("Y" if i % 2 else "X") + "I"*(n-i-1) for i in range(n)]
    cuda = (cu.HERE / "trotter.py").read_text().replace(
        '{"ZZ": 0.5, "XI": 0.3, "IY": 0.2}', repr(list(zip(coeffs, words))))
    return slq, cuda, state, chain_reference(n)


def measure(builder, n, scratch):
    name = f"scaled_{builder.__name__}_{n}"
    print(name, flush=True)
    slq, cuda, qrisp, target = builder(n)
    (scratch / (name + ".slq")).write_text(slq)
    (scratch / (name + ".py")).write_text(cuda)
    is_adder = builder is addition
    cost = b.dynamic_clifford_t_metrics if is_adder else b.common_metrics
    rows = {}
    errors = {}
    for k in ("silq", "qrisp", "cudaq"):
        if k == "silq":
            qasm = cu.export_silq(str(scratch / name))
        elif k == "qrisp":
            qasm, _, _ = b.compile_qrisp(qrisp, rows["silq"][0])
        else:
            qasm = (b.export_cudaq if is_adder else cu.export_cudaq)(name)
        path = scratch / f"{name}_{k}.qasm"
        path.write_text(qasm)
        rows[k] = metrics(cost(qasm))
        print(k, rows[k], flush=True)
        state = v.simulate(path, prefer_explicit_lowering=k != "cudaq")
        observed, wires = v.remove_clean_zero_qubits(state)
        if len(wires) != len(next(iter(target))):
            raise ValueError(f"{name} {k} wrong active wires {wires}")
        err = v.state_error(target, observed, tuple(range(len(wires))))
        print(k, "amplitude error", err, flush=True)
        if not err < 1e-8:
            raise ValueError(f"{name} {k} amplitude mismatch")
        errors[k] = err
    return dict(metrics=rows, max_amplitude_error=errors)


def main():
    data = {"columns": METRICS}
    with tempfile.TemporaryDirectory() as tmp:
        sys.path.insert(0, tmp)
        try:
            for f in (addition, comparator, chain):
                data[f.__name__ + "12"] = measure(f, 12, Path(tmp))
        finally:
            sys.path.remove(tmp)
    (ROOT / "scaling.json").write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()
