# Earlier small-circuit comparison

This snapshot predates the expanded benchmarks. Use the [current runner and tables](../README.md) for the larger circuits.

See the original [analysis](analysis.md) and [measurements](results.json).

## Earlier environment

Set `SILQ_COMPILER` and `HQIR_EXECUTABLE` to the Silq and HQIR-RS binaries,
and put qasmviz on PATH. The December 17 run used Python 3.12.13, Qrisp 0.9.10,
Qiskit 2.5.0, CUDA-Q 0.16.0 on qpp-cpu, and the following revisions.

| Source | Revision |
|---|---|
| Silq | `751a99f27c71046361ce42470b258d7077ef4190` |
| HQIR-RS | `aeb936d25e1eebff79ed0558353d6019f1d60c9f` |
| qasmviz | `09509ca7535dc4208c69bd62e537f9ccd22a5852` |
| [CUDA-Q Algorithms](https://github.com/NVIDIA/cudaq-algorithms/tree/87f8d0fe938439041bca6fc13691d89a11775e66) | `87f8d0fe938439041bca6fc13691d89a11775e66` |

## Interpretation

- Lower is better on each of width, depth, T-count and expected T-depth.
  Bold marks a strict win. Underlining marks a side with at least one win and
  no losses. Complete ties are unmarked. Counts describe these instances only.
- All Silq circuits use HQIR-RS with `--use-mbu --yolo --lower-mcx --flatten -R2`
  and `-O3`, except the Fourier loader, which needs `-O2`. The same signed-control
  normalization and multi-control lowering policy applies across systems.
  qasmviz uses Clifford+T with `--eps 1e-6 --opt 3`. The
  [base methodology](../QRISP_comp/README.md) details the post-export transformations.
  The reported metrics include the benchmark input preparation where supplied.
- Qrisp extra workspace is max(0, Silq width minus the Qrisp base width).
  This cannot shrink a wider base circuit. Allocated workspace counts even if
  unused. Width is the compiled circuit allocation, including temporary wires.
- For overlapping cases, CUDA-Q uses the full-precision library trace from
  cudaq_comp for QFT and the comparator. For the four-bit adder the paper uses
  QRISP_comp's exact Clifford+T path for all three, including the adaptive
  carry erasure. The alternate optimized CUDA-Q export in cudaq_comp gives
  9 / 74 / 36 / 24 versus the exact path's 9 / 77 / 42 / 28. Both lead to
  the same ranking. All T gates in the two exact static adder exports are
  represented by odd quarter-turn phase gates after merging adjacent phases.
- Depth is a conservative upper bound for adaptive circuits, with zero
  classical processing latency. Expected T-depth is the mean critical path
  counting T and T-dagger layers. It equals T-depth for static circuits and
  for adaptive circuits with the same T-depth on every branch. The QROAM
  scheduler checks every measurement string. For the Fourier loader, qasmviz
  returned bounds 952 to 954. [Density-matrix propagation](../expected_t_depth.py)
  on the same synthesized circuit merges equal clock vectors when the previous
  measurement is dead. The probabilities 1/4, 1/2, 1/4 give a mean of 953.
- Checks use amplitudes up to a global phase and wire conventions, dropping
  clean workspace or projecting the documented good subspace as appropriate.
  They test the specified input, before approximate gate synthesis. They do
  not prove equality of arbitrary unitaries or all adaptive trajectories.
  See [Qrisp suite checks](../QRISP_comp/outputs/state_verification.json),
  [CUDA-Q suite checks](../cudaq_comp/outputs/state_verification.json) and
  [additional checks](../extensions.json).

## Coverage and library use

All 23 rows with CUDA-Q partners are included in both tables. QPE, QAE, HHL,
eigenstate filtering, convolution and Fourier loading remain Qrisp-only.
The pinned CUDA-Q phase estimation primitive takes a qubitization walk.
The other five lack a matching exportable library workflow in this suite.
No substitute handwritten CUDA-Q circuit was added for them.

The tables compare implementations, including compositions of library
operations. In particular, Qrisp QAE uses QPE with a custom Grover operator.
TFIM, its Chebyshev transform, simulation, inversion and filtering use
matched encodings or custom drivers to keep the mathematical inputs aligned.
CUDA-Q controlled phase uses the core kernel API. See the
[base sources](../QRISP_comp/) and [additional Qrisp programs](../partners.py).

- The 10-qubit QFT uses the product-state family of the 5-qubit case. The
  new comparator uses CUDA-Q Algorithms' `cmp_gt_register` with reversed
  arguments and Qrisp's `uint_lt`. Both registers start in uniform
  superposition. The checker tests all 1,024 input pairs coherently.
- Givens and Slater use Qrisp's `xxyy` with the common orbital schedule
  for Slater. Second-order evolution uses Qrisp's Trotterization. PREPARE
  and SELECT use `prepare` and `q_switch`.
- Coherent lookup uses Silq QROAM, CUDA-Q select-swap and Qrisp
  `QuantumDictionary.load` with `pprm`. All must preserve the address and
  return the same non-affine data without address-dependent phases. On
  this table Qrisp's default gray synthesis returned all words correctly,
  but the coherent-state fidelity was only 0.0625. Independent Qiskit
  simulation gave fidelity 1 for pprm. Qrisp's emitted pi/8 phases are
  expensive at the chosen synthesis precision. This compares lookup
  tasks, not three implementations of the QROAM algorithm.
- Both QSVT tests use A = 0.5 ZZ − 0.3 XI + 0.2 XZ, with input normalization
  1. The original test has a complex response. Qrisp's qubitization walk
  and its inverse implement the same projector phases (0.3, −0.7, 1.1, 0.4)
  and directions (forward, inverse, forward). The second test uses Qrisp's
  native real-polynomial QSVT with T₃(x) = 4x³ − 3x. Silq and CUDA-Q use
  three forward walks with zero phases. The checker compares the projected
  amplitudes after accounting for the reported normalization against T₃(A)|00⟩.

## Daggered rows

Costs are per attempt. The analysis also reports totals excluding these rows.

| Pair | Reason |
|---|---|
| Qrisp, cubic QSVT | Qrisp returns 0.99 T₃(A), giving β = 1/0.99. Silq and CUDA-Q have β = 1. |
| Qrisp, cubic convolution | Measured success probabilities are 52.09% for Silq and 54.26% for Qrisp. |
| Qrisp, Fourier loader | Success probabilities are 100% for Silq and 35.97% for Qrisp. |
| CUDA-Q, TFIM QSP | Cosine and sine circuits followed by classical recovery. Width is the maximum, other costs are summed for sequential execution. β is 2 versus 1. |
| CUDA-Q, pseudoinverse | Degree 31 CKS versus degree 25, β approximately 2.17 versus 3.62. Recovered-state fidelity is 0.9999567. This is an approximate task match. |

For the remaining block encodings, the normalization constants and
subnormalizations are in [the base results](../QRISP_comp/outputs/results.json).
The direct tridiagonal, TFIM and Heisenberg constants are 1, 1.25 and 0.75.
The TFIM transforms use input 1.25, inversion 4/3 and filtering 2.
Filter output β is 1.01. The two-step walk and matched-phase QSVT use unit
input scaling, with no further rescaling between the implementations.
