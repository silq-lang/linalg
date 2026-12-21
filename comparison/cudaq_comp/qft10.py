"""Ten-qubit QFT with the same product-state family as the five-qubit case."""
import math
import cudaq
from cudaq_algorithms.primitives import qft


@cudaq.kernel
def transform():
    q = cudaq.qvector(10)
    for j in range(10):
        ry((j + 1) * math.pi / 11.0, q[j])
        rz((j + 1) * math.pi / 13.0, q[j])
    qft(q)
    for j in range(5):
        swap(q[j], q[9-j])


def build_kernel():
    return transform


def known_angles():
    return ([math.pi / 2**k for k in range(1, 10)]
            + [k * math.pi / d for k in range(1, 11) for d in (11, 13)])
