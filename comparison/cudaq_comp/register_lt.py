"""Compare two five-bit registers in uniform superposition."""
import cudaq
from cudaq_algorithms.primitives import cmp_gt_register


@cudaq.kernel
def build_comparison():
    a = cudaq.qvector(5)
    b = cudaq.qvector(5)
    carry = cudaq.qvector(1)
    flag = cudaq.qvector(1)
    h(a)
    h(b)
    cmp_gt_register(b, a, carry, flag)


def build_kernel():
    return build_comparison


def known_angles():
    return []
