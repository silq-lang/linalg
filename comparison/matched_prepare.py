"""Mirror PauliLCU.prepare_kernel's MSB-first rotation tree in Silq and Qrisp."""
import re
import numpy as np


def schedule(angles):
    n = (len(angles) + 1).bit_length() - 1
    if len(angles) != (1 << n) - 1:
        raise ValueError("Expected a complete binary tree")
    for layer in range(n):
        for branch in range(1 << layer):
            flips = [layer - bit - 1 for bit in range(layer) if not branch & (1 << bit)]
            for i in flips:
                yield i, None
            yield layer, float(angles[(1 << layer) - 1 + branch])
            for i in flips:
                yield i, None


def controlled_ry(controls, target, angle, strategy="split"):
    """Lower one controlled Ry. Keep relative phases local to a compute/inverse pair."""
    from qrisp import QuantumBool, control, invert, mcx, ry

    n = len(controls)
    if n <= 3 or strategy == "default":
        with control(controls):
            ry(angle, target)
        return

    # A control block of four or five qubits triggers expensive Gray synthesis.
    # Compute the common condition on all but the last two into a clean flag.
    if strategy == "split" and n < 6:
        groups = [controls[:-2]]
    elif strategy == "flag":
        groups = [controls]
    elif strategy == "split":
        groups = [controls[:n // 2], controls[n // 2:]]
    else:
        raise ValueError(strategy)
    flags = []
    for group in groups:
        flag = QuantumBool()
        method = {2: "gidney", 3: "gray_pt"}.get(len(group), "khattar")
        mcx(group, flag, method=method)
        flags.append((group, flag, method))

    active = [flag[0] for _, flag, _ in flags]
    if len(groups) == 2:
        # The two flags use both scratch qubits. X Ry(a) X = Ry(-a).
        ry(angle / 2, target)
        mcx(active, target)
        ry(-angle / 2, target)
        mcx(active, target)
    else:
        with control(active + controls[len(groups[0]):]):
            ry(angle, target)
    for group, flag, method in reversed(flags):
        with invert():
            mcx(group, flag, method=method)
        flag.delete()


def build(terms, cuda_source, strategy="split"):
    from cudaq_algorithms import PauliLCU
    from qrisp import QuantumFloat, ry, x

    weights = np.abs([c for c, _ in terms])
    n = len(terms).bit_length() - 1
    angles = PauliLCU(terms).kernel_args[0]
    # Independently check angle order and normalization from the coefficients.
    expected = []
    for layer in range(n):
        left, right = np.sqrt(weights.reshape(1 << layer, 2, -1).sum(axis=2)).T
        expected.extend(2 * np.arctan2(right, left))
    np.testing.assert_allclose(angles, expected, rtol=0, atol=1e-12)

    q = QuantumFloat(n)
    src = ["def main(){", f"    qs := 0:uint[{n}] as 𝔹^{n};"]
    for i, angle in schedule(angles):
        if angle is None:
            src.append(f"    qs[{i}] := X(qs[{i}]);")
            x(q[i])
        else:
            gate = f"qs[{i}] := rotY({angle!r},qs[{i}]);"
            if i:
                cond = " && ".join(f"qs[{j}]" for j in range(i))
                src.append(f"    if {cond}{{{gate}}}")
                controlled_ry(list(q[:i]), q[i], angle, strategy)
            else:
                src.append("    " + gate)
                ry(angle, q[i])
    src.extend(["    return qs;", "}"])
    amps = np.sqrt(weights / weights.sum())
    target = {f"{i:0{n}b}": u for i, u in enumerate(amps)}
    return "\n".join(src), cuda_source.replace("qvector(2)", f"qvector({n})"), q, target


def check_trace(asm, angles):
    """Compare control patterns, allowing the exporter to cancel adjacent X pairs."""
    mask = 0
    actual = []
    for line in asm.splitlines():
        line = line.strip()
        if not line or line.startswith(("OPENQASM ", "include ", "qubit[")):
            continue
        flip = re.fullmatch(r"x q\[(\d+)\];", line)
        if flip:
            mask ^= 1 << int(flip[1])
            continue
        gate = re.fullmatch(r"(?:ctrl\((\d+)\) @ )?ry\(([^)]+)\) (.+);", line)
        if not gate:
            raise ValueError(f"Unexpected PREPARE instruction {line}")
        layer = int(gate[1] or 0)
        wires = list(map(int, re.findall(r"q\[(\d+)\]", gate[3])))
        if wires != list(range(layer + 1)) or mask >> layer:
            raise ValueError(f"Unexpected PREPARE wires {line}")
        actual.append((layer, mask, float(gate[2])))
    if mask:
        raise ValueError("Unrestored PREPARE flips")
    expected = []
    for i, angle in schedule(angles):
        if angle is None:
            mask ^= 1 << i
        else:
            expected.append((i, mask, angle))
    if actual != expected or mask:
        raise ValueError("PREPARE control patterns or rotations differ")


def check_controls(strategy="split"):
    """Check all basis columns together, including relative phases and scratch cleanup."""
    from qiskit.quantum_info import Operator
    from qrisp import QuantumFloat

    worst = 0.0
    angle = 0.713
    for n in range(1, 7):
        q = QuantumFloat(n + 1)
        controlled_ry(list(q[:n]), q[n], angle, strategy)
        base = q.qs.compile().transpile().num_qubits()
        qc = q.qs.compile(workspace=max(0, 9 - base)).transpile().to_qiskit()
        # Qiskit orders the first n controls as the least significant bits,
        # then the target, then initially zero scratch qubits.
        dim = 1 << (n + 1)
        actual = Operator(qc).data[:, :dim]
        expected = np.eye(len(actual), dim, dtype=complex)
        pair = [(1 << n) - 1, dim - 1]
        s, c = np.sin(angle / 2), np.cos(angle / 2)
        expected[np.ix_(pair, pair)] = [[c, -s], [s, c]]
        error = float(np.max(np.abs(actual - actual[0, 0] * expected)))
        if not error < 1e-10:
            raise ValueError(f"Qrisp controlled Ry failed for {n} controls: {error}")
        worst = max(worst, error)
    return worst



if __name__ == "__main__":
    # Compare Qrisp lowerings without replacing the official per-case cache.
    import argparse
    from wide_cases import WORK, b, cost, metrics, v
    from wide_models import transforms

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("strategy", choices=["default", "split", "flag"])
    parser.add_argument("--mcm", action="store_true")
    args = parser.parse_args()
    _, _, q, target = transforms("prepare", prepare_strategy=args.strategy)
    if args.mcm:
        base = q.qs.compile(compile_mcm=True).transpile().num_qubits()
        asm = q.qs.compile(workspace=max(0, 9-base), compile_mcm=True).transpile().to_qasm3()
    else:
        asm = b.compile_qrisp(q, 9)[0]
    path = WORK / f"inspect_{args.strategy}_{int(args.mcm)}.qasm"
    path.write_text(asm)
    state, wires = v.remove_clean_zero_qubits(v.simulate(path))
    err = v.state_error(target, state, tuple(range(7)))
    if len(wires) != 7 or not err < 1e-8:
        raise ValueError(f"Unexpected PREPARE output: {err}")
    print("Output error", err)
    print("Width, depth, T-count, expected T-depth", metrics(cost("prepare", asm)))
    print("Isolated unitary check (without MCM)", check_controls(args.strategy))
