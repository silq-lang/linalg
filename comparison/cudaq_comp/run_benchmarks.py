"""Generate common-basis Silq versus CUDA-Q Algorithms resource metrics."""

from __future__ import annotations

import argparse
import importlib
import importlib.metadata
import itertools
import json
import operator
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True

from cudaq_trace_export import trace_to_qasm


HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "outputs"
EPSILON = 1e-6
SILQ_COMPILER = os.environ.get("SILQ_COMPILER", shutil.which("silq") or "silq")
HQIR_EXECUTABLE = os.environ.get("HQIR_EXECUTABLE", shutil.which("hqir") or "hqir")
HQIR_FLAGS = ("--use-mbu", "--yolo", "--lower-mcx")

BENCHMARKS = [
    ("qft", "Quantum Fourier transform, 5 qubits"),
    ("givens", "Adjacent Givens rotation, 2 qubits"),
    ("slater", "Real Slater determinant, 4 orbitals / 2 electrons"),
    ("qq_adder", "In-place register addition, 4+4 qubits"),
    ("comparator", r"Constant comparator ($x<6$), 5-bit input"),
    ("trotter", "Second-order product formula, 2 steps"),
    ("qroam", "Paper QROAM, 8 non-affine two-bit entries, block size 2"),
    ("pauli_prepare", "Pauli-LCU PREPARE, 3 terms"),
    ("pauli_select", "Signed Pauli-LCU SELECT, 3 terms"),
    ("walk", "Pauli-LCU qubitization walk, power 2"),
    ("qsvt", "Degree-3 QSVT sequence"),
]
EXACT_DYNAMIC_ROWS = {"qq_adder"}

def run(
    command: list[str],
    *,
    stdin: str | None = None,
    cwd: Path = HERE,
    extra_env: dict[str, str] | None = None,
) -> str:
    environment = {
        **os.environ,
        "MPLCONFIGDIR": str(HERE / ".mplconfig"),
        "XDG_CACHE_HOME": str(HERE / ".cache"),
        **(extra_env or {}),
    }
    process = subprocess.run(
        command,
        input=stdin,
        text=True,
        capture_output=True,
        cwd=cwd,
        check=False,
        timeout=1800,
        env=environment,
    )
    if process.returncode:
        raise RuntimeError(
            f"Command failed ({process.returncode}): {' '.join(command)}\n"
            f"stdout:\n{process.stdout}\nstderr:\n{process.stderr}"
        )
    return process.stdout


def export_silq(name: str) -> str:
    qasm = run([
        HQIR_EXECUTABLE, "--silq-compiler", SILQ_COMPILER,
        str(HERE / f"{name}.slq"), "-O3", "--flatten", "-R2",
        *HQIR_FLAGS, "--qasm",
    ])
    return qasm


def export_qroam() -> str:
    """Compile the full adaptive QROAM once."""
    return run([
        HQIR_EXECUTABLE, "--silq-compiler", SILQ_COMPILER,
        str(HERE / "qroam.slq"), "-O3", "--flatten", "-R2",
        *HQIR_FLAGS, "--qasm",
    ])


def export_cudaq(name: str) -> str:
    module = importlib.import_module(name)
    values = [
        0.0,
        math.pi,
        math.pi / 2.0,
        math.pi / 4.0,
        math.pi / 6.0,
        math.pi / 12.0,
        *module.known_angles(),
    ]
    angles = {
        scale * float(value)
        for value in values
        for scale in (-2.0, -1.0, -0.5, 0.5, 1.0, 2.0)
    }
    return trace_to_qasm(
        module.build_kernel(), known_angles=sorted(angles)
    )


def validate_dynamic_silq(name: str) -> dict:
    """Execute a measurement/feed-forward Silq circuit without flattening it."""
    output = run([
        SILQ_COMPILER,
        "--run",
        "--repeat=32",
        "--seed=7",
        "--print-format=json-stream",
        str(HERE / f"{name}.slq"),
    ])
    events = [json.loads(line) for line in output.splitlines() if line.strip()]
    passed = (
        len(events) == 32
        and all(event.get("event") == "finished" for event in events)
        and all(event.get("error_probability") == 0.0 for event in events)
    )
    if not passed:
        raise RuntimeError(f"Dynamic Silq validation failed for {name}")
    return {
        "dynamic_circuit": True,
        "width": None,
        "depth": None,
        "t-count": None,
        "validation_runs": len(events),
        "note": "Mid-circuit measurement/feed-forward; static QASM metrics unavailable.",
    }


SYMMETRIC_GATE = re.compile(
    r"^(\s*)(cp\([^)]*\)|cz|swap)\s+([^,;]+),\s*([^;]+);"
)
CONTROLLED_GATE = re.compile(
    r"^(\s*)(ccx|ctrl(?:\((\d+)\))?\s*@\s*[a-z]+(?:\([^)]*\))?)\s+([^;@]+);"
)
MULTI_CONTROLLED = re.compile(
    r"^(\s*)ctrl\((\d+)\)\s*@\s*([a-z]+)(\(([^)]*)\))?\s+([^;@]+);"
)
SIGNED_CONTROLLED = re.compile(
    r"^(\s*)((?:(?:negctrl|ctrl)(?:\(\d+\))?\s*@\s*)+)"
    r"([a-z]+)(\([^)]*\))?\s+([^;]+);\s*(?://.*)?$"
)
CONTROL_MODIFIER = re.compile(r"(negctrl|ctrl)(?:\((\d+)\))?\s*@")
PHASE_GATE = re.compile(
    r"^(p\(([^)]*)\)|t|tdg|inv @ t|s|sdg|inv @ s|z)\s+([^,;]+);$"
)
PHASE_ANGLES = {
    "t": math.pi / 4,
    "tdg": -math.pi / 4,
    "inv @ t": -math.pi / 4,
    "s": math.pi / 2,
    "sdg": -math.pi / 2,
    "inv @ s": -math.pi / 2,
    "z": math.pi,
}


def merge_adjacent_phases(qasm: str) -> str:
    """Apply the same exact phase peephole used by the earlier comparison."""

    def phase_of(line: str):
        if line[:1].isspace():
            return None
        match = PHASE_GATE.match(line.split("//")[0].strip())
        if not match:
            return None
        if match.group(2) is not None:
            angle = float(eval(
                match.group(2), {"pi": math.pi, "__builtins__": {}}
            ))
        else:
            angle = PHASE_ANGLES[match.group(1)]
        return match.group(3).strip(), angle

    output: list[str] = []
    pending: tuple[str, float] | None = None

    def flush() -> None:
        if pending is None:
            return
        angle = math.remainder(pending[1], 2 * math.pi)
        if abs(angle) > 1e-12:
            output.append(f"p({angle!r}) {pending[0]};")

    for line in qasm.splitlines():
        phase = phase_of(line)
        if phase and pending and phase[0] == pending[0]:
            pending = (pending[0], pending[1] + phase[1])
            continue
        flush()
        pending = phase
        if phase is None:
            output.append(line)
    flush()
    return "\n".join(output) + "\n"


def canonicalize(qasm: str) -> str:
    """Make symmetric-operand ordering deterministic for both toolchains."""
    lines = []
    for line in qasm.splitlines():
        code = line.split("//")[0]
        match = SYMMETRIC_GATE.match(code)
        if match:
            first, second = sorted([match.group(3).strip(), match.group(4).strip()])
            line = f"{match.group(1)}{match.group(2)} {first}, {second};"
        elif match := CONTROLLED_GATE.match(code):
            operands = [item.strip() for item in match.group(4).split(",")]
            count = 2 if match.group(2) == "ccx" else int(match.group(3) or 1)
            if "gphase" in match.group(2):
                count = len(operands)
            operands = sorted(operands[:count]) + operands[count:]
            line = f"{match.group(1)}{match.group(2)} {', '.join(operands)};"
        lines.append(line)
    return "\n".join(lines) + "\n"


def normalize_signed_controls(qasm: str) -> str:
    """Normalize signed controls on rotations that benefit from a clean ancilla."""
    lines = []
    for line in qasm.splitlines():
        match = SIGNED_CONTROLLED.match(line)
        if match is None:
            lines.append(line)
            continue
        modifiers = CONTROL_MODIFIER.findall(match.group(2))
        count = sum(int(size or 1) for _, size in modifiers)
        gate = match.group(3)
        if count < 2 or not any(kind == "negctrl" for kind, _ in modifiers):
            lines.append(line)
            continue
        if gate not in {"rx", "ry", "rz", "p", "gphase"}:
            lines.append(line)
            continue
        if gate == "gphase":
            angle = float(eval(match.group(4)[1:-1], {"pi": math.pi, "__builtins__": {}}))
            if abs(math.remainder(angle, math.pi / 2)) < 1e-12:
                lines.append(line)
                continue
        if gate == "p" and match.group(4) is None:
            lines.append(line)
            continue
        operands = [operand.strip() for operand in match.group(5).split(",")]
        if len(operands) < count or (gate == "gphase" and len(operands) != count):
            raise ValueError(f"Invalid controlled gate: {line}")
        negatives = []
        offset = 0
        for kind, size in modifiers:
            width = int(size or 1)
            if kind == "negctrl":
                negatives.extend(operands[offset:offset + width])
            offset += width
        indent = match.group(1)
        lines.extend(f"{indent}x {operand};" for operand in negatives)
        lines.append(
            f"{indent}ctrl({count}) @ {gate}{match.group(4) or ''} "
            f"{', '.join(operands)};"
        )
        lines.extend(f"{indent}x {operand};" for operand in reversed(negatives))
    return "\n".join(lines) + "\n"


def lower_multi_controlled(qasm: str) -> str:
    """Use the same clean-ancilla Toffoli ladder for both frameworks."""
    needed = 0

    def and_chain(controls: list[str], indent: str):
        nonlocal needed
        if len(controls) == 1:
            return controls[0], []
        operations = []
        top = controls[0]
        for index, control in enumerate(controls[1:]):
            ancilla = f"_mc_anc[{index}]"
            operations.append(f"{indent}ccx {top}, {control}, {ancilla};")
            top = ancilla
        needed = max(needed, len(controls) - 1)
        return top, operations

    lines = []
    for line in qasm.splitlines():
        match = MULTI_CONTROLLED.match(line.split("//")[0])
        if not match or int(match.group(2)) < 2:
            lines.append(line)
            continue
        indent = match.group(1)
        count = int(match.group(2))
        gate = match.group(3)
        params = match.group(4) or ""
        parameter = match.group(5)
        operands = [item.strip() for item in match.group(6).split(",")]
        controls, targets = operands[:count], operands[count:]
        if gate == "gphase":
            angle = float(eval(parameter, {"pi": math.pi, "__builtins__": {}}))
            if abs(math.remainder(angle, 2 * math.pi)) < 1e-12:
                continue
            if abs(math.remainder(angle, math.pi / 2)) < 1e-12:
                top, operations = and_chain(controls[:-1], indent)
                body = [f"{indent}cp({parameter}) {top}, {controls[-1]};"]
            else:
                top, operations = and_chain(controls, indent)
                body = [f"{indent}p({parameter}) {top};"]
        elif gate == "x":
            top, operations = and_chain(controls[:-1], indent)
            body = [f"{indent}ccx {top}, {controls[-1]}, {targets[0]};"]
        else:
            top, operations = and_chain(controls, indent)
            body = [
                f"{indent}ctrl(1) @ {gate}{params} {top}, {', '.join(targets)};"
            ]
        lines.extend(operations + body + operations[::-1])

    if needed:
        declarations = [
            index
            for index, line in enumerate(lines)
            if re.match(r"\s*(qubit|qreg)\b", line)
        ]
        lines.insert(declarations[-1] + 1, f"qubit[{needed}] _mc_anc;")
    return "\n".join(lines) + "\n"


def parse_dynamic_costs(output: str) -> dict | None:
    if not output.lstrip().startswith('{'):
        return None
    result = json.loads(output)
    if result.get("analysis") != "dynamic":
        return None
    result["depth"] = result.get("depth-bounds", {}).get("depth", {}).get("upper")
    result["t-count"] = result["t-count"]["upper"]
    return result


def metrics(qasm: str) -> dict:
    normalized = lower_multi_controlled(canonicalize(normalize_signed_controls(qasm)))
    output = run(
        [
            "qasmviz",
            "--clifford-t",
            "--eps",
            str(EPSILON),
            "--opt",
            "3",
            "--cost",
            "--json",
        ],
        stdin=normalized,
    )
    dynamic = parse_dynamic_costs(output)
    if dynamic is not None:
        return dynamic
    marker = output.rfind("\n{\n  \"width\"")
    if marker < 0:
        marker = output.find("{\n  \"width\"")
    if marker < 0:
        raise RuntimeError(f"Could not locate qasmviz JSON:\n{output}")
    return json.loads(output[marker + (1 if output[marker] == "\n" else 0):])


def dynamic_clifford_t_metrics(qasm: str) -> dict:
    """Cost an exact Clifford+T circuit while retaining feed-forward."""
    normalized = merge_adjacent_phases(canonicalize(qasm))
    output = run(["qasmviz", "--cost", "--json"], stdin=normalized)
    dynamic = parse_dynamic_costs(output)
    if dynamic is not None:
        return dynamic
    marker = output.rfind("\n{\n  \"width\"")
    if marker < 0:
        marker = output.find("{\n  \"width\"")
    if marker < 0:
        raise RuntimeError(f"Could not locate qasmviz JSON:\n{output}")
    result = json.loads(
        output[marker + (1 if output[marker] == "\n" else 0):]
    )
    rotations = result.get("rotations", {})
    gates = result.get("gates", {}).get("gates", {})
    result["t-count"] = (
        rotations.get("t-count", 0)
        + gates.get("t", 0)
        + gates.get("tdg", 0)
    )
    return result


def qroam_metrics(qasm: str) -> dict:
    """Cost every measurement path of one Clifford+T circuit."""
    from openqasm3 import ast, parse

    lowered = run([
        "qasmviz", "--clifford-t", "--eps", str(EPSILON), "--opt", "3",
        "--no-cost", "--dump",
    ], stdin=qasm)
    statements = parse(lowered).statements
    register, = (item for item in statements if isinstance(item, ast.QubitDeclaration))
    width = register.size.value
    operations = {
        "+": operator.add, "-": operator.sub, "/": operator.floordiv,
        "%": operator.mod, "==": operator.eq, "^": operator.xor,
        "&&": operator.and_, "||": operator.or_,
    }

    def guarded_wires(block):
        for item in block:
            if isinstance(item, ast.QuantumGate):
                yield from (q.indices[0][0].value for q in item.qubits)
            elif isinstance(item, ast.BranchingStatement):
                yield from guarded_wires(item.if_block + item.else_block)

    def branch(outcomes: tuple[int, ...]) -> tuple[int, int, int, int]:
        memory = {}
        quantum_depth = [0] * width
        adaptive_depth = [0] * width
        t_depth = [0] * width
        remaining = iter(outcomes)
        t_count = measurements = resets = 0

        def evaluate(expr):
            # Keep the cycle at which a classical value is available.
            if isinstance(expr, (ast.BooleanLiteral, ast.IntegerLiteral)):
                return expr.value, (0, 0)
            if isinstance(expr, ast.Identifier):
                return memory[expr.name]
            if isinstance(expr, ast.BinaryExpression):
                left, left_ready = evaluate(expr.lhs)
                right, right_ready = evaluate(expr.rhs)
                return operations[expr.op.name](left, right), join(left_ready, right_ready)
            raise ValueError(f"Unsupported QROAM classical expression: {expr}")

        def schedule(operands, guard, is_t=False):
            wires = [operand.indices[0][0].value for operand in operands]
            gate_layer = max(quantum_depth[q] for q in wires) + 1
            adaptive_layer = max(guard[0], *(adaptive_depth[q] for q in wires)) + 1
            t_layer = max(guard[1], *(t_depth[q] for q in wires)) + int(is_t)
            for q in wires:
                quantum_depth[q] = gate_layer
                adaptive_depth[q] = adaptive_layer
                t_depth[q] = t_layer
            return adaptive_layer, t_layer

        def join(a, b):
            return max(a[0], b[0]), max(a[1], b[1])

        def execute(block, guard=(0, 0)):
            nonlocal t_count, measurements, resets
            for item in block:
                if isinstance(item, ast.BranchingStatement):
                    condition, ready = evaluate(item.condition)
                    ready = join(guard, ready)
                    # As in qasmviz, a later use must wait even if a gate was skipped.
                    for q in guarded_wires(item.if_block + item.else_block):
                        adaptive_depth[q] = max(adaptive_depth[q], ready[0])
                        t_depth[q] = max(t_depth[q], ready[1])
                    execute(item.if_block if condition else item.else_block, ready)
                elif isinstance(item, ast.ClassicalAssignment) and item.op.name == "=":
                    value, ready = evaluate(item.rvalue)
                    memory[item.lvalue.name] = value, join(guard, ready)
                elif isinstance(item, ast.QuantumGate):
                    if item.modifiers or item.name.name not in {"cx", "h", "s", "sdg", "t", "tdg"}:
                        raise ValueError(f"Gate outside the QROAM cost basis: {item}")
                    schedule(item.qubits, guard, item.name.name in {"t", "tdg"})
                    t_count += item.name.name in {"t", "tdg"}
                elif isinstance(item, ast.QuantumMeasurementStatement):
                    ready = schedule([item.measure.qubit], guard)
                    memory[item.target.name] = next(remaining), ready
                    measurements += 1
                elif isinstance(item, ast.QuantumReset):
                    schedule([item.qubits], guard)
                    resets += 1
                elif isinstance(item, (ast.Include, ast.QubitDeclaration, ast.ClassicalDeclaration)):
                    continue
                elif isinstance(item, ast.QuantumPhase) and not item.qubits and not item.modifiers:
                    continue
                else:
                    raise ValueError(f"Unsupported QROAM statement: {item}")

        execute(statements)
        if measurements != len(outcomes):
            raise ValueError("QROAM branch did not use the expected measurements and resets")
        return max(quantum_depth), max(adaptive_depth), t_count, max(t_depth)

    # Two selector erasures per lookup, four word measurements and one
    # unary erasure. Keep this check tied to the published benchmark.
    measurement_count = sum(isinstance(item, ast.QuantumMeasurementStatement) for item in statements)
    outcomes = itertools.product((0, 1), repeat=measurement_count)
    costs = [branch(bits) for bits in outcomes]
    gate_depth, adaptive_depth, t_count, td = map(max, zip(*costs))
    if any(cost[3] != td for cost in costs):
        raise ValueError("QROAM needs branch probabilities for variable T-depth")
    return {
        "t-depth": td,
        "width": width, "depth": adaptive_depth, "t-count": t_count,
        "gate_depth_ignoring_measurement_dependencies": gate_depth,
        "compiler": "hqir-rs", "dynamic_circuit": True, "branch_count": len(costs),
    }


def benchmark_qroam(description: str, qasm_dir: Path) -> dict:
    print("[qroam] HQIR-RS and CUDA-Q", flush=True)
    validate_dynamic_silq("qroam")
    qasm = export_qroam()
    (qasm_dir / "qroam_silq.qasm").write_text(qasm)
    silq_result = qroam_metrics(qasm)
    cudaq_qasm = export_cudaq("qroam")
    cudaq_path = qasm_dir / "qroam_cudaq.qasm"
    cudaq_path.write_text(cudaq_qasm)
    return {
        "id": "qroam", "description": description, "silq": silq_result,
        "cudaq": metrics(cudaq_qasm),
        "comparison_scope": "end-to-end coherent lookup into a zero output",
        "cleanup": {"silq": "measurement and feed-forward", "cudaq": "coherent reversal"},
    }


def write_tables(results: list[dict]) -> None:
    markdown = [
        "# Plain Silq versus CUDA-Q Algorithms",
        "",
        "Unitary rows use qasmviz Clifford+T synthesis (`--opt 3 --eps 1e-6`).",
        "",
        "| Benchmark | Silq width | Silq depth | Silq T | CUDA-Q width | CUDA-Q depth | CUDA-Q T |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for result in results:
        silq, cudaq = result["silq"], result["cudaq"]
        sw = "--" if silq["width"] is None else silq["width"]
        sd = "--" if silq["depth"] is None else silq["depth"]
        st = "--" if silq["t-count"] is None else silq["t-count"]
        markdown.append(
            f"| {result['description']} | {sw} | {sd} | "
            f"{st} | {cudaq['width']} | {cudaq['depth']} | "
            f"{cudaq['t-count']} |"
        )
    markdown.extend([
        "",
        "- T includes T and T-dagger gates.",
        "- The QQ-adder row retains Silq's mid-circuit measurement/feed-forward and is costed in exact Clifford+T without unitary-only optimization; CUDA-Q uncomputes its carry coherently.",
        "- PREPARE, SELECT, Walk, and QSVT use the same Pauli LCU with alpha=1.",
        "- Silq QROAM uses HQIR-RS. The reported depth counts quantum layers across all measurement outcomes. Depth including measurement dependencies is recorded in `outputs/results.json`.",
        "- Both QROAM circuits prepare the same address and output state and clear their workspace. Silq uses measurement and feed-forward; CUDA-Q uses the coherent `select_swap` library circuit.",
        "- State equivalence is recorded in `outputs/state_verification.json`.",
        "",
    ])
    (HERE / "table.md").write_text("\n".join(markdown))

    rows = []
    for result in results:
        silq, cudaq = result["silq"], result["cudaq"]
        sw = "--" if silq["width"] is None else silq["width"]
        sd = "--" if silq["depth"] is None else silq["depth"]
        st = "--" if silq["t-count"] is None else silq["t-count"]
        description = result["description"].replace("_", r"\_")
        rows.append(
            f"{description} & {sw} & {sd} & "
            f"{st} & {cudaq['width']} & {cudaq['depth']} & "
            f"{cudaq['t-count']} \\\\"
        )
    tex = "\n".join([
        r"\documentclass[10pt]{article}",
        r"\usepackage[T1]{fontenc}",
        r"\usepackage[margin=0.6in]{geometry}",
        r"\usepackage{amsmath}",
        r"\usepackage{array}",
        r"\usepackage{booktabs}",
        r"\usepackage{tabularx}",
        r"\pagestyle{empty}",
        r"\begin{document}",
        "",
        r"\begin{table}[h]",
        r"\centering",
        r"\caption{Resource comparison between plain Silq and CUDA-Q Algorithms.}",
        r"\label{tab:silq-cudaq}",
        r"\small",
        r"\setlength{\tabcolsep}{3pt}",
        r"\renewcommand{\arraystretch}{1.1}",
        r"\begin{tabularx}{\columnwidth}{",
        r"    >{\raggedright\arraybackslash}X",
        r"    *{6}{>{\centering\arraybackslash}p{0.075\columnwidth}}",
        r"}",
        r"    & \multicolumn{3}{c}{Plain Silq}",
        r"    & \multicolumn{3}{c}{CUDA-Q} \\",
        r"Algorithm",
        r"    & width & depth & T-count",
        r"    & width & depth & T-count \\",
        r"\cmidrule(lr){2-4}",
        r"\cmidrule(lr){5-7}",
        *rows,
        r"\end{tabularx}",
        r"\end{table}",
        "",
        r"\end{document}",
        "",
    ])
    (HERE / "table.tex").write_text(tex)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qroam-only", action="store_true", help="Refresh the QROAM row.")
    args = parser.parse_args()
    if args.qroam_only:
        from verify_states import verify_qroam

        with tempfile.TemporaryDirectory(prefix="cudaq_comp_qroam_") as scratch:
            qasm_dir = Path(scratch)
            row = benchmark_qroam(dict(BENCHMARKS)["qroam"], qasm_dir)
            report = verify_qroam(qasm_dir / "qroam_cudaq.qasm")
        if not report["passed"]:
            raise RuntimeError(f"QROAM output states differ: {report}")
        for filename, key, replacement in (
            ("results.json", "benchmarks", row),
            ("state_verification.json", None, report),
        ):
            path = OUTPUT / filename
            payload = json.loads(path.read_text())
            rows = payload[key] if key else payload
            index = next(i for i, entry in enumerate(rows) if entry["id"] == "qroam")
            rows[index] = replacement
            path.write_text(json.dumps(payload, indent=2))
            if key:
                write_tables(rows)
        return

    OUTPUT.mkdir(exist_ok=True)
    qasm_dir = OUTPUT / "qasm"
    qasm_dir.mkdir(exist_ok=True)
    results = []
    for name, description in BENCHMARKS:
        if name == "qroam":
            results.append(benchmark_qroam(description, qasm_dir))
            continue
        print(f"[{name}] Silq", flush=True)
        silq_qasm = export_silq(name)
        print(f"[{name}] CUDA-Q", flush=True)
        cudaq_qasm = export_cudaq(name)
        (qasm_dir / f"{name}_silq.qasm").write_text(silq_qasm)
        (qasm_dir / f"{name}_cudaq.qasm").write_text(cudaq_qasm)
        silq_metric_function = (
            dynamic_clifford_t_metrics if name in EXACT_DYNAMIC_ROWS else metrics
        )
        results.append({
            "id": name,
            "description": description,
            "silq": silq_metric_function(silq_qasm),
            "cudaq": metrics(cudaq_qasm),
        })

    payload = {
        "configuration": {
            "silq_compiler": SILQ_COMPILER,
            "hqir_executable": HQIR_EXECUTABLE,
            "hqir_flags": list(HQIR_FLAGS),
            "qasmviz_executable": shutil.which("qasmviz"),
            "cudaq_algorithms_commit": "87f8d0fe938439041bca6fc13691d89a11775e66",
            "cudaq": importlib.metadata.version("cudaq"),
            "cudaq_algorithms": "official Git commit 87f8d0fe",
            "qasmviz_optimization": 3,
            "rotation_synthesis_epsilon": EPSILON,
        },
        "benchmarks": results,
    }
    (OUTPUT / "results.json").write_text(json.dumps(payload, indent=2))
    write_tables(results)
    print("[verify] comparing output states", flush=True)
    run(
        [sys.executable, str(HERE / "verify_states.py")],
        extra_env={"QASM_DIR": str(qasm_dir)},
    )



if __name__ == "__main__":
    main()
