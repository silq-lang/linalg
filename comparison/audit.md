# Benchmark implementation audit

The [tables](paper_tables.tex) report **31 Silq–Qrisp pairs and 25 Silq–CUDA-Q pairs**.
Of the 25 three-way cases, **17** use the same logical construction on all
three systems. A dagger marks the other comparisons wherever the procedure,
success probability or output recovery differs. The [README](README.md)
lists the exceptions. The [analysis](analysis.md) separates the results.

## 21 December 2026 rerun

Three runs used the same pinned tools, benchmark inputs and HQIR-RS flags.
All 31 cases passed the checks on their specified inputs. Of the 87 sets of
four metrics, 83 repeated exactly. The tables show run 3 throughout and mark
the four variable Silq rows with an asterisk. Qrisp and CUDA-Q costs repeated
exactly. Each tuple is width / depth / T-count / expected T-depth.

| Silq circuit | Run 1 | Run 2 | Run 3 |
|---|---:|---:|---:|
| Tridiagonal encoding | 10 / 3019 / 1696 / 995 | 10 / 3136 / 1761 / 1029.5 | 10 / 3114 / 1742 / 1018 |
| TFIM encoding | 13 / 3033 / 1719 / 978 | 13 / 3037 / 1719 / 978 | 13 / 3033 / 1719 / 978 |
| TFIM Chebyshev | 12 / 7857 / 3813 / 2652 | 12 / 7943 / 3855 / 2674 | 12 / 7857 / 3813 / 2652 |
| TFIM simulation | 10 / 74730 / 36790 / 25422.5 | 10 / 74408 / 36622 / 25334.5 | 10 / 73998 / 36498 / 25205.5 |

Qrisp’s tridiagonal expected T-depth was 998 throughout. Its ranking against
Silq changed, so neither entry is highlighted. The [analysis](analysis.md)
uses run 3 for totals and excludes daggered pairs from the rankings.

In a separate diagnostic on the four variable cases, five compilations of
one fixed intermediate representation per case yielded five different
OpenQASM circuits each. Disabling only `merge_phases` yielded one consistent
circuit per case. HQIR-RS processes competing phase merges in hash-map order,
which can change the number of controls and cleanup operations. All three
benchmark runs kept the pass enabled. Three runs cannot establish the full
range of possible costs.

### Checks and changes to the measurement procedure

- The shared Python conversion now treats equivalent multi-controlled
  phase expressions consistently and handles signed Pauli controls.
  For the nine-control CUDA-Q phase this trades one extra qubit for
  a reduction from 279 to 109 T gates. All ancillas count. The gate tests
  check matrix columns, phases and scratch cleanup on small gates. The
  compilers and the benchmark Silq algorithms were unchanged.
- Register addition and subtraction now use the common Clifford+T synthesis
  for all three systems. Each of their six synthesized outputs agrees with
  the independent target to within 10⁻¹⁵ per amplitude. The Silq QROAM
  scheduler now receives the same canonical control order. Its depth
  changed from 142 to 141 and T-depth from 23 to 22. All 32,768 branches
  were checked both before and after synthesis.
- Qrisp omitted one unused qubit in QFT, inverse QFT, phase estimation,
  amplitude estimation and Fourier loading. In each case only a declaration
  changed. The gate lists were identical.
- The runner checks each case against a classical target. Across ten block
  and transform cases the largest paired full-state discrepancy was below
  7.2 × 10⁻¹¹. CUDA-Q simulation and inversion use classical recovery and
  are excluded from that full-state comparison. Against the exact inverse
  the state fidelities were 0.999995 for Silq and Qrisp and 0.999984 for
  CUDA-Q. Those are approximate matches on the specified input.
- The runner checks the published numbers against the cost files and
  validates adaptive T-depths against their bounds. An error stops the
  run before publication. The measurements include common conversion and
  synthesis, so they cannot isolate a compiler change.

## Earlier implementation experiments

The following comparisons document how the circuits were selected for
the larger suite. Alternative costs below are historical. These tests
do not establish that any implementation is globally optimal.

| Benchmark | Implementation and checks |
|---|---|
| QFT and inverse QFT | Kept the 14-qubit input and output ordering. Compared CUDA-Q kernel traces with native translation. The trace was three layers shallower for QFT. For inverse QFT, native translation with restored angle precision lowered expected T-depth from 9,916 to 9,855. |
| Controlled phase | Kept all nine controls and the target. Qrisp's measured cleanup lowered T-count from 73 to 37. CUDA-Q uses the same core kernel with its full-precision trace. |
| Register addition and subtraction | Qrisp uses the Gidney adder and its inverse. Measured cleanup halved T-count to 44 in each direction. CUDA-Q's native CDKM adder uses a different carry construction. |
| Constant addition and the two comparators | Qrisp's measured cleanup lowered T-count to 800, 44 and 28, respectively. Constant addition and comparison with 6 gained 30 and 4 total layers. Silq's carry venting and the libraries' arithmetic routines differ. |
| QROAM | All three use two-word blocks of the same table. Qrisp now uses a switch and controlled swaps. Silq uses a measured cleanup. The alternatives below show the cost of changing the lookup algorithm. |
| Givens sweep and Slater determinant | Matched the adjacent-rotation decomposition in Qrisp. For Slater, a determinant-preserving change of the occupied basis reduced both partners from 35 to 25 Givens rotations. The three T-counts are 3,106. The classical target uses the original matrix. |
| Pauli evolution | Tested both Qrisp commuting-group modes. The default gave depth 510 versus 528 with the other grouping at the same T-count. Kept CUDA-Q's Trotter kernel. |
| First-order TFIM and second-order formula | Submitted disjoint even and odd ZZ bonds together to Silq and CUDA-Q. Qrisp already grouped commuting bonds. Kept the original order of the noncommuting layers. CUDA-Q's second-order T-depth fell from 2,882 to 578. |
| LCU PREPARE and SELECT | Kept the [validated 127-rotation PREPARE](README.md#qrisp-prepare). SELECT uses the same eight signed branches. Qrisp's tree switch used 426 T gates versus 15,575 for sequential selection. CUDA-Q runs PauliLCU primitives. |
| Tridiagonal, TFIM and Heisenberg block encodings | Replaced Qrisp's generic index preparation with the binary controlled-Ry tree, keeping signed SELECT and inverse preparation. The earlier circuits agreed after projection but differed on other ancilla branches. |
| TFIM Chebyshev degree 2 | Aligned the reflection order by using two forward walk steps in Silq. The former order gave the same zero-ancilla block but a different full output. Qrisp uses measured cleanup. |
| Qubitization and both QSVT cases | Matched the index preparation and walk directions. Used Qrisp's Balauca decomposition for the shared phase sequence. Three forward walks with zero phases give exact T₃ in the second case. The earlier Qrisp polynomial had a 0.99 scale. |
| TFIM QSP | Silq and Qrisp use the same 28 steps, angles and normalized input block. Qrisp uses measured cleanup. CUDA-Q uses two library circuits and classical recovery. |
| Pseudoinverse and eigenstate filter | Retained Qrisp's native LCU after checking the separable index preparations and full output states. The CUDA-Q pseudoinverse uses a different degree and scale. |
| Phase and amplitude estimation | Kept coherent QPE and the specified Grover reflections. Explicit powers gave identical Qrisp costs for standalone QPE. The CUDA-Q library phase estimator requires a walk with a different interface. |
| HHL | The table uses native Qrisp HHL with the same repeated evolution and all 32 reciprocal rotations as Silq. The largest amplitude discrepancy on the test input was below 8.4 × 10⁻¹⁵. |
| Cubic convolution and Fourier loader | Compared the normalized successful branches. Qrisp measured cleanup reduced convolution T-count from 416 to 332. It did not change the Fourier loader. The success probabilities differ for both tasks. |

## Trade-offs and alternatives

**Qrisp HHL.** Each variant used 12 qubits. The first three use the library
HHL wrapper. The last assembles the same coherent steps with Qrisp QPE
and its inverse. The commuting Hamiltonian permits multiplication of the
evolution time by the requested power. The controlled identity phase is
retained. The table uses the third row because it matches Silq's repeated
evolution. The fourth row uses `hhl_program(fold_powers=True)` in
[wide_cases.py](wide_cases.py).

| Variant | Depth | T-count | Expected T-depth |
|---|---:|---:|---:|
| Original control decomposition | 340,837 | 135,764 | 131,086 |
| Grouped reciprocal controls | 54,485 | 24,314 | 21,088 |
| Grouped controls and repeated X rotations (table) | 24,971 | 21,628 | 9,678 |
| Exact powers with QPE (alternative) | 13,581 | 8,996 | 5,290 |

**Lookup.** The paper holds the block size at two. CUDA-Q's automatic choice
uses SELECT alone for this table. Both unblocked alternatives save gates
by changing the circuit.

| Variant | Width | Depth | T-count | Expected T-depth |
|---|---:|---:|---:|---:|
| Silq QROAM, block 2 | 12 | 142 | 35 | 23 |
| Qrisp SELECT-SWAP, block 2 † | 15 | 114 | 74 | 28 |
| CUDA-Q SELECT-SWAP, block 2 † | 17 | 140 | 76 | 34 |
| CUDA-Q SELECT-SWAP, block 4 | 24 | 205 | 144 | 58 |
| Qrisp tree switch, no swap | 12 | 96 | 52 | 30 |
| CUDA-Q automatic SELECT, no swap | 10 | 98 | 49 | 28 |

**Width and depth.** Qrisp's nine-control phase used 19 qubits and 37 T
gates with the selected method. Khattar with measured cleanup used 12
qubits and 73 T gates. The Silq target was 11 qubits. As elsewhere, Qrisp's
base width can exceed that target. Its new lookup uses three more qubits
than the previous dictionary implementation. Matching the full block
increased Qrisp's expected T-depth from 675 to 925 for TFIM encoding and
from 1,317 to 1,530 for the walk, despite lower T-counts.

**Silq reruns.** The generated Silq inputs changed for the two spin formulas
and degree-two Chebyshev. Identical source also produced different costs
for tridiagonal encoding, TFIM encoding and TFIM QSP on recompilation.
The table uses the measured rerun throughout. Small differences in those
rows should be interpreted cautiously.

## Earlier verification and limitations

- [Saved results](results.json) include metrics, output checks, task flags
  and tool revisions. [Run instructions](README.md#how-to-rerun) regenerate the tables.
- Across ten block or transform cases, the largest full-state amplitude error
  for the partners checked this way was below 7.2 × 10⁻¹¹, up to global phase
  and wire order. CUDA-Q's QSP and pseudoinverse compare recovered states.
  Their fidelities are approximately 1 and 0.999997.
- All ten Qrisp circuits using mid-circuit measurements were simulated
  four more times per circuit. The largest discrepancy between these
  simulations was below 1.1 × 10⁻¹⁵. The simulations sample trajectories.
  They do not exhaust every branch or prove equality on every input.
- Checks use the specified inputs before approximate Clifford+T synthesis.
  The CUDA-Q translation path cannot specialize every library kernel.
  Where translation was unavailable or introduced ambiguity, the runner
  used the expanded trace with known parameters. The resource counts
  include the common conversion and synthesis steps.
