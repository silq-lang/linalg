# Larger quantum circuits

Across 17 shared cases without a dagger, Silq has lower expected T-depth on **14 against CUDA-Q** and **2 against Qrisp**. Daggered rows are task comparisons. See the [implementation audit](audit.md) for the alternatives tested.

Counts use the latest complete pass. Silq costs varied for Tridiagonal encoding (16 by 16), TFIM encoding (7 spins), TFIM Chebyshev (6 spins, degree 2), TFIM simulation (4 spins, degree 28). The tables highlight only advantages that persisted in every pass.

Each metric column counts **Silq wins / ties / partner wins**. A row win requires at least one lower cost and no higher cost.

| Partner | Cases | Width | Depth | T-count | Expected T-depth | Silq wins | Tied | Mixed | Partner wins |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Qrisp (matched pairs) | 25 | 11 / 10 / 4 | 7 / 2 / 16 | 9 / 4 / 12 | 6 / 4 / 15 | 4 | 2 | 15 | 4 |
| Qrisp (common subset) | 17 | 6 / 9 / 2 | 2 / 2 / 13 | 3 / 4 / 10 | 2 / 4 / 11 | 2 | 2 | 9 | 4 |
| CUDA-Q (common subset) | 17 | 2 / 10 / 5 | 14 / 1 / 2 | 13 / 4 / 0 | 14 / 2 / 1 | 9 | 1 | 7 | 0 |

The common subset contains only cases available in all three systems with no dagger in either table. Counts give each instance equal weight. A one-layer win counts equally with a large reduction.

## What changes at larger sizes

- **Fourier transform.** Going from 10 to 14 qubits raises Silq's expected T-depth from 2073 to 4592. Qrisp goes from 1127 to 1625. At 14 qubits Silq uses 21% fewer T gates but has 2.83 times the T-depth.
- **Spin chain.** At two sites Silq and Qrisp had T-depths of 188 and 194. At 12 sites they are 450 and 578. All three implementations now schedule even and odd ZZ bonds in separate groups. The order of noncommuting groups and the two symmetric steps stay fixed.
- **Addition.** Silq's width goes from 8 to 32. CUDA-Q's from 9 to 25. Silq's 12-bit circuit needs 36 T gates against 44 and 132.
- **LCU PREPARE.** Silq and Qrisp reproduce the CUDA-Q PauliLCU tree for 128 terms. All three use the same 127 rotations, including their angles and control patterns. Expected T-depth is 15732 for Silq, 15741 for Qrisp and 15460 for CUDA-Q. This row measures compilation of a shared circuit. For four to six controls the Qrisp implementation groups controls on scratch qubits. See the [Qrisp alternatives](README.md#qrisp-prepare) for the depth versus T-count trade-off.

The baseline used earlier tool revisions and smaller problems. These changes combine input size, circuit construction and compiler effects. They do not isolate compiler regressions.

For HHL, Silq and Qrisp repeat the evolution inside each controlled power and apply all 32 controlled reciprocal rotations. The [audit](audit.md) reports a faster Qrisp alternative that combines repeated rotations.

## Individual results

Values are width / depth / T-count / expected T-depth. † marks task-level comparisons. Read the [comparison conditions](README.md) for normalization, input definitions and checks.

| Algorithm | Silq | Qrisp | CUDA-Q | Silq vs. Qrisp | Silq vs. CUDA-Q |
|---|---:|---:|---:|---|---|
| QFT (14 qubits) | 15 / 12223 / 6296 / 4592 | 14 / 4198 / 7950 / 1625 | 14 / 25258 / 11364 / 9845 | Mixed | Mixed |
| Inverse QFT (14 qubits) | 15 / 12671 / 6236 / 4533 | 14 / 4288 / 7974 / 1633 | 14 / 25302 / 12091 / 9855 | Mixed | Mixed |
| Controlled phase (9 controls) | 11 / 176 / 99 / 53 | 19 / 59 / 37 / 6 | 19 / 166 / 109 / 65 | Mixed | Mixed |
| Register addition (12 bits) | 32 / 131 / 36 / 36 | 34 / 197 / 44 / 12 | 25 / 277 / 132 / 100 † | Mixed | Task only † |
| Register subtraction (12 bits) | 33 / 152 / 40 / 40 | 34 / 205 / 44 / 12 | 25 / 277 / 132 / 90 † | Mixed | Task only † |
| Constant addition (12 bits) | 17 / 895 / 900 / 200 | 23 / 404 / 800 / 73 † | 25 / 420 / 892 / 148 † | Task only † | Task only † |
| Compare with 6 (12 bits) | 22 / 155 / 70 / 33 | 25 / 200 / 44 / 12 † | 26 / 270 / 139 / 92 † | Task only † | Task only † |
| Compare two 7-bit registers | 21 / 225 / 109 / 47 | 24 / 123 / 28 / 8 † | 16 / 163 / 79 / 52 † | Task only † | Task only † |
| QROAM (8 four-bit words, block 2) | 12 / 141 / 35 / 22 | 15 / 114 / 74 / 28 † | 17 / 140 / 76 / 34 † | Task only † | Task only † |
| Givens sweep (12 orbitals) | 12 / 1793 / 1364 / 682 | 12 / 1794 / 1364 / 682 | 12 / 3448 / 1364 / 1364 | Win | Win |
| Slater determinant (5 of 10) | 10 / 1497 / 3106 / 568 | 10 / 1497 / 3106 / 568 | 10 / 2972 / 3106 / 1136 | Tie | Win |
| Pauli evolution (12 qubits) | 12 / 511 / 870 / 185 | 12 / 510 / 870 / 185 | 12 / 513 / 870 / 185 | Loss | Win |
| TFIM, first order (12 spins) | 12 / 7196 / 20699 / 2682 | 12 / 7196 / 20699 / 2682 | 12 / 7196 / 20699 / 2682 | Tie | Tie |
| Second-order formula (12 spins) | 12 / 1161 / 3252 / 450 | 12 / 1489 / 4020 / 578 | 12 / 1489 / 3956 / 578 | Win | Win |
| LCU PREPARE (128 terms, shared tree) | 9 / 41753 / 21216 / 15732 | 9 / 41632 / 18528 / 15741 | 12 / 39973 / 21850 / 15460 | Mixed | Mixed |
| LCU SELECT (8 terms, 6 qubits) | 10 / 571 / 548 / 167 | 12 / 263 / 426 / 87 | 10 / 688 / 723 / 263 | Mixed | Win |
| Tridiagonal encoding (16 by 16) | 10 / 3114 / 1742 / 1018 | 12 / 2720 / 1581 / 998 | 10 / 5651 / 3527 / 2154 | Mixed | Win |
| TFIM encoding (7 spins) | 13 / 3033 / 1719 / 978 | 15 / 2462 / 1563 / 925 | 13 / 3607 / 2324 / 1389 | Mixed | Win |
| Heisenberg encoding (6 spins) | 12 / 3294 / 1812 / 1055.5 | 14 / 2398 / 1440 / 893 | 12 / 4158 / 2635 / 1596 | Mixed | Win |
| TFIM Chebyshev (6 spins, degree 2) | 12 / 7857 / 3813 / 2652 | 14 / 6465 / 3290 / 2430 | 12 / 13197 / 7390 / 5004 | Mixed | Win |
| Qubitization (6 qubits, 2 steps) | 12 / 4913 / 2405 / 1734 | 12 / 4178 / 1854 / 1530 | 10 / 7405 / 4046 / 2745 | Loss | Mixed |
| QSVT (6 qubits, shared phases) | 12 / 7666 / 3391 / 2729 | 12 / 6587 / 2943 / 2402 | 11 / 8798 / 5073 / 3279 | Loss | Mixed |
| QSVT (6 qubits, exact Chebyshev $T_3$) | 12 / 7514 / 3780 / 2640 | 12 / 6369 / 2843 / 2331 | 10 / 7929 / 4397 / 2946 | Loss | Mixed |
| TFIM simulation (4 spins, degree 28) | 10 / 73998 / 36498 / 25205.5 | 11 / 75473 / 35766 / 28207 | 9 / 147455 / 79424 / 54686 † | Mixed | Task only † |
| Pseudoinverse (8 qubits, 2 eigenvalues) | 11 / 22672 / 10078 / 7687 | 13 / 29209 / 13703 / 11416 | 9 / 14379 / 5298 / 5298 † | Win | Task only † |
| Phase estimation (9 phase bits) | 11 / 5739 / 2179 / 2049 | 10 / 5399 / 4289 / 2051 | — | Mixed | — |
| Amplitude estimation (8 phase bits) | 10 / 5400 / 2327 / 1999 | 9 / 4414 / 2999 / 1696 | — | Mixed | — |
| Eigenstate filter (8 qubits, 2 eigenvalues) | 11 / 20981 / 9550 / 6067 | 13 / 11941 / 5556 / 4168 | — | Mixed | — |
| HHL (16 by 16, 5 phase bits) | 12 / 13732 / 6456 / 5079 | 12 / 24971 / 21628 / 9678 | — | Win | — |
| Cubic convolution (8 qubits) | 9 / 754 / 288 / 270 | 16 / 1014 / 332 / 269 † | — | Task only † | — |
| Fourier loader (256 samples) | 10 / 4478 / 2049 / 1640 | 9 / 4673 / 3663 / 1801 † | — | Task only † | — |
