"""Run the benchmarks, check their outputs and regenerate paper_tables.tex."""
import argparse
import json
import math
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from fractions import Fraction
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / ".wide_cache"
LABELS = {
    "qft": "QFT (14 qubits)",
    "iqft": "Inverse QFT (14 qubits)",
    "phase": "Controlled phase (9 controls)",
    "addition": "Register addition (12 bits)",
    "subtract": "Register subtraction (12 bits)",
    "constant": "Constant addition (12 bits)",
    "comparator": "Compare with 6 (12 bits)",
    "register": "Compare two 7-bit registers",
    "lookup": "QROAM (8 four-bit words, block 2)",
    "givens": "Givens sweep (12 orbitals)",
    "slater": "Slater determinant (5 of 10)",
    "pauli": "Pauli evolution (12 qubits)",
    "ising": "TFIM, first order (12 spins)",
    "chain": "Second-order formula (12 spins)",
    "prepare": "LCU PREPARE (128 terms, shared tree)",
    "select": "LCU SELECT (8 terms, 6 qubits)",
    "tridiag": "Tridiagonal encoding (16 by 16)",
    "tfim": "TFIM encoding (7 spins)",
    "heisenberg": "Heisenberg encoding (6 spins)",
    "cheby": "TFIM Chebyshev (6 spins, degree 2)",
    "walk": "Qubitization (6 qubits, 2 steps)",
    "qsvt": "QSVT (6 qubits, shared phases)",
    "native": "QSVT (6 qubits, exact Chebyshev $T_3$)",
    "qsp": "TFIM simulation (4 spins, degree 28)",
    "inv": "Pseudoinverse (8 qubits, 2 eigenvalues)",
    "qpe": "Phase estimation (9 phase bits)",
    "qae": "Amplitude estimation (8 phase bits)",
    "filter": "Eigenstate filter (8 qubits, 2 eigenvalues)",
    "hhl": "HHL (16 by 16, 5 phase bits)",
    "conv": "Cubic convolution (8 qubits)",
    "fourier": "Fourier loader (256 samples)",
}
QRISP_ONLY = {"qpe", "qae", "filter", "hhl", "conv", "fourier"}
SYSTEMS = {"qrisp": "Qrisp", "cudaq": "CUDA-Q"}
METRICS = ["Width", "Depth", "T-count", "Expected T-depth"]
# These tasks have different procedures, success probabilities or normalization.
DIFFERENT = {
    "qrisp": {"constant", "comparator", "register", "lookup", "conv", "fourier"},
    "cudaq": {"addition", "subtract", "constant", "comparator", "register", "lookup", "qsp", "inv"},
}
BLOCKS = {"tridiag", "tfim", "heisenberg", "cheby", "walk", "qsvt", "native",
          "qsp", "inv", "filter"}

def t_depth(metric):
    if "components" in metric:
        return sum(t_depth(part) for part in metric["components"].values())
    if metric.get("t-depth") is not None:
        return metric["t-depth"]
    mean = metric.get("expected-depths", {}).get("t-depth")
    if mean:
        return mean["numerator"] / mean["denominator"]
    interval = metric.get("depth-bounds", {}).get("t-depth")
    if interval and interval["lower"] == interval["upper"]:
        return interval["lower"]
    # In the exact adder export all non-Clifford gates are pi/4 rotations.
    rotations = metric.get("rotations", {})
    if rotations.get("t-count") == metric["t-count"] and rotations.get("t-depth") is not None:
        return rotations["t-depth"]
    raise ValueError(f"No verified T-depth for {metric}")


def metrics(m):
    return [m["width"], m["depth"], m["t-count"], t_depth(m)]


def dominates(a, b):
    return a != b and all(x <= y for x, y in zip(a, b))


def checked_cost(name, system, verification):
    """Derive each published tuple from the actual export cost files."""
    def raw(part):
        return json.loads((CACHE / f"{name}_{part}.cost").read_text())
    if (name, system) == ("qsp", "cudaq"):
        parts = [metrics(raw(part)) for part in ("cos", "sin")]
        if parts != verification["checks"]["components"]:
            raise ValueError("Inconsistent CUDA-Q simulation components")
        return [max(x) if i == 0 else sum(x) for i, x in enumerate(zip(*parts))]
    cost = raw(system)
    mean = verification.get("mbu_mean", {})
    if mean.get("framework") == system:
        bounds = cost["depth-bounds"]["t-depth"]
        depth = Fraction(mean["exact_fraction"])
        if mean["bounds"] != bounds or not bounds["lower"] <= depth <= bounds["upper"]:
            raise ValueError(f"Invalid adaptive depth in {name} {system}")
        cost["t-depth"] = float(depth)
    return metrics(cost)


def combine():
    """Refuse missing cases or unverified numbers, including undefined depths."""
    rows, checks, toolchain = {}, {}, None
    for name in LABELS:
        payload = json.loads((CACHE/f"{name}.json").read_text())
        if not {"versions","flags","epsilon","qrisp_workspace"}.issubset(payload):
            raise ValueError(f"Missing run details for {name}. Rerun this case.")
        current = {key:payload.pop(key) for key in ("versions","flags","epsilon")}
        if toolchain is None:
            toolchain = current
        if current != toolchain or current["flags"] != ["--use-mbu","--yolo","--lower-mcx"] or current["epsilon"] != 1e-6:
            raise ValueError(f"Inconsistent compiler or synthesis settings for {name}")
        if name == "prepare" and (not payload.get("matched_tree") or payload.get("qrisp_controls") != "split"):
            raise ValueError("Rerun PREPARE with grouped Qrisp controls")
        r = payload.pop("metrics")
        required = {"silq", "qrisp"} if name in QRISP_ONLY else {"silq", "qrisp", "cudaq"}
        if set(r) != required or not required.issubset(payload["checks"]):
            raise ValueError(f"Incomplete {name}")
        workspace = payload["qrisp_workspace"]
        budget = max(0, r["silq"][0] - workspace["base_width"])
        if workspace["offered"] != budget or workspace["selected"] not in (0,budget):
            raise ValueError(f"Wrong workspace budget for {name}")
        if name in ("addition", "subtract"):
            errors = payload["checks"].get("synthesized_errors", {})
            if set(errors) != required or any(not 0 <= e < 1e-8 for e in errors.values()):
                raise ValueError(f"Missing or failed synthesized state check in {name}")
        if name == "lookup":
            tests = payload["checks"]["all_branches"]
            if any(tests[k][0] != 32768 or not 0 <= tests[k][1] < 1e-10
                   for k in ("hqir", "clifford_t")):
                raise ValueError("Lookup export failed")
        if name in BLOCKS:
            full = payload["checks"].get("full_state_errors", {})
            expected = required - {"silq"} - ({"cudaq"} if name in {"qsp","inv"} else set())
            if set(full) != expected or any(not 0 <= err < 1e-8 for err in full.values()):
                raise ValueError(f"Missing or failed full-state check in {name}")
        for k, values in r.items():
            if len(values) != 4 or any(x is None or not math.isfinite(x) or x < 0 for x in values):
                raise ValueError(f"Undefined metric in {name} {k}")
            if values != checked_cost(name, k, payload):
                raise ValueError(f"Cost file disagrees with {name} {k}")
            match = payload["checks"][k]
            if isinstance(match, dict):
                if not (match["fidelity"] >= .9999 and match["target_fidelity"] >= .9999):
                    raise ValueError(f"Failed fidelity test in {name} {k}")
                if name=="inv" and not match["beta_eff"]>0:
                    raise ValueError(f"Invalid inverse scale in {k}")
                if k=="cudaq" and name in ("qsp","inv") and not match["recovered_norm_squared"]>0:
                    raise ValueError(f"Invalid recovered vector in {name}")
            elif not 0 <= match < 1e-8:
                raise ValueError(f"Failed amplitude test in {name} {k}")
        rows[name], checks[name] = r, payload
    stamp = max((CACHE/f"{name}.json").stat().st_mtime for name in LABELS)
    return dict(**toolchain, measured_on=datetime.fromtimestamp(stamp,timezone.utc).date().isoformat(),
                task_only={k:sorted(v) for k,v in DIFFERENT.items()},
                metrics=METRICS, benchmarks=rows, verification=checks)


# Short labels keep both tables aligned on one page.
DISPLAY = {
    "qft": ("QFT", "14 qubits"),
    "iqft": ("Inverse QFT", "14 qubits"),
    "phase": ("Controlled phase", "9 controls"),
    "addition": ("Register addition", "12 bits"),
    "subtract": ("Register subtraction", "12 bits"),
    "constant": ("Constant addition", "12 bits, +1371"),
    "comparator": ("Compare with 6", "12 bits"),
    "register": ("Compare registers", "7 bits each"),
    "lookup": ("QROAM", r"$8\times4$ bits, block 2"),
    "givens": ("Givens sweep", "12 orbitals"),
    "slater": ("Slater determinant", "5 of 10 orbitals"),
    "pauli": ("Pauli evolution", "12 qubits"),
    "ising": ("First-order TFIM", "12 spins, 14 steps"),
    "chain": ("Second-order formula", "12 spins, 2 steps"),
    "prepare": ("LCU PREPARE", "128 terms"),
    "select": ("LCU SELECT", "6 qubits, 8 terms"),
    "tridiag": ("Tridiagonal encoding", r"$16\times16$ matrix"),
    "tfim": ("TFIM encoding", "7 spins"),
    "heisenberg": ("Heisenberg encoding", "6 spins"),
    "cheby": ("TFIM Chebyshev", "6 spins, degree 2"),
    "walk": ("Qubitization walk", "6 qubits, 2 steps"),
    "qsvt": ("QSVT, shared phases", "6 qubits, degree 3"),
    "native": ("QSVT, Chebyshev", r"6 qubits, exact $T_3$"),
    "qsp": ("TFIM simulation", "4 spins, degree 28"),
    "inv": ("Pseudoinverse", "8 qubits, 2 levels"),
    "qpe": ("Phase estimation", "9 phase bits"),
    "qae": ("Amplitude estimation", "8 phase bits"),
    "filter": ("Eigenstate filter", "8 qubits, degree 28"),
    "hhl": ("HHL", r"$16\times16$, 5 phase bits"),
    "conv": ("Cubic convolution", "8 qubits"),
    "fourier": ("Fourier loader", "256 samples"),
}


def format_cost(value):
    return format(int(value) if value == int(value) else value, ",")


def cells(data, name, key):
    """Emphasize only strict improvements that persisted across measured passes."""
    row = data["benchmarks"][name]
    a, b = row["silq"], row[key]
    check = data["verification"][name]
    samples = [a, check.get("previous_silq", a), *check.get("earlier_silq", [])]
    silq_wins = all(dominates(m, b) for m in samples)
    partner_wins = all(dominates(b, m) for m in samples)
    for i, x in enumerate(a):
        yield x, all(m[i] < b[i] for m in samples), silq_wins
    for i, y in enumerate(b):
        yield y, all(y < m[i] for m in samples), partner_wins


def pass_count(data):
    return max(1 + int("previous_silq" in v) + len(v.get("earlier_silq", []))
               for v in data["verification"].values())


def latex(data):
    rows, versions = data["benchmarks"], data["versions"]
    date = datetime.fromisoformat(data["measured_on"]).strftime("%d %b %Y")
    def revision(tool):
        value = versions[tool]
        return value[:7] + ("*" if value.endswith("-modified") else "")
    note = ""
    if any("previous_silq" in v for v in data["verification"].values()):
        note = (rf"\varmark\ Silq costs varied. Run {pass_count(data)} shown. Both marks must hold across runs.\quad ")
    lines = [r"""\documentclass[10pt,a4paper]{article}
\usepackage[margin=10mm]{geometry}
\usepackage{array,booktabs}
\pagestyle{empty}
\setlength{\parindent}{0pt}
\setlength{\tabcolsep}{3.5pt}
\setlength{\aboverulesep}{1pt}
\setlength{\belowrulesep}{1pt}
\newcommand{\best}[1]{\textbf{#1}}
\newcommand{\taskmark}{\ensuremath{^{\dagger}}}
\newcommand{\varmark}{\ensuremath{^{*}}}
\newcolumntype{L}[1]{>{\raggedright\arraybackslash}p{#1}}
\newcolumntype{R}[1]{>{\raggedleft\arraybackslash}p{#1}}
\newcommand{\metrics}{Width & Depth & T-count & $E[D_T]$}
\begin{document}
{\Large\bfseries Quantum circuit benchmarks}\hfill """ + date + r"""\par
\vspace{3pt}
\small
Costs are per attempt. $E[D_T]$ is expected T-depth. Adaptive depth and T-count are upper bounds assuming zero classical latency.\par
\textbf{Bold} marks a lower cost. \underline{Underlining} marks the side that ties or wins on all four metrics and wins on at least one.\par
""" + note + r"""\taskmark\ Different circuit, success rate or recovery.\par
\vspace{3pt}
{\sffamily\footnotesize """ +
             rf"Silq \texttt{{{revision('Silq')}}} \quad HQIR-RS \texttt{{{revision('HQIR-RS')}}} \quad "
             rf"qasmviz \texttt{{{revision('qasmviz')}}} \quad Qrisp {versions['Qrisp']} \quad "
             rf"CUDA-Q {versions['CUDA-Q']} \quad Algorithms \texttt{{{revision('CUDA-Q Algorithms')}}}" +
             r"""\par
\texttt{""" + " ".join(data["flags"]) + r"""}\quad $\varepsilon=10^{-6}$\qquad
Qrisp may use extra workspace up to Silq's width. Fourier loader uses \texttt{-O2}.\par}
\vspace{5pt}
\fontsize{9}{10.7}\selectfont"""]
    for key, title in SYSTEMS.items():
        tasks = set(data["task_only"][key])
        if key == "cudaq":
            lines.append(r"\vspace{10pt}")
        lines.append(r"\refstepcounter{table}\label{tab:silq-" + key + r"""}%
\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}L{97pt}L{83pt}R{28pt}R{35pt}R{39pt}R{41pt}@{\hspace{17pt}}R{28pt}R{35pt}R{39pt}R{41pt}@{}}
\toprule
& & \multicolumn{4}{c}{\textbf{Silq}} & \multicolumn{4}{c}{\textbf{""" + title + r"""}} \\
\cmidrule(lr){3-6}\cmidrule(l){7-10}
Algorithm & Problem size & \metrics & \metrics \\
\midrule""")
        for name in (n for n in LABELS if key in rows[n]):
            if name == "qpe":
                lines.append(r"\midrule\multicolumn{10}{@{}l}{\itshape Additional benchmarks with Qrisp only} \\[1pt]")
            elif name in ("addition", "givens", "prepare", "walk"):
                lines.append(r"\addlinespace[2.5pt]")
            label, size = DISPLAY[name]
            if name in tasks:
                label += r"\taskmark"
            if "previous_silq" in data["verification"][name]:
                label += r"\varmark"
            values = []
            for x, highlight, underline in cells(data, name, key):
                s = format_cost(x)
                value = s.replace(",",r"\,")
                if highlight:
                    value = r"\best{" + value + "}"
                if underline:
                    value = r"\underline{" + value + "}"
                values.append(value)
            lines.append(" & ".join([label,size,*values]) + r" \\")
        lines.append(r"\bottomrule[0.7pt]\end{tabular*}\par")
    lines.append(r"""\clearpage
\ifnum\value{page}>2\relax\PackageError{paper-tables}{Tables exceed one page}{Reduce row spacing}\fi
\end{document}""")
    (ROOT/"paper_tables.tex").write_text("\n".join(lines) + "\n")


def share_tables(data):
    """Render the two tables locally, with no publishing side effects."""
    rows = data["benchmarks"]
    lines = ["# Quantum circuit costs per attempt", "",
             "[Silq vs Qrisp](#silq-vs-qrisp) · [Silq vs CUDA-Q](#silq-vs-cuda-q)", "",
             "**Bold** marks a lower cost. Underlining marks the side that ties or wins on every metric and wins on at least one. † marks differences in circuit "
             "construction, success probability or output recovery. For a three-way comparison "
             "of the same logical circuit, use rows without † in both tables.", "",
             "Expected T-depth averages over ideal measurement outcomes. Adaptive depth and T-count "
             "are upper bounds. Classical latency is assumed to be zero.", ""]
    if any("previous_silq" in v for v in data["verification"].values()):
        lines.extend(["An asterisk marks Silq costs that varied on recompilation. "
                      f"The last of {pass_count(data)} runs is shown. Both forms of emphasis require the advantage to hold in every run.", ""])
    for key, title in SYSTEMS.items():
        lines.extend([f"## Silq vs {title}", "", "<table>", "<thead>",
                      '<tr><th rowspan="2">Algorithm and input size</th><th colspan="4">Silq</th>'
                      f'<th colspan="4">{title}</th></tr>',
                      "<tr>" + "".join(f"<th>{escape(m)}</th>" for m in data["metrics"] * 2)
                      + "</tr>", "</thead>", "<tbody>"])
        for name, label in LABELS.items():
            if key not in rows[name]:
                continue
            label = escape(label.replace("$T_3$", "T₃"))
            if name in data["task_only"][key]:
                label += " †"
            if "previous_silq" in data["verification"][name]:
                label += " *"
            rendered = []
            for x, highlight, underline in cells(data, name, key):
                value = format_cost(x)
                if highlight:
                    value = f"<strong>{value}</strong>"
                if underline:
                    value = f"<ins>{value}</ins>"
                rendered.append(f'<td align="right">{value}</td>')
            lines.append(f"<tr><td>{label}</td>" + "".join(rendered) + "</tr>")
        lines.extend(["</tbody>", "</table>", ""])
    lines.extend(["## Run settings", "",
                  " · ".join(f"{k} `{v[:8]}`" for k, v in data["versions"].items()), "",
                  "HQIR-RS `" + " ".join(data["flags"]) + "` · synthesis ε = 10⁻⁶", "",
                  "Qrisp receives extra workspace up to Silq’s width when its base circuit is narrower. "
                  "The Fourier loader uses Silq `-O2`. Other Silq cases use `-O3`.", ""])
    (ROOT / "benchmarks.md").write_text("\n".join(lines), encoding="utf-8")


def report(data):
    rows = data["benchmarks"]
    common = [r for name,r in rows.items() if name not in QRISP_ONLY | set.union(*DIFFERENT.values())]
    t_wins = {k: sum(r["silq"][3] < r[k][3] for r in common) for k in SYSTEMS}
    lines = ["# Larger quantum circuits", "",
             f"Across {len(common)} shared cases without a dagger, Silq has lower expected T-depth "
             f"on **{t_wins['cudaq']} against CUDA-Q** and **{t_wins['qrisp']} against Qrisp**. "
             "Daggered rows are task comparisons. See the [implementation audit](audit.md) for the alternatives tested.", "",
             "Each metric column counts **Silq wins / ties / partner wins**. "
             "A row win requires at least one lower cost and no higher cost.", "",
             "| Partner | Cases | Width | Depth | T-count | Expected T-depth | Silq wins | Tied | Mixed | Partner wins |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]

    varied = [LABELS[n] for n, check in data["verification"].items() if "previous_silq" in check]
    if varied:
        lines[4:4] = ["Counts use the latest complete pass. Silq costs varied for "
                      + ", ".join(varied) + ". The tables highlight only advantages that persisted in every pass.", ""]
    for k, title in SYSTEMS.items():
        subsets = [("common subset", QRISP_ONLY | set.union(*DIFFERENT.values()))]
        if any(k in r and n not in DIFFERENT[k] and n in subsets[0][1] for n, r in rows.items()):
            subsets.insert(0, ("matched pairs", DIFFERENT[k]))
        for tag, excluded in subsets:
            pairs = {n: (r["silq"], r[k]) for n, r in rows.items() if k in r and n not in excluded}
            counts = []
            for i in range(4):
                tally = Counter((x[i] > y[i]) - (x[i] < y[i]) for x, y in pairs.values())
                counts.append(" / ".join(str(tally[z]) for z in (-1, 0, 1)))
            groups = [[], [], [], []]
            for name, (x, y) in pairs.items():
                group = 0 if dominates(x, y) else 1 if x == y else 3 if dominates(y, x) else 2
                groups[group].append(LABELS[name])
            lines.append("| " + " | ".join([title + " (" + tag + ")", str(len(pairs)), *counts,
                                           *(str(len(g)) for g in groups)]) + " |")
    lines.extend(["", "The common subset contains only cases available in all three systems "
                  "with no dagger in either table. Counts give each instance equal weight. "
                  "A one-layer win counts equally with a large reduction.", "",
                  "## What changes at larger sizes", ""])
    baseline = json.loads((ROOT/"baseline/results.json").read_text())["benchmarks"]
    for key,old in [("qft","qft10"),("chain","trotter"),("addition","qq_adder")]:
        small,large=baseline[old],rows[key]
        a,b=large["silq"],large["qrisp"]
        if key=="qft":
            lines.append(f"- **Fourier transform.** Going from 10 to 14 qubits raises Silq's expected T-depth "
                         f"from {small['silq'][3]} to {a[3]:g}. Qrisp goes from {small['qrisp'][3]} to {b[3]:g}. "
                         f"At 14 qubits Silq uses {100*(1-a[2]/b[2]):.0f}% fewer T gates but has "
                         f"{a[3]/b[3]:.2f} times the T-depth.")
        if key=="chain":
            lines.append(f"- **Spin chain.** At two sites Silq and Qrisp had T-depths of "
                         f"{small['silq'][3]} and {small['qrisp'][3]}. At 12 sites they are {a[3]:g} and {b[3]:g}. "
                         "All three implementations now schedule even and odd ZZ bonds in separate groups. "
                         "The order of noncommuting groups and the two symmetric steps stay fixed.")
        if key=="addition":
            lines.append(f"- **Addition.** Silq's width goes from {small['silq'][0]} to {a[0]}. "
                         f"CUDA-Q's from {small['cudaq'][0]} to {large['cudaq'][0]}. "
                         f"Silq's 12-bit circuit needs {a[2]} T gates against {b[2]} and {large['cudaq'][2]}.")
    prep = rows["prepare"]
    lines.append("- **LCU PREPARE.** Silq and Qrisp reproduce the CUDA-Q PauliLCU tree for 128 terms. "
                 "All three use the same 127 rotations, including their angles and control patterns. "
                 f"Expected T-depth is {prep['silq'][3]:g} for Silq, {prep['qrisp'][3]:g} for Qrisp "
                 f"and {prep['cudaq'][3]:g} for CUDA-Q. This row measures compilation of a shared circuit. "
                 "For four to six controls the Qrisp implementation groups controls on scratch qubits. "
                 "See the [controlled rotation implementations](matched_prepare.py).")
    lines.extend(["", "The baseline used earlier tool revisions and smaller problems. These changes combine "
                  "input size, circuit construction and compiler effects. They do not isolate compiler regressions.",
                  "", "For HHL, Silq and Qrisp repeat the evolution inside each controlled power and apply all 32 controlled reciprocal rotations. "
                  "The [audit](audit.md) reports a faster Qrisp alternative that combines repeated rotations."])

    lines.extend(["", "## Individual results", "",
                  "Values are width / depth / T-count / expected T-depth. † marks task-level comparisons. "
                  "See the [recorded output checks](results.json) and [implementation audit](audit.md).", "",
                  "| Algorithm | Silq | Qrisp | CUDA-Q | Silq vs. Qrisp | Silq vs. CUDA-Q |", "|---|---:|---:|---:|---|---|"])
    for n, r in rows.items():
        values = []
        for k in ("silq", "qrisp", "cudaq"):
            value = " / ".join(f"{x:g}" for x in r[k]) if k in r else "—"
            values.append(value + (" †" if n in DIFFERENT.get(k, ()) else ""))
        for k in SYSTEMS:
            if k not in r:
                values.append("—")
                continue
            a, b = r["silq"], r[k]
            outcome = "Win" if dominates(a,b) else "Loss" if dominates(b,a) else "Tie" if a == b else "Mixed"
            values.append("Task only †" if n in DIFFERENT[k] else outcome)
        lines.append("| " + " | ".join([LABELS[n], *values]) + " |")
    (ROOT/"analysis.md").write_text("\n".join(lines) + "\n")


def compile_tables(*, publishing):
    """Build in isolation so a failed compilation cannot publish an old file."""
    source = ROOT / "paper_tables.tex"
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        work = Path(tmp)
        (work / source.name).write_bytes(source.read_bytes())
        command = [
            "pdflatex", "-no-shell-escape", "-interaction=nonstopmode",
            "-halt-on-error", "-file-line-error", source.name,
        ]
        subprocess.run(command, cwd=work, check=True)
        log = source.with_suffix(".log").name
        if "Rerun to get cross-references right" in (work / log).read_text(errors="replace"):
            subprocess.run(command, cwd=work, check=True)
        pdf = work / "paper_tables.pdf"
        if publishing or shutil.which("pdftotext"):
            content = subprocess.check_output(["pdftotext", str(pdf), "-"], text=True)
            if content.count("\f") != 1 or not all(s in content for s in ("Silq", "Qrisp", "CUDA-Q")):
                raise ValueError("Expected both comparison tables on one page")
        pdf.replace(ROOT / pdf.name)
    print(f"Compiled {ROOT / pdf.name}")


def publish_tables(publisher):
    """Compile the local TeX before sending the PDF to the configured publisher."""
    compile_tables(publishing=True)
    subprocess.run(["node", str(publisher)], cwd=ROOT, check=True)


def record_repeats(*runs):
    """Report the latest pass and retain all prior measurements for variable rows."""
    *prior, latest = runs
    if not prior:
        raise ValueError("At least two complete runs are required")
    for key in ("versions", "flags", "epsilon"):
        if any(run[key] != latest[key] for run in prior):
            raise ValueError(f"Cannot compare runs with different {key}")
    changes = {}
    for name, row in latest["benchmarks"].items():
        before = [run["benchmarks"][name] for run in prior]
        if any(old[k] != row[k] for old in before for k in row if k != "silq"):
            raise ValueError(f"Partner cost changed in {name}. Review runs before publishing.")
        if any(old["silq"] != row["silq"] for old in before):
            changes[name] = [old["silq"] for old in before]
    for name in LABELS:
        path = CACHE / f"{name}.json"
        payload = json.loads(path.read_text())
        if payload["metrics"] != latest["benchmarks"][name]:
            raise ValueError(f"Cached result changed for {name}")
        if name in changes:
            payload["previous_silq"] = changes[name][-1]
            payload["earlier_silq"] = changes[name][:-1]
        elif "previous_silq" in payload:
            payload.pop("previous_silq")
            payload.pop("earlier_silq", None)
        else:
            continue
        path.write_text(json.dumps(payload, indent=2))


def run_case(name):
    print(f"Running {name}", flush=True)
    for script in ("wide_cases.py", "wide_depth.py"):
        subprocess.run([sys.executable, "-B", script, name], cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Put silq, hqir and qasmviz on PATH. For local testing, run python run_comparison.py --no-publish.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--repeat", action="store_true", help="Run twice and mark changes in Silq costs")
    mode.add_argument("--combine", action="store_true", help="Combine checked cases from .wide_cache")
    mode.add_argument("--render-only", action="store_true", help="Use saved results without running compilers")
    parser.add_argument("--no-publish", action="store_true", help="Compile the PDF locally without uploading it")
    parser.add_argument("--jobs", type=int, default=1, help="Concurrent cases per pass (default 1)")
    args = parser.parse_args()
    if not shutil.which("pdflatex"):
        parser.error("Install pdfLaTeX and put pdflatex on PATH to compile paper_tables.pdf.")
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if not (args.combine or args.render_only):
        for iteration in range(2 if args.repeat else 1):
            with ThreadPoolExecutor(max_workers=args.jobs) as pool:
                list(pool.map(run_case, LABELS))
            if args.repeat:
                if iteration == 0:
                    first = combine()
                else:
                    record_repeats(first, combine())
    if args.render_only:
        data = json.loads((ROOT/"results.json").read_text())
    else:
        data = combine()
        (ROOT/"results.json").write_text(json.dumps(data, indent=2) + "\n")
    latex(data)
    report(data)
    share_tables(data)
    config = ROOT / ".publish-benchmarks"
    publishing = config.is_file() and not args.render_only and not args.no_publish
    if publishing:
        publish_tables(config.read_text().strip())
    else:
        compile_tables(publishing=False)


if __name__ == "__main__":
    main()
