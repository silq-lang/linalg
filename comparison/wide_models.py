"""Hamiltonian families for the wide suite. Pauli strings list qubit zero first."""
from extensions import b, cu, v, ROOT
from qrisp import (QuantumFloat, QuantumBool, h, x, y, z, mcp, gphase, ry, rz,
                   invert, q_switch, cx)
from qrisp.block_encodings import BlockEncoding
from qrisp.operators import X, Y, Z
import numpy as np
import sys

QR=ROOT/"QRISP_comp"
CU=ROOT/"cudaq_comp"


def op(word, weight):
    def apply(q):
        for i,ch in enumerate(word):
            if ch != "I": {"X":x,"Z":z,"Y":y}[ch](q[i])
        if weight < 0: gphase(np.pi,q[0])
    return apply


def indices(terms):
    return [(sum(1<<i for i,c in enumerate(w) if c in "XY"),
             sum(1<<i for i,c in enumerate(w) if c in "YZ")) for _,w in terms]


def block(terms):
    """The same signed SELECT and binary Ry preparation as Silq and PauliLCU."""
    from qrisp import conjugate, control
    weights = np.abs([c for c, _ in terms])
    # The two spectral inputs have separable index states. Native PREP
    # implements the same rotations after merging equal sibling angles.
    if len(terms) == 2 or (len(terms) == 4 and
                           weights[0] == weights[1] and weights[2] == weights[3]):
        return BlockEncoding.from_lcu(weights, [op(w,c) for c,w in terms], is_hermitian=True)
    m = (len(terms) - 1).bit_length()
    alpha = float(weights.sum())
    weights = np.pad(weights, (0, 2**m - len(weights)))
    branches = [op(w, c) for c, w in terms]

    def prepare_tree(index):
        for layer in range(m):
            left, right = np.sqrt(weights.reshape(1 << layer, 2, -1).sum(axis=2)).T
            for value, angle in enumerate(2 * np.arctan2(right, left)):
                if not angle:
                    continue
                target = index[m - 1 - layer]
                if layer == 0:
                    ry(angle, target)
                    continue
                with control(list(index[m-layer:]), ctrl_state=value):
                    ry(angle, target)

    def encode(index, system):
        with conjugate(prepare_tree)(index):
            q_switch(index, branches, system)

    return BlockEncoding(alpha, [QuantumFloat(m).template()], encode,
                         num_ops=1, is_hermitian=True)


def givens(theta, left, right):
    """Adjacent real Givens rotation in the same convention as Silq."""
    h(left)
    cx(left, right)
    ry(-theta, left)
    ry(-theta, right)
    cx(left, right)
    h(left)


def occupied_basis(v):
    """Match the determinant-preserving column rotations in Silq's givens_schedule."""
    v = v.copy()
    n, k = v.shape
    for i in range(k - 1):
        for j in range(k - 1 - i):
            angle = np.arctan2(v[n - 1 - i, j], v[n - 1 - i, j+1])
            c, s = np.cos(angle), np.sin(angle)
            v[:, j:j+2] = v[:, j:j+2] @ np.array([[c, s], [-s, c]])
    return v


def lookup_program(address, words):
    """Two-word SELECT-SWAP, with the same high/low address split as Silq."""
    from qrisp import control, swap
    word_bits = 4
    output = QuantumFloat(word_bits)
    bank = QuantumFloat(2*word_bits)

    def write(pair):
        def apply(bits):
            for j, bit in enumerate(bits):
                if (pair >> j) & 1:
                    x(bit)
        return apply

    def load():
        writes = [write(lo | (hi << word_bits)) for lo, hi in zip(words[::2], words[1::2])]
        q_switch(address[1:], writes, bank)
        with control(address[0]):
            for j in range(word_bits):
                swap(bank[j], bank[j+word_bits])

    load()
    for j in range(word_bits):
        cx(bank[j], output[j])
    with invert():
        load()
    bank.delete()
    return output


def tfim(n):
    return [(-.25,"I"*j+"ZZ"+"I"*(n-j-2)) for j in range(n-1)] + [
        (.5,"I"*j+"X"+"I"*(n-j-1)) for j in range(n)]


def tridiag(n):
    terms=[(.5,"I"*n)]
    for k in range(1,n+1):
        for mask in range(1<<k):
            if mask.bit_count()%2: continue
            w="".join("Y" if mask>>j&1 else "X" for j in range(k))
            sign=(-1)**(w.count("Y")//2 + w[:-1].count("Y"))
            terms.append((-.25*sign/2**(k-1), w+"I"*(n-k)))
    return terms


def lcu_source(terms):
    n=len(terms[0][1])
    m=(len(terms)-1).bit_length()
    coef=",".join(("-" if a<0 else "")+f"sqrt({abs(a)})" for a,w in terms)
    return f"""def enc(anc:𝔹^{m},qs:𝔹^{n}) mfree:𝔹^{m}×𝔹^{n}{{
        return pauli_LCU[{m},{n},{len(terms)}](anc,qs,{indices(terms)},[{coef}]);
    }}"""


def model_encoding(name):
    if name=="heisenberg":
        n=6
        terms=[(.25,"I"*j+p+p+"I"*(n-j-2)) for j in range(n-1) for p in "ZXY"]
    elif name=="tridiag":
        n=4
        terms=tridiag(n)
    else:
        n={"tfim":7,"cheby":6,"qsp":4}[name]
        terms=tfim(n)
        if name=="qsp":
            # Keep alpha*t fixed to preserve the Jacobi-Anger polynomial.
            scale=1.25/sum(abs(c) for c,w in terms)
            terms=[(c*scale,w) for c,w in terms]
    m=(len(terms)-1).bit_length()
    src={"qsp":"HS_qsp","cheby":"cheby"}.get(name,"TFIM")
    s=(QR/(src+"_slq.slq")).read_text().split("def main()")[0]
    s+="\nimport comparison.QRISP_comp.pauli_lcu;\n" if src!="TFIM" else ""
    a=m+int(name=="qsp")
    start=f"0:uint[{a}] as 𝔹^{a}"
    call=f"enc({start},qs)"
    if name=="cheby":
        # Match the reflection after each encoding on all three platforms.
        s="import walk;\n"
        call=f"walk[2][{n},{m}]({start},qs,enc)"
    if name=="qsp":call=f"time_evolution[{n},{m}](enc)({start},qs,π/4,1.25,14)"
    s+=f"""def main(){{
    {lcu_source(terms)}
    qs := 0:uint[{n}] as 𝔹^{n};
    for j in [0..{n}){{qs[j] := rotY(π/(7+2*j),qs[j]);}}
    return {call};
}}"""
    system=QuantumFloat(n)
    for j in range(n):ry(np.pi/(7+2*j),system[j])
    be=block(terms)
    if name=="cheby":be=be.qubitization()
    anc=be.create_ancillas()
    if name=="qsp":
        from HS_qsp_Q import THETA,PHI,RHO,apply_plain_gqsp,qubitized_walk
        flag=QuantumBool()
        def walk():
            qubitized_walk(be,anc,system)
        apply_plain_gqsp(flag,walk,THETA,PHI,RHO,k=14)
        c=(QR/"HS_qsp_cudaq.py").read_text().replace('[(-0.25, "ZZ"), (0.5, "XI"), (0.5, "IX")]',repr(terms))
    else:
        for _ in range(2 if name=="cheby" else 1):
            be.unitary(*anc,system)
        c=(QR/"TFIM_cudaq.py").read_text().replace('[(-0.25, "ZZ"), (0.5, "XI"), (0.5, "IX")]',repr(terms))
        if name=="cheby":c=c.replace("ENCODING.encode_kernel(","ENCODING.walk_kernel(power=2, ")
    for i in range(2,n):
        c=c.replace("    ry(3.141592653589793 / 7.0",f"    ry(3.141592653589793 / {7+2*i}.0, state[{i}])\n    ry(3.141592653589793 / 7.0")
        c=c.replace("*prepare_angles," if name=="qsp" else "*prep,",f"3.141592653589793/{7+2*i}, "+("*prepare_angles," if name=="qsp" else "*prep,"))
    return s,c,system,(n,a,terms)


def spectral(name):
    # A many-body Pauli reflection preserves the two eigenvalues for which
    # the original inversion / filtering phases were generated.
    n=8
    system=QuantumFloat(n)
    from matched_qsp_Q import apply_plain_gqsp,hermitianized_walk,qubitized_walk
    s=(QR/(name+"_slq.slq")).read_text().split("def main()")[0]
    if name=="inv":
        from inv_Q import THETA,PHI
        terms=[(1.0,"I"*n),(-1/3,"X"*n)]
        s+=f"""def main(){{
        {lcu_source(terms)}
        return invert_matrix[{n},1](0:uint[3] as 𝔹^3,1:uint[{n}] as 𝔹^{n},enc);
}}"""
        c=(QR/"inv_cudaq.py").read_text().replace('[(1.0, "I"), (-1.0 / 3.0, "X")]',repr(terms))
        x(system[0])
        be=block(terms)
        anc=be.create_ancillas()
        side,flag=QuantumBool(),QuantumBool()
        def walk():
            hermitianized_walk(side,be,anc,system)
        apply_plain_gqsp(flag,walk,THETA,PHI,0.,k=0)
        x(side)
    else:
        from filter_Q import THETA,PHI,RHO
        terms=[(.35,"I"*n),(.35,"X"*n),(.65,"I"*n),(-.65,"I"*n)]
        s+=f"""def main(){{
        {lcu_source(terms)}
        return eigenstate_filtering[{n},2](enc,0:uint[3] as 𝔹^3,0:uint[{n}] as 𝔹^{n});
}}"""
        c=None
        be=block(terms)
        anc=be.create_ancillas()
        flag=QuantumBool()
        def walk():
            qubitized_walk(be,anc,system)
        apply_plain_gqsp(flag,walk,THETA,PHI,RHO,k=0)
    return s,c,system,(n,3,terms)


def models(name):
    if name in ("tfim","heisenberg","tridiag","cheby","qsp"):return model_encoding(name)
    if name in ("inv","filter"):return spectral(name)
    return others(name)


def check_full_states(name, states, n, a):
    """Compare every retained amplitude, including unsuccessful signal branches."""
    def reorder(state, order):
        if any(any(bit=="1" and i not in order for i,bit in enumerate(bits)) for bits in state):
            raise ValueError(f"{name} has nonzero work qubits")
        return {"".join(bits[i] for i in order):z for bits,z in state.items()}

    system = list(range(n))
    anc = list(range(n,n+a))
    ref = reorder(states["silq"], list(range(a,n+a))+list(range(a)))
    qr_anc = {"qsp":[7,4,5,6], "inv":[9,10,8], "filter":[10,8,9]}.get(name, anc)
    orders = {"qrisp":system+qr_anc}
    if "cudaq" in states and name not in ("qsp","inv"):
        orders["cudaq"] = system+anc[::-1]
    errors = {}
    for k,order in orders.items():
        errors[k] = v.state_error(ref,reorder(states[k],order),tuple(range(n+a)))
        if not errors[k] < 1e-8:
            raise ValueError(f"{name} {k} full state mismatch: {errors[k]}")
    return errors


def product_input(n):
    """Ry input used by the Hamiltonian and SELECT cases, qubit zero first."""
    psi = 1.
    for j in range(n):
        angle = np.pi/(7+2*j)/2
        psi = np.kron([np.cos(angle), np.sin(angle)], psi)
    return psi


def classical_output(name, n, terms):
    """Evaluate the target on the specified input, with qubit zero least significant."""
    if name == "inv":
        # (I - X^n/3)^(-1)|1> = (9|1> + 3|complement(1)>)/8.
        out = np.zeros(1 << n)
        out[1], out[-2] = 9/8, 3/8
        return out
    if name == "filter":
        from filter_Q import FILTER_DELTA, ORDER, SHIFTED_ALPHA, GAP
        from numpy.polynomial.chebyshev import chebval
        # Apply the scaled Chebyshev filter to the two eigenspaces of X^n.
        def response(t):
            return chebval((2*t*t-1-FILTER_DELTA**2)/(1-FILTER_DELTA**2),
                           [0]*ORDER+[1])
        low = 1/1.01
        high = low*response(GAP/SHIFTED_ALPHA)/response(0)
        out = np.zeros(1 << n)
        out[0], out[-1] = (low+high)/2, (high-low)/2
        return out

    matrices = {"I":np.eye(2), "X":np.array([[0,1],[1,0]]),
                "Y":np.array([[0,-1j],[1j,0]]), "Z":np.diag([1,-1])}
    hamiltonian = np.zeros((1 << n, 1 << n), complex)
    for weight, word in terms:
        term = weight
        for c in word:
            term = np.kron(matrices[c], term)
        hamiltonian += term
    if name == "tridiag":
        band = np.diag(np.full((1 << n)-1, -.25), 1)
        np.testing.assert_allclose(hamiltonian, .5*np.eye(1 << n)+band+band.T)
    matrix = hamiltonian/sum(abs(c) for c,_ in terms)
    if name in ("walk", "qsvt", "native"):
        psi = np.eye(1, 1 << n)[0]
    else:
        psi = product_input(n)
    if name in ("tfim", "heisenberg", "tridiag"):
        return matrix @ psi
    if name in ("cheby", "walk"):
        return 2*matrix @ (matrix @ psi) - psi
    if name == "native":
        return 4*matrix @ (matrix @ (matrix @ psi)) - 3*matrix @ psi

    values, vectors = np.linalg.eigh(matrix)
    if name == "qsp":
        response = np.exp(-1j*values*1.25*np.pi/4)
    elif name == "qsvt":
        # Each eigenvalue gives a two-dimensional walk rotation. The phase
        # gates act on the first component, with the middle walk inverted.
        sine = np.sqrt(np.maximum(0, 1-values**2))
        first, second = np.full_like(values, np.exp(.3j), dtype=complex), 0
        for direction, angle in ((1,-.7), (-1,1.1), (1,.4)):
            first, second = (values*first + direction*sine*second)*np.exp(1j*angle), (
                values*second - direction*sine*first)
        response = first
    else:
        raise ValueError(f"No classical target for {name}")
    return vectors @ (response * (vectors.conj().T @ psi))


def verify(name,states,target,report,rows):
    n,a,terms=target
    report["full_state_errors"]=check_full_states(name,states,n,a)
    report["alpha"]=sum(abs(c) for c,w in terms)
    good={}
    for k,state in states.items():
        offset=a if k=="silq" else 0
        good[k]=v.raw_zero_branch(state,tuple(range(offset,offset+n)))[0]
    if name=="qsp":
        mod=sys.modules["wide_qsp"]
        cp=np.exp(-1j*sum(mod.COS_PHASES))
        sp=np.exp(-1j*sum(mod.SIN_PHASES))
        good["cudaq"]={i:2*((cp*good["cos"].get(i,0j)).real+1j*(sp*good["sin"].get(i,0j)).imag)
                       for i in set(good["cos"])|set(good["sin"])}
        lhs,rhs=rows.pop("cos"),rows.pop("sin")
        report["components"]=[lhs,rhs]
        rows["cudaq"]=[max(lhs[0],rhs[0])]+[u+w for u,w in zip(lhs[1:],rhs[1:])]
    if name=="inv":
        phase=np.exp(-1j*sum(sys.modules["wide_inv"].PHASES))
        good["cudaq"]={i:complex((phase*z).real) for i,z in good["cudaq"].items()}
    exact = classical_output(name, n, terms)
    norm = float(np.linalg.norm(exact))
    expected = {f"{i:0{n}b}"[::-1]:z/norm for i,z in enumerate(exact)}
    for k in rows:
        raw=good[k]
        ref=good["silq"]
        obs,p=v.normalize_state(raw)
        base,p0=v.normalize_state(ref)
        err=v.state_error(base,obs,tuple(range(n)))
        fidelity=abs(sum(z.conjugate()*obs.get(i,0j) for i,z in base.items()))**2
        approx=k=="cudaq" and name in ("qsp","inv")
        target_error = v.state_error(expected,obs,tuple(range(n)))
        target_fidelity = abs(sum(expected[i].conjugate()*z for i,z in obs.items()))**2
        report[k]=dict(error=err,fidelity=fidelity,target_error=target_error,
                       target_fidelity=target_fidelity)
        report[k]["recovered_norm_squared" if approx else "probability"] = p
        if name == "inv":
            # Input-specific empirical scale for both polynomial degrees.
            report[k]["beta_eff"] = norm/np.sqrt(p)
        if name == "filter":
            report[k]["eigenstate_fidelity"] = abs(obs.get("0"*n,0)-obs.get("1"*n,0))**2/2
        if name in ("qsp","inv"):
            if not target_fidelity > .9999 or (name=="qsp" and abs(p-1)>1e-5):
                raise ValueError(f"{name} {k} inaccurate classical target")
        elif not (target_error < 1e-8 and abs(p-norm**2) < 1e-7):
            raise ValueError(f"{name} {k} classical mismatch: {target_error}, {p} vs {norm**2}")
        print(k,report[k])
        if not (fidelity>0.9999 if approx else err<1e-8):raise ValueError("mismatch")
        if not approx and abs(p-p0)>1e-7:raise ValueError("normalization")

def phase_sensitive(path):
    """Replay CUDA-Q trace gates directly. Recovery depends on absolute phase."""
    import re
    lines=path.read_text().splitlines()
    width=int(re.fullmatch(r"qubit\[(\d+)\] q;",lines[2])[1])
    index=np.arange(1<<width)
    psi=np.zeros(len(index),complex)
    psi[0]=1
    for line in lines[3:]:
        if not line.strip():continue
        gate=re.fullmatch(r"(?:ctrl\((\d+)\) @ )?(x|z|cx|p|ry)(?:\(([^)]+)\))? (.*);",line)
        if not gate: raise ValueError(line)
        controls,name,angle,wires=gate.groups()
        qs=[int(j) for j in re.findall(r"q\[(\d+)\]",wires)]
        assert len(qs)==1+int(controls or (name=="cx"))
        mask=sum(1<<j for j in qs[:-1])
        bit=1<<qs[-1]
        lo=index[(index & (mask|bit))==mask]
        hi=lo+bit
        if name in ("x","cx"):psi[lo],psi[hi]=psi[hi],psi[lo]
        elif name=="z":psi[hi]*=-1
        elif name=="p":psi[hi]*=np.exp(1j*float(angle))
        elif name=="ry":
            c,s=np.cos(float(angle)/2),np.sin(float(angle)/2)
            psi[lo],psi[hi]=c*psi[lo]-s*psi[hi],s*psi[lo]+c*psi[hi]
    assert abs(np.linalg.norm(psi)-1)<1e-9
    return {f"{i:0{width}b}"[::-1]:complex(val) for i,val in enumerate(psi) if abs(val)>1e-12}




def amplitudes(psi):
    n = len(psi).bit_length()-1
    return {f"{i:0{n}b}"[::-1]:complex(z) for i,z in enumerate(psi)}


def apply_pauli(word, psi):
    """Apply a Pauli word as a signed permutation of basis amplitudes."""
    indices = np.arange(len(psi))
    out = psi.astype(complex)
    flip = 0
    for j, letter in enumerate(word):
        if letter in "XY":
            flip |= 1 << j
        if letter in "YZ":
            out *= 1 - 2*((indices >> j) & 1)
        if letter == "Y":
            out *= 1j
    return out[indices ^ flip]


def product_formula_target(terms, time, steps):
    psi = product_input(len(terms[0][1]))
    for _ in range(steps):
        for weight, word in terms:
            angle = weight*time/steps
            psi = np.cos(angle)*psi - 1j*np.sin(angle)*apply_pauli(word, psi)
    return amplitudes(psi)


def givens_target(n, theta):
    # The two single-occupation sectors rotate. Empty and filled pairs stay fixed.
    psi = np.full(1 << n, 2.**(-n/2))
    c, s = np.cos(theta), np.sin(theta)
    for j in range(n-1):
        pairs = psi.reshape(-1, 4, 1 << j)
        left, right = pairs[:,1], pairs[:,2]
        left[:], right[:] = c*left+s*right, c*right-s*left
    return amplitudes(psi)


def others(name):
    if name in ("pauli","ising"):
        n=12
        if name=="ising":
            terms=tfim(n)
            # The ZZ bonds commute. Schedule even edges, then odd edges.
            terms=terms[:n-1:2]+terms[1:n-1:2]+terms[n-1:]
            time,steps=np.pi/4,14
        else:
            terms=[(np.pi/6,"XYZXIXYZIXYZ"),(-np.pi/5,"ZYXIXZIXYYZX")]
            time,steps=1.,1
        s=f"""import trotter;
def main(){{
    qs := 0:uint[{n}] as 𝔹^{n};
    for j in [0..{n}){{qs[j] := rotY(π/(7+2*j),qs[j]);}}
    return trotterization[{n},{len(terms)}](qs,{[c for c,w in terms]},{indices(terms)},{time},{steps}:!ℕ,1:!ℕ);
}}"""
        a=QuantumFloat(n)
        for j in range(n):ry(np.pi/(7+2*j),a[j])
        def operator(w):
            import math
            return math.prod({"X":X,"Y":Y,"Z":Z}[p](j) for j,p in enumerate(w) if p!="I")
        ham=sum(c*operator(w) for c,w in terms)
        ham.trotterization(order=1)(a,t=time,steps=steps)
        c=f"""import cudaq
from cudaq_algorithms import Trotter
@cudaq.kernel
def prep(q: cudaq.qview):
    for j in range({n}):
        ry(3.141592653589793/(7+2*j),q[j])
def build_kernel():
    return Trotter({terms}).kernel(time={time},steps={steps},order=1,state_prep=prep)
def known_angles():
    return {[a*time/steps for a,w in terms]+[np.pi/(7+2*j) for j in range(n)]}
"""
        return s,c,a,product_formula_target(terms,time,steps)
    if name=="givens":
        a=QuantumFloat(12)
        h(a)
        for j in range(11):givens(np.pi/6,a[j],a[j+1])
        s="""import givens;
def main(){
    qs := 0:uint[12] as 𝔹^12;
    for i in [0..12){qs[i] := H(qs[i]);}
    for i in [0..11){qs := givens_rotation[12](π/6)[i,i+1](qs);}
    return qs;
}"""
        # The library uses the opposite active rotation convention.
        c=(CU/"givens.py").read_text().replace("qvector(2)","qvector(12)").replace(
            "stateprep.givens_rotation(qubits, math.pi / 6.0, 0, 1)",
            "for j in range(11):\n        stateprep.givens_rotation(qubits, -math.pi / 6.0, j, j+1)")
        return s,c,a,givens_target(12,np.pi/6)
    if name=="slater":
        from cudaq_algorithms import stateprep
        V=np.linalg.qr(np.random.default_rng(17).normal(size=(10,5)))[0]
        basis=occupied_basis(V)
        np.testing.assert_allclose(np.linalg.det(V.T@basis),1,rtol=0,atol=1e-12)
        schedule=stateprep.make_givens_rotation_schedule(basis)
        if len(schedule.rotations)!=25:
            raise ValueError("Unexpected Slater schedule")
        a=QuantumFloat(10)
        for i in range(5):x(a[i])
        for rot in schedule.rotations:
            givens(-rot.theta,a[rot.first_orbital],a[rot.second_orbital])
        s=f"""import slater;
def main(){{
    V := {V.T.tolist()} coerce (!ℝ^10)^5;
    return prepare_slater[10,5](V);
}}"""
        c=(CU/"slater.py").read_text()
        c=c[:c.index("_MATRIX =")]+f"_MATRIX = np.asarray({basis.tolist()})\n"+c[c.index("_SCHEDULE ="):]
        c=c.replace("qvector(4)","qvector(10)")
        import itertools
        ref={"".join("1" if j in inds else "0" for j in range(10)):np.linalg.det(V[list(inds)])
             for inds in itertools.combinations(range(10),5)}
        return s,c,a,ref
    if name=="lookup":
        words=[11,0,5,2,14,9,7,1]
        a=QuantumFloat(3)
        h(a)
        s=(CU/"qroam.slq").read_text().split("def table(")[0]+f"""
def table(p:!ℕ) lifted:!𝔹^4{{
    words := {words};
    return words[p] as !uint[4] as !𝔹^4;
}}
def main():𝔹^7{{
    address := 0:uint[3] as 𝔹^3;
    for j in [0..3){{address[j] := H(address[j]);}}
    (address,qs) := qroam_comp[4](table)[3](address,2,8);
    output := 0:uint[4] as 𝔹^4;
    for j in [0..4){{output[j] := CNOT(qs[0][j],output[j]);}}
    address := qroam_uncomp[4](table)[3,2](address,qs,8,2);
    return address~output;
}}"""
        c=(CU/"qroam.py").read_text().replace("[3, 0, 1, 0, 2, 3, 3, 1]",repr(words)).replace("output_bits=2","output_bits=4").replace("output = cudaq.qvector(2)","output = cudaq.qvector(4)")
        target={f"{j:03b}"[::-1]+f"{w:04b}"[::-1]:8**-.5 for j,w in enumerate(words)}
        return s,c,(a,lookup_program(a,words)),target
    return transforms(name)


def transforms(name, *, prepare_strategy="split"):
    n=6
    terms=[(.25,"ZZZZZZ"),(-.125,"XXIIII"),(.125,"IIXXII"),(.125,"IIIIXX"),
           (.125,"IXIIXI"),(.125,"ZIIIZI"),(.0625,"IIIIIX"),(.0625,"XIIIII")]
    if name=="prepare":
        terms=[(float(i+1),f"{i:07b}".translate(str.maketrans("01","ZX"))) for i in range(128)]
    code={"prepare":"pauli_prepare","select":"pauli_select","native":"qsvt_t3"}.get(name,name)
    c=(CU/(code+".py")).read_text().replace('{"ZZ": 0.5, "XI": -0.3, "XZ": 0.2}',repr(terms))
    if name=="prepare":
        from matched_prepare import build
        return build(terms,c,prepare_strategy)
    a=QuantumFloat(n)
    if name=="select":
        index=QuantumFloat(3)
        h(index)
        for i in range(n):ry(np.pi/(7+2*i),a[i])
        q_switch(index,[op(w,t) for t,w in terms],a)
        s=f"""import walk;
def main(){{
    anc := 0:uint[3] as 𝔹^3;
    qs := 0:uint[6] as 𝔹^6;
    for j in [0..3){{anc[j] := H(anc[j]);}}
    for j in [0..6){{qs[j] := rotY(π/(7+2*j),qs[j]);}}
    qs := select[3,6,8](anc,qs,{indices(terms)});
    if 1 == (anc as uint[3]){{phase(π);}}
    return anc~qs;
}}"""
        c=c.replace("ancilla = cudaq.qvector(2)","ancilla = cudaq.qvector(3)").replace("system = cudaq.qvector(2)","system = cudaq.qvector(6)").replace("h(system)","for j in range(6):\n        ry(3.141592653589793/(7+2*j),system[j])").replace("return []","return "+repr([np.pi/(7+2*j) for j in range(n)]))
        psi = product_input(n)
        # Uniform SELECT index occupies the three least significant wires.
        target = np.stack([np.sign(t)*apply_pauli(w,psi) for t,w in terms],axis=1)
        return s,c,(index,a),amplitudes(target.ravel()/np.sqrt(len(terms)))
    be=block(terms)
    w=be.qubitization()
    idx,=w.create_ancillas()
    if name in ("native","walk"):
        # Zero phases and three forward walks implement T3 without rescaling.
        for _ in range(3 if name=="native" else 2):
            w.unitary(idx,a)
    else:
        mcp(.3,idx,ctrl_state=0,method="balauca")
        for j,angle in enumerate([-.7,1.1,.4]):
            if j==1:
                with invert():w.unitary(idx,a)
            else:w.unitary(idx,a)
            mcp(angle,idx,ctrl_state=0,method="balauca")
    f="walk[2][6,3]"
    args="0:uint[3] as 𝔹^3,0:uint[6] as 𝔹^6"
    call=f"{f}({args},enc)"
    if name!="walk":
        phases="[0.0,0.0,0.0,0.0]" if name=="native" else "[0.3,-0.7,1.1,0.4]"
        reverse="false" if name=="native" else "true"
        call=f"qsvt[3]({phases},[false,{reverse},false]:!𝔹^3)[6,3](enc)({args})"
    s=f"""import walk;
import qsvt;
def main(){{
    {lcu_source(terms)}
    return {call};
}}"""
    return s,c,a,(n,3,terms)
