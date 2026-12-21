# Large-circuit comparison

Read the [one-page tables](paper_tables.tex), [analysis](analysis.md) and
[implementation audit](audit.md).
[Results and output checks](results.json) include all 31 cases. The 25 shared
cases appear in the same order in both tables. The last six in the Qrisp table
have no matching CUDA-Q library workflow in this suite. The
[earlier small cases](baseline/analysis.md) are preserved separately.

## How to rerun

From the repository root on the `comparison` branch, use Python 3.12
and put `silq`, `hqir` (HQIR-RS) and `qasmviz` on PATH. Install the
combined requirements once in a virtual environment.

```sh
cd comparison
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

After rebuilding your compiler, run this from `comparison/`.

```sh
python run_comparison.py --no-publish
```

This recompiles all 31 cases, validates the test outputs and updates
[paper_tables.tex](paper_tables.tex), [results.json](results.json),
[analysis.md](analysis.md) and [benchmarks.md](benchmarks.md). The runner
overwrites generated files. Save any manual edits first. To compile the
PDF locally, run `tectonic paper_tables.tex` or use your LaTeX editor.

To use specific builds, set `SILQ_COMPILER` and `HQIR_EXECUTABLE` to
absolute executable paths. Put the desired qasmviz executable first on
PATH. The runner records checkout revisions when available. Rebuild after
changing source because the checkout alone cannot identify a stale binary.

- `--jobs 5` runs up to five cases concurrently. The default is one.
- `--repeat` runs twice and reports the second pass. It flags variable
  Silq costs and stops for review if Qrisp or CUDA-Q costs change.
- `python run_comparison.py --render-only` regenerates the tables from
  the saved results using only Python. This does not test compiler changes.

A fresh clone has no publisher configured. The `--no-publish` option
also disables publication on a machine with a local publisher.

### Versions used for the saved tables

The [version manifest](results.json) includes the complete revisions.

| Tool | Revision or version |
|---|---|
| Silq | b2e6cfa |
| HQIR-RS | aeb936d |
| qasmviz | 311866b |
| Qrisp | 0.9.10 |
| CUDA-Q | 0.16.0, qpp-cpu |
| [CUDA-Q Algorithms](https://github.com/NVIDIA/cudaq-algorithms/tree/87f8d0fe938439041bca6fc13691d89a11775e66) | 87f8d0fe |
| Python / Qiskit | 3.12.13 / 2.5.0 |

[Case generation](wide_cases.py), [Hamiltonians and state preparation](wide_models.py)
and [adaptive depth](wide_depth.py) reuse the underlying programs in
QRISP_comp and cudaq_comp. Compiled inputs, OpenQASM and per-case costs
are in `.wide_cache` after a run. The old subdirectory tables describe smaller
circuits. The consolidated results are the source for the paper.

To refresh one case, substitute its identifier from results.json for `tfim`.

```sh
python wide_cases.py tfim
python wide_depth.py tfim
python run_comparison.py --combine --no-publish
```

## Reading the numbers

Each row reports one attempt, including input preparation. Lower is better.
Bold marks the lower cost per metric, including rows marked †. Underlining marks all four costs of a side that ties or wins on every metric and wins on at least one. For repeated
runs, the advantage must hold in every pass. Asterisks identify Silq rows
that varied between passes. Each row shows a single set of measurements.
A dagger marks a comparison of the same task with different circuit
procedures, success probabilities or recovery steps. Of the 25 three-way
benchmarks, 17 have no dagger on either side. These share a logical
construction. The compilers can choose different primitive gates and scratch
qubits. The other six rows in the Qrisp table have no CUDA-Q partner.

- All Silq exports use HQIR-RS with `--use-mbu --yolo --lower-mcx --flatten -R2`
  and `-O3`, except the Fourier loader at `-O2`. Qrisp gets extra workspace
  equal to the nonnegative gap between Silq's width and the Qrisp base width.
  An already wider Qrisp circuit keeps its base width. If removing unused
  workspace declarations makes the two exports identical, the runner takes
  the zero-workspace export. All qubits allocated in the selected circuit
  count toward width, including those introduced by common lowering.
- Qrisp uses `compile_mcm=True` on controlled phase, register addition and
  subtraction, constant addition, both comparisons, degree-two Chebyshev,
  shared-phase QSVT, TFIM QSP and cubic convolution. These ten cases benefit
  from measurement-based cleanup in T-count and T-depth. See `MCM` in
  [wide_cases.py](wide_cases.py). Some pay for that reduction in total depth.
- The common conversion normalizes signed controls and lowers remaining
  multi-control operations before qasmviz Clifford+T synthesis with
  `--opt 3 --eps 1e-6`. Register addition and subtraction pass through that
  same synthesis. Their 4,096-term state is checked again after synthesis
  in each framework. The constant-adder exporter expands
  HQIR's local carry helper with fresh classical bits and preserves its gates.
  Lookup uses the adaptive circuit scheduler for Silq. CUDA-Q library kernels
  use official translation or the expanded trace. PREPARE consumes the library
  angles in order to disambiguate rounded trace labels. For the translated
  inverse QFT, printed numeric Ry and Rz parameters are matched to the known
  input angles and signed half angles. Ambiguous matches stop the run.
- Adaptive depth and T-count use conservative upper bounds when they vary.
  Classical processing latency is zero. Expected T-depth counts sequential
  T and T-dagger layers. For fixed-depth circuits it is ordinary T-depth.
  For variable-depth circuits a decision diagram propagates qubit and
  measurement dependencies on the synthesized circuit. It assumes ideal
  measurement-based uncomputation with independent fair X-basis outcomes.
  Repeated reads reuse the same bit. Means are exact under that model.
  No hardware noise, synthesis-induced branch bias or postselection retries
  are included. All 32,768 branches in the lookup scheduler have T-depth 22 in this run.
- Numerical checks compare amplitudes up to global phase, documented wire order
  and clean qubits. For block encodings and their transforms, the runner
  first compares the complete signal and system state, including branches
  outside the zero-ancilla subspace. It also checks the projected state and
  branch norm. CUDA-Q QSP and pseudoinversion use recovered vectors instead.
  The size of each discrepancy is recorded in [results.json](results.json)
  under `verification`. Every case has a classical reference on its specified
  input. The block and transform checks include branch norms and fidelity
  with that reference. The Silq lookup also checks 16 source simulations
  and all 32,768 measurement paths in each of the HQIR and synthesized
  circuits. [Gate tests](QRISP_comp/test_common_lowering.py) cover signed
  controls, phases and ancilla cleanup. Most output checks precede approximate
  synthesis and cover only the benchmark inputs. Other adaptive circuits
  sample trajectories.
- Qrisp's native HHL and the Silq implementation both repeat the evolution
  for each controlled power and apply all 32 reciprocal rotations. The
  [audit](audit.md) also reports the cost of combining repeated rotations
  with Qrisp QPE. Fresh HQIR exports can vary in gate order and costs
  even for identical input source. Small differences merit caution.

## Scope and library coverage

The new three-way cases are **inverse QFT, register subtraction and constant
addition**. CUDA-Q uses `iqft`, `subtract_register` and `add_constant`. Qrisp
uses inverse QFT, inverse Gidney addition and Gidney constant addition. Silq
uses its inverse QFT, `subst_nocarry` and `cq_adder_zero`. The previous two
QFT sizes become one 14-qubit case. The constant addition target is a
nonuniform product state so the shift is observable. Register addition and
subtraction test a uniform addend and target 2. Comparison tests all inputs
in superposition. Givens is now a sweep of 11 adjacent rotations, and Slater
prepares 5 electrons in 10 orbitals. All three use 25 rotations. A
determinant-preserving change of occupied basis makes the CUDA-Q library
generate the same rotation schedule as Silq. Qrisp uses the adjacent
Givens decomposition from Silq. The output is checked against minors of
the original matrix.

The 12-spin first-order TFIM uses 14 steps at time π/4. The second-order
chain uses two steps at time 1, with nearest-neighbor ZZ and alternating
X and Y fields. Both use the Qrisp and CUDA-Q Trotterization APIs.
Commuting ZZ bonds are grouped by even and odd starting site. The order
of noncommuting layers stays fixed.

All three lookup programs load the same eight four-bit words using a
two-word SELECT-SWAP block. Qrisp uses `q_switch` to write two words and
routes one with controlled swaps. CUDA-Q uses `QROM(variant="select_swap",
block_size=2)`. Both reverse their load after copying. Silq uses measured
QROAM cleanup. The [audit](audit.md) also lists the cheaper unblocked
lookups, which implement a different circuit.

Qrisp programs include compositions of library routines. The matched-phase
QSVT uses a qubitization walk, its inverse and the four common phases
(0.3, −0.7, 1.1, 0.4). The exact T₃ row uses three forward walks with zero
phases. Qrisp applies its qubitization primitive three times. This keeps
the output scale at 1 across all three systems. The stable case identifier
`native` refers to that row. Both QSVT rows use the same six-qubit, eight-term
encoding. QSP, inversion and filtering use fixed phase sequences for
Silq and Qrisp. CUDA-Q uses
NVIDIA's example workflows for QSP and inversion. Controlled phase uses
the CUDA-Q core kernel API.

QPE uses nine phase bits for π/7. QAE uses eight bits. HHL uses five phase
bits and a 16 by 16 matrix 0.75 I − 0.0625 Σ Xⱼ on four qubits. The filter,
convolution and Fourier loader complete the Qrisp-only set. CUDA-Q's
phase-estimation routine expects a qubitization walk. The other five have
no matching exportable, author-provided workflow identified in the pinned
library. Handwritten substitutes would change the scope of the comparison.

### Qrisp PREPARE

The standalone 128-term **LCU PREPARE** row uses the same logical circuit in
all three systems. CUDA-Q runs `PauliLCU.prepare_kernel()`. [The shared
generator](matched_prepare.py) emits its MSB-first controlled Ry tree in
plain Silq and Qrisp, including the X gates for zero controls. Within the
larger block encodings, [wide_models.py](wide_models.py) also uses the
binary rotation tree. The two separable spectral cases retain Qrisp's
`BlockEncoding.from_lcu` after checking equivalence. The 127 standalone angles are
checked against subtree weights for coefficients 1 through 128. The CUDA-Q
trace must match every rotation and control pattern after cancelling redundant
X pairs. All three outputs are checked against amplitudes √((i+1)/8256)
in the same wire order before Clifford+T synthesis.

The original Qrisp `control` export contained 4,929 phase gates at ±π/16
and 4,032 at ±π/32. Synthesizing those rotations drove the T-count to
410,291. The revised row uses an explicit Qrisp decomposition of each
controlled Ry. One to three controls use `control`. For four or five
controls, a flag stores the conjunction of the first two or three bits.
For six, two flags each store a three-bit conjunction. A pair of Toffolis
and opposite half-angle rotations implement the doubly controlled Ry.
The inverse computations clean the flags. No angles or branches are omitted.

| Qrisp strategy at width 9 | Depth | T-count | Expected T-depth |
|---|---:|---:|---:|
| Grouped controls (`split`, table) | 41,632 | 18,528 | 15,741 |
| Single flag (`flag`, Khattar MCX) | 40,150 | 23,522 | 15,522 |
| Grouped controls with mid-circuit measurements | 41,703 | 18,510 | 15,783 |

The table uses the lower T-count of the two verified unitary groupings.
The single flag reduces depth. Enabling Qrisp's optional mid-circuit measurements saves 18 T gates
and increases both depths for the grouped version. The default `control`
implementation matched the final state but failed an isolated six-control
test with a nonzero target input. The check compares each basis column
at angle 0.713, including relative phases and scratch cleanup, for one
through six controls. It checks the unitary version of each decomposition.
The separate measurement run checks the prepared state on a simulated
trajectory. These tests do not establish a global optimum. Qrisp's general
state preparation (8,059 T gates) uses a different circuit.

Reproduce these alternatives without changing the main results.

```sh
python matched_prepare.py split
python matched_prepare.py flag
python matched_prepare.py split --mcm
```

## Normalization and limits

The direct LCU normalization constants are 1.5 for the tridiagonal,
5 for TFIM and 3.75 for Heisenberg. The TFIM Chebyshev transform has input
normalization 4.25. The standalone walk and both QSVT cases have input
normalization 1. The four-spin TFIM QSP coefficients are rescaled uniformly
to preserve α = 1.25 and the original αt at t = π/4.

The 256-dimensional pseudoinverse uses I − X⊗⁸/3. Filtering uses I + 0.35 X⊗⁸
at eigenvalue 0.65. These operators act on all eight qubits but still have
only two eigenvalues. Their input normalization constants are 4/3 and 2.
The filter's output scale is 1.01. These rows test wider Pauli operations.
They do not establish performance for generic dense matrices.

| Daggered comparison | Why the reported cost requires care |
|---|---|
| CUDA-Q, register addition and subtraction | CDKM ripple carry uses a different carry and cleanup circuit from Silq's temporary ANDs. |
| Both, constant addition | Silq uses carry venting. Qrisp uses a Gidney constant adder and CUDA-Q uses its constant-adder primitive. |
| Both, comparisons | Silq compiles the predicate. The library implementations use their own carry circuits. |
| Both, lookup | SELECT-SWAP shares the block size and table. Silq measures scratch qubits while the partners reverse the load. |
| Qrisp, cubic convolution | Success is 50.69% for Silq and 52.80% for Qrisp. |
| Qrisp, Fourier loader | Success is 100% for Silq and 35.97% for Qrisp. |
| CUDA-Q, TFIM QSP | Cosine and sine circuits plus classical recovery, β = 2 versus 1. Width takes the maximum. Sequential depths and counts are summed. |
| CUDA-Q, pseudoinverse | Degree-31 CKS versus degree 25. Effective β on the test input is 2.188 versus 3.616. Recovered-state fidelity is about 0.999997. |

For the inverse, effective β is the norm of the exact inverse applied to
the test input divided by the observed output norm before normalization.
CUDA-Q's nominal polynomial scale of about 2.17 differs slightly from
this input-specific value. For the two CUDA-Q recovery workflows, the simulator replays the expanded
gates with absolute phase preserved. Their classical postprocessing costs
are excluded. Recovered vector norms are not single-circuit probabilities.
