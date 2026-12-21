# Silq benchmark results

Each cell gives Silq wins / ties / other system wins. Lower is better. A row win requires at least one strict improvement and no higher cost.

| Comparison | Rows | Width | Depth | T-count | Expected T-depth | Silq wins | All tied | Mixed | Other wins |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Qrisp (all) | 29 | 15 / 14 / 0 | 16 / 2 / 11 | 17 / 5 / 7 | 16 / 3 / 10 | 16 | 2 | 10 | 1 |
| Qrisp excluding daggers | 26 | 13 / 13 / 0 | 14 / 2 / 10 | 16 / 4 / 6 | 14 / 3 / 9 | 14 | 2 | 9 | 1 |
| CUDA-Q (all) | 23 | 11 / 7 / 5 | 16 / 2 / 5 | 16 / 5 / 2 | 17 / 3 / 3 | 13 | 2 | 6 | 2 |
| CUDA-Q excluding daggers | 21 | 11 / 7 / 3 | 15 / 2 / 4 | 15 / 5 / 1 | 16 / 3 / 2 | 13 | 2 | 5 | 1 |

## Silq and Qrisp

- **Silq wins** — Quantum Fourier transform (5 qubits), Quantum phase estimation, Quantum amplitude estimation, Quantum addition (4 bits), Comparator (5 bits vs. constant), Second-order product formula, Givens rotation, Slater determinant, QROAM / coherent lookup (8 words), Pauli-LCU SELECT, TFIM QSP simulation, Pseudoinverse, Eigenstate filter, HHL, Cubic convolution, Fourier loader
- **All tied** — Pauli product formula, TFIM product formula
- **Mixed** — Quantum Fourier transform (10 qubits), Comparator (two 5-bit registers), Controlled phase, Tridiagonal block encoding, TFIM block encoding, Heisenberg block encoding, TFIM Chebyshev polynomial (degree 2), Qubitization walk (2 steps), QSVT (matched phases), QSVT (Chebyshev degree 3)
- **Qrisp wins** — Pauli-LCU PREPARE

## Silq and CUDA-Q

- **Silq wins** — Quantum addition (4 bits), Comparator (5 bits vs. constant), Controlled phase, Second-order product formula, Givens rotation, Slater determinant, Pauli-LCU SELECT, Tridiagonal block encoding, Heisenberg block encoding, TFIM Chebyshev polynomial (degree 2), Qubitization walk (2 steps), QSVT (matched phases), QSVT (Chebyshev degree 3)
- **All tied** — Pauli product formula, TFIM product formula
- **Mixed** — Quantum Fourier transform (5 qubits), Quantum Fourier transform (10 qubits), Comparator (two 5-bit registers), QROAM / coherent lookup (8 words), TFIM block encoding, TFIM QSP simulation
- **CUDA-Q wins** — Pauli-LCU PREPARE, Pseudoinverse

## Individual results

Values are width / depth / T-count / expected T-depth. † marks the affected partner.

| Algorithm | Silq | Qrisp | CUDA-Q |
|---|---:|---:|---:|
| Quantum Fourier transform (5 qubits) | 6 / 1053 / 870 / 405 | 6 / 1280 / 1352 / 500 | 5 / 2227 / 1379 / 874 |
| Quantum Fourier transform (10 qubits) | 11 / 5506 / 3264 / 2073 | 11 / 2899 / 4472 / 1127 | 10 / 11795 / 5743 / 4604 |
| Quantum phase estimation | 5 / 213 / 84 / 78 | 5 / 795 / 434 / 311 | — |
| Quantum amplitude estimation | 7 / 2050 / 857 / 769 | 7 / 2528 / 1367 / 993 | — |
| Quantum addition (4 bits) | 8 / 34 / 8 / 8 | 10 / 52 / 24 / 18 | 9 / 77 / 42 / 28 |
| Comparator (5 bits vs. constant) | 8 / 50 / 21 / 12 | 11 / 84 / 32 / 20 | 12 / 109 / 55 / 36 |
| Comparator (two 5-bit registers) | 15 / 157 / 75 / 33 | 18 / 101 / 40 / 24 | 12 / 117 / 55 / 36 |
| Controlled phase | 6 / 60 / 29 / 17 | 9 / 59 / 33 / 19 | 8 / 483 / 219 / 195 |
| Pauli product formula | 5 / 493 / 249 / 187 | 5 / 493 / 249 / 187 | 5 / 493 / 249 / 187 |
| TFIM product formula | 2 / 825 / 619 / 311 | 2 / 825 / 619 / 311 | 2 / 825 / 619 / 311 |
| Second-order product formula | 2 / 496 / 373 / 188 | 2 / 516 / 380 / 194 | 2 / 516 / 380 / 194 |
| Givens rotation | 2 / 163 / 124 / 62 | 2 / 171 / 124 / 62 | 2 / 175 / 124 / 62 |
| Slater determinant | 4 / 174 / 126 / 62 | 4 / 376 / 378 / 127 | 4 / 335 / 126 / 124 |
| QROAM / coherent lookup (8 words) | 8 / 127 / 28 / 20 | 8 / 1557 / 939 / 623 | 11 / 97 / 52 / 22 |
| Pauli-LCU PREPARE | 2 / 515 / 194 / 194 | 2 / 358 / 194 / 131 | 2 / 367 / 194 / 131 |
| Pauli-LCU SELECT | 4 / 35 / 7 / 4 | 6 / 43 / 14 / 8 | 5 / 106 / 50 / 32 |
| Tridiagonal block encoding | 5 / 1332 / 704 / 508 | 6 / 721 / 502 / 252 | 5 / 1375 / 706 / 511 |
| TFIM block encoding | 4 / 1211 / 636 / 441 | 5 / 1052 / 518 / 389 | 5 / 1063 / 654 / 395 |
| Heisenberg block encoding | 4 / 479 / 312 / 175 | 6 / 465 / 300 / 166 | 5 / 968 / 576 / 351 |
| TFIM Chebyshev polynomial (degree 2) | 4 / 2766 / 1589 / 1016 | 5 / 2142 / 1071 / 785 | 5 / 2848 / 1791 / 1029 |
| Qubitization walk (2 steps) | 4 / 2265 / 1331 / 829 | 6 / 1527 / 804 / 540 | 5 / 2912 / 1726 / 1070 |
| QSVT (matched phases) | 4 / 4523 / 2009 / 1661 | 6 / 4310 / 2431 / 1564 | 5 / 5222 / 3233 / 1965 |
| QSVT (Chebyshev degree 3) | 4 / 2957 / 1724 / 1092 | 7 / 2526 / 1305 / 891 † | 5 / 4549 / 2709 / 1664 |
| TFIM QSP simulation | 7 / 32873 / 20401 / 11872 | 7 / 45836 / 21215 / 17161 | 5 / 86996 / 52766 / 31662 † |
| Pseudoinverse | 4 / 16471 / 7187 / 6186 | 6 / 32902 / 14143 / 12810 | 2 / 1188 / 551 / 433 † |
| Eigenstate filter | 5 / 10658 / 5001 / 3898 | 6 / 11746 / 5556 / 4168 | — |
| HHL | 7 / 1676 / 677 / 604 | 7 / 5750 / 2720 / 2280 | — |
| Cubic convolution | 3 / 711 / 272 / 261 | 4 / 712 / 272 / 263 † | — |
| Fourier loader | 8 / 2591 / 1170 / 953 | 8 / 3701 / 2653 / 1419 † | — |

See [the methodology and limitations](README.md) before comparing costs.
