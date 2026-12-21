"""Qrisp partners for CUDA-Q Algorithms, using the same instances as cudaq_comp."""
import numpy as np
from qrisp import (QuantumFloat, QuantumDictionary, gphase, h, x, z, xxyy,
                   mcp, q_switch, prepare, gidney_adder, uint_lt, QFT, ry, rz)
from qrisp.block_encodings import BlockEncoding
from qrisp.operators import X, Y, Z


def givens():
    q = QuantumFloat(2)
    h(q)
    xxyy(np.pi / 3, -np.pi / 2, q[0], q[1])
    return q


def slater():
    # Use the same classical orbital schedule as the NVIDIA kernel.
    from slater import _SCHEDULE
    q = QuantumFloat(4)
    x(q[0])
    x(q[1])
    for rotation in _SCHEDULE.rotations:
        xxyy(2 * rotation.theta, -np.pi / 2, q[rotation.first_orbital], q[rotation.second_orbital])
    return q


def trotter():
    state = QuantumFloat(2)
    H = 0.5 * Z(0) * Z(1) + 0.3 * X(0) + 0.2 * Y(1)
    H.trotterization(order=2)(state, t=1., steps=2)
    return state


def qroam():
    address = QuantumFloat(3)
    h(address)
    table = QuantumDictionary(dict(enumerate([3, 0, 1, 0, 2, 3, 3, 1])),
                              return_type=QuantumFloat(2))
    return address, table.load(address, synth_method="pprm")


def pauli_prepare():
    index = QuantumFloat(2)
    prepare(index, np.sqrt([.5, .3, .2, 0]))
    return index


def zz(q):
    z(q[0])
    z(q[1])


def minus_x(q):
    x(q[0])
    gphase(np.pi, q[0])


def xz(q):
    x(q[0])
    z(q[1])


def pauli_select():
    index, q = QuantumFloat(2), QuantumFloat(2)
    h(index)
    h(q)
    q_switch(index, [zz, minus_x, xz], q)
    return index, q


def encoding():
    return BlockEncoding.from_lcu(np.array([.5, .3, .2]), [zz, minus_x, xz],
                                  is_hermitian=True)


def walk():
    system = QuantumFloat(2)
    w = encoding().qubitization()
    index, = w.create_ancillas()
    for _ in range(2):
        w.unitary(index, system)
    return index, system


def qsvt():
    # The original sequence has a complex response. Qrisp's real-polynomial
    # QSVT API cannot take arbitrary projector phases. Use its walk directly.
    from qrisp import invert
    from qsvt import _PHASES
    system = QuantumFloat(2)
    w = encoding().qubitization()
    index, = w.create_ancillas()
    mcp(_PHASES[0], index, ctrl_state=0)
    for i, phase in enumerate(_PHASES[1:]):
        if i == 1:
            with invert():
                w.unitary(index, system)
        else:
            w.unitary(index, system)
        mcp(phase, index, ctrl_state=0)
    return index, system


def qft10():
    state = QuantumFloat(10)
    for j, qb in enumerate(state):
        ry((j+1)*np.pi/11, qb)
        rz((j+1)*np.pi/13, qb)
    QFT(state)
    return state


def register_lt():
    a, b = QuantumFloat(5), QuantumFloat(5)
    h(a)
    h(b)
    return a, b, uint_lt(a, b, gidney_adder)


def qsvt_t3():
    from qrisp.gqsp import QSVT
    system = QuantumFloat(2)
    transformed = QSVT(encoding(), np.array([0., 0., 0., 1.]),
                       kind="Chebyshev", parity="odd", rescale=False)
    assert np.isclose(float(transformed.alpha), 1 / .99)
    anc = transformed.create_ancillas()
    transformed.unitary(*anc, system)
    return system, anc
