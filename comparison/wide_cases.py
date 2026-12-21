"""Larger instances for the two paper tables. One process per instance."""
import importlib
import importlib.metadata
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
import numpy as np
from extensions import b, cu, v, ROOT
from run_comparison import metrics
import scaling
from qrisp import (QuantumFloat, QuantumBool, QFT, h, x, y, z, mcp, gphase, ry, rz,
                   gidney_adder, uint_lt, invert, prepare, q_switch, xxyy)

QR = ROOT/"QRISP_comp"
CU = ROOT/"cudaq_comp"
WORK = ROOT/".wide_cache"
WORK.mkdir(exist_ok=True)
sys.path.insert(0, str(WORK))


def module(name, code):
    (WORK/(name+".py")).write_text(code)
    importlib.invalidate_caches()
    return importlib.import_module(name)


def hhl_program(*, fold_powers=False):
    """Repeat each evolution like Silq. The audit also tests exact power folding."""
    from qrisp import gphase, rx
    from qrisp import QPE
    from qrisp.algorithms.hhl import HHL
    from matched_prepare import controlled_ry

    precision = 5
    def evolution(system, iter=1):
        # exp(-it(0.75 I - sum_j X_j / 16)), including the controlled phase.
        t = -np.pi * iter / 2
        gphase(-0.75*t, system[0])
        for bit in system:
            rx(-t / 8, bit)

    def reciprocal(phase, flag):
        angles = np.full(1 << precision, np.pi)
        for j in range(1, 1 << (precision-1)):
            amplitude = 2 * 4 * j / len(angles)
            angles[j] = 2*np.arccos(min(amplitude, 1/amplitude))
            angles[-j] = 2*np.pi - angles[j]
        for j, angle in enumerate(angles):
            flips = [q for i,q in enumerate(phase) if not (j >> i) & 1]
            for q in flips:
                x(q)
            controlled_ry(list(phase), flag[0], angle)
            for q in flips:
                x(q)

    system = QuantumFloat(4)
    x(system[0])
    if not fold_powers:
        flag = HHL(system, evolution, reciprocal, precision)
        return system, flag
    phase = QPE(system, evolution, precision, iter_spec=True)
    flag = QuantumBool()
    reciprocal(phase, flag)
    with invert():
        QPE(system, evolution, target=phase, iter_spec=True)
    phase.delete()
    return system, flag


def qrisp_export(name, program, width):
    # Offer Qrisp the Silq width. Prefer the real zero-workspace export if
    # the only change was extra declarations and no gate uses the extra wires.
    session = b._find_quantum_session(program)
    def compile_with(workspace):
        return session.compile(compile_mcm=name in MCM, workspace=workspace).transpile()
    base = compile_with(0)
    workspace = max(0, width - base.num_qubits())
    selected = workspace
    asm = base.to_qasm3()
    if workspace:
        candidate = compile_with(workspace).to_qasm3()
        no_extra = re.sub(r"(?m)^qubit\[1\] workspace_\d+;\n", "", candidate)
        if no_extra == asm:
            selected = 0
        else:
            asm = candidate
    settings = dict(base_width=base.num_qubits(), offered=workspace, selected=selected,
                    compile_mcm=name in MCM)
    (WORK/f"{name}.workspace").write_text(json.dumps(settings))
    return asm


MCM = {"addition", "subtract", "constant", "register", "comparator", "phase",
       "cheby", "qsp", "conv", "qsvt"}


def translated_iqft(module_name):
    """Restore precision lost by the native OpenQASM 2 printer, gate for gate."""
    import re
    source = b.export_cudaq(module_name)
    # The library splits controlled phases into signed half-angle rotations.
    values = importlib.import_module(module_name).known_angles()
    angles = {float(x)*s for x in values for s in (1, -1, .5, -.5)}
    def restore(match):
        if "pi" in match[2]:
            return match[0]
        candidates = [x for x in angles if abs(x - float(match[2])) < 1e-6]
        if not candidates or max(candidates) - min(candidates) > 1e-13:
            raise ValueError(f"Ambiguous inverse QFT angle {match[2]}")
        return f"{match[1]}({min(candidates)!r})"
    return re.sub(r"(r[yz])\(([^()]+)\)", restore, source)


def fourier_target(inverse):
    state = np.ones(1)
    for j in range(1, 15):
        a = j*np.pi/22
        state = np.kron([np.cos(a), np.sin(a)*np.exp(1j*j*np.pi/13)], state)
    transform = np.fft.fft if inverse else np.fft.ifft
    return {f"{i:014b}"[::-1]:v for i, v in enumerate(transform(state, norm="ortho"))}


def estimation_target(name):
    # Independently evaluate the system after j powers, then Fourier
    # transform the phase register. Wire zero is the least significant bit.
    n = 9 if name == "qpe" else 8
    j = np.arange(2**n)
    if name == "qpe":
        columns = [np.full(len(j),np.cos(np.pi/10)), np.sin(np.pi/10)*np.exp(1j*j*np.pi/7)]
    else:
        angle = np.pi/6 + j*np.pi/3
        columns = [np.cos(angle), np.sin(angle)]
    return {f"{i:0{n}b}"[::-1]+str(bit):v for bit, column in enumerate(columns)
            for i,v in enumerate(np.fft.fft(column)/len(j)) if abs(v)>1e-12}


def hhl_target(matrix):
    # All eigenvalues lie exactly on the five-bit phase grid. The phase
    # register clears, and the flag-zero branch is A^{-1}|1>/2.
    values, vectors = np.linalg.eigh(matrix)
    np.testing.assert_allclose(values*8, np.rint(values*8), atol=1e-12)
    gain = np.minimum(.5/values, 1.)
    gain[np.isclose(values,.5)] = 1.
    return {str(flag)+f"{i:04b}"[::-1]:z
            for flag, coeff in enumerate((gain, np.sqrt(1-gain**2)))
            for i,z in enumerate(vectors @ (coeff*vectors[1,:]))}


def loader_target(name):
    if name == "conv":
        values = np.convolve([1,1],[.07,.35,.35,.2])
    else:
        angle = 2*np.pi*np.arange(256)/256
        values = 3+2*np.cos(angle)-np.sin(2*angle)
    return {f"{j:08b}"[::-1]:z for j,z in enumerate(values/np.linalg.norm(values))}


def case(name):
    if name in ("addition","comparator","chain"):
        return getattr(scaling, name)(12)
    if name == "subtract":
        s,c,_,_ = scaling.addition(12)
        s = s.replace("import qq_adder;", "import arithmetic.QQ_adder;").replace("adder_nocarry","subst_nocarry")
        c = c.replace("add_register","subtract_register")
        a, t = QuantumFloat(12), QuantumFloat(12)
        h(a)
        x(t[1])
        with invert():
            gidney_adder(a, t)
        ref = {f"{i:012b}"[::-1] + f"{(2-i)%4096:012b}"[::-1]: 1/64 for i in range(4096)}
        return s,c,(a,t),ref
    if name == "constant":
        # A nonuniform product input makes a shift of the register observable.
        s = """import arithmetic.CQ_adder;
def main(){
    a := 0:uint[12] as 𝔹^12;
    for j in [0..12){a[j] := rotY((j+1)*π/17,a[j]);}
    return cq_adder_zero[12](a,1371);
}"""
        c = """import cudaq, math
from cudaq_algorithms.primitives import add_constant
_BITS = """ + repr([int(i) for i in f"{1371:012b}"[::-1]]) + """
@cudaq.kernel
def add():
    a = cudaq.qvector(12)
    work = cudaq.qvector(12)
    carry = cudaq.qvector(1)
    for j in range(12):
        ry((j+1)*math.pi/17.0,a[j])
    add_constant(a,_BITS,work,carry)
def build_kernel():
    return add
def known_angles():
    return [j*math.pi/17 for j in range(1,13)]
"""
        a = QuantumFloat(12)
        amps = np.ones(1)
        for j in range(12):
            angle = (j+1)*np.pi/17
            ry(angle,a[j])
            amps = np.kron([np.cos(angle/2),np.sin(angle/2)],amps)
        gidney_adder(1371,a)
        return s,c,a,{f"{(i+1371)%4096:012b}"[::-1]:u for i,u in enumerate(amps)}
    if name == "register":
        s = (CU/"register_lt.slq").read_text().replace("5","7")
        c = (CU/"register_lt.py").read_text().replace("qvector(5)","qvector(7)")
        a,d = QuantumFloat(7),QuantumFloat(7)
        h(a)
        h(d)
        target = {f"{i:07b}"[::-1]+f"{j:07b}"[::-1]+str(int(i<j)):1/128
                  for i in range(128) for j in range(128)}
        return s,c,(a,d,uint_lt(a,d,gidney_adder)),target
    if name in ("qft","iqft"):
        s = (CU/"qft10.slq").read_text().replace("10","14")
        c = (CU/"qft10.py").read_text().replace("10","14").replace("range(5)","range(7)").replace("9-j","13-j").replace("1, 11","1, 15")
        a = QuantumFloat(14)
        for j in range(14):
            ry((j+1)*np.pi/11,a[j])
            rz((j+1)*np.pi/13,a[j])
        if name=="iqft":
            s=s.replace("return QFT(qs);","QFT(qs) := qs; return qs;")
            c=c.replace("import qft","import iqft").replace("    qft(q)\n","").replace("swap(q[j], q[13-j])","swap(q[j], q[13-j])\n    iqft(q)")
            with invert(): QFT(a)
        else:
            QFT(a)
        return s,c,a,fourier_target(name=="iqft")
    if name == "phase":
        s = (QR/"phase_slq.slq").read_text().replace("4","9").replace("π/9","π/4")
        c = (QR/"phase_cudaq.py").read_text().replace("qalloc(4)","qalloc(9)").replace("range(4)","range(9)")
        a = QuantumFloat(10)
        for i in range(9): h(a[i])
        x(a[9])
        mcp(np.pi/4,a)
        target = {f"{i:09b}"[::-1]+"1":np.exp(1j*np.pi/4*(i==511))/np.sqrt(512) for i in range(512)}
        return s,c,a,target
    if name in ("qpe","qae","hhl","conv","fourier"):
        s = (QR/(name+"_slq.slq")).read_text()
        p = (QR/(name+"_Q.py")).read_text()
        if name in ("qpe","qae"):
            old,n = (3,9) if name=="qpe" else (5,8)
            s=s.replace(f"uint[{old}] as 𝔹^{old}",f"uint[{n}] as 𝔹^{n}").replace(f"[0..{old})",f"[0..{n})")
            p=p.replace(f"PRECISION = {old}",f"PRECISION = {n}")
            if name=="qpe":
                s=s.replace("phase(π/4)","phase(π/7)")
                p=p.replace("p(np.pi / 4,","p(np.pi / 7,")
        if name=="hhl":
            mat=.75*np.eye(16)
            for j in range(4):
                mat[np.arange(16),np.arange(16)^(1<<j)]-=.0625
            s=s.split("def main()")[0]+f"""def main(){{
    A := {mat.tolist()} coerce (!ℝ^16)^16;
    system := 1:uint[4] as 𝔹^4;
    return HHL[2,5,1][4](A)(0:uint[6] as 𝔹^6,system);
}}"""
            return s,None,hhl_program(),hhl_target(mat)
        if name=="conv":
            s=s.replace("uint[2] as 𝔹^2","uint[8] as 𝔹^8").replace("convolution[2,3]","convolution[8,3]")
            p=p.replace("QuantumFloat(2)","QuantumFloat(8)")
        if name=="fourier":
            s=s.replace("loader[6,6]","loader[8,8]")
            p=p.replace("N_QUBITS = 6","N_QUBITS = 8")
        target = estimation_target(name) if name in ("qpe","qae") else loader_target(name)
        return s,None,module("wide_qr_"+name,p).build_program(),target
    from wide_models import models
    return models(name)


def export(name,s,c,q,rows):
    base=WORK/("wide_"+name)
    base.with_suffix(".slq").write_text(s)
    root = "import comparison." in s or "import arithmetic." in s or "import primitives." in s
    if root:
        silq = b.run([b.HQIR_EXECUTABLE,"--silq-compiler",b.SILQ_COMPILER,
                      str(base.with_suffix(".slq")),"-O2" if name=="fourier" else "-O3",
                      "--flatten","-R2",*b.HQIR_FLAGS,"--qasm"])
    else:
        silq = cu.export_silq(str(base))
    if name=="constant":
        silq=inline_carry(silq)
    yield "silq",silq
    width=rows["silq"][0]
    yield "qrisp",qrisp_export(name,q,width)
    if c:
        m=module(base.name,c)
        if name == "phase":
            from cudaq_trace_export import trace_to_qasm
            yield "cudaq",trace_to_qasm(m.build_kernel(),known_angles=[np.pi/4])
        elif name == "iqft":
            yield "cudaq",translated_iqft(base.name)
        elif hasattr(m,"build_kernels"):
            for component,program in b.export_cudaq_workflow(base.name).items():
                yield component,program
        else:
            func=b.export_cudaq if name in ("addition","subtract") or getattr(m,"USE_TRACE_EXPORT",False) else cu.export_cudaq
            asm=func(base.name)
            if name=="prepare":
                # PREPARE consumes angles in order. Printed CUDA-Q trace labels
                # can round several distinct parameters to the same number.
                import re
                angles=list(m.known_angles())
                assert len(angles)==asm.count("ry(")
                it=iter(angles)
                def restore(match):
                    angle=float(next(it))
                    if abs(float(match[1])-angle)>0.002:
                        raise ValueError("Unexpected PREPARE rotation order")
                    return f"ry({angle!r})"
                asm=re.sub(r"ry\(([^)]+)\)",restore,asm)
                from matched_prepare import check_trace
                check_trace(asm,angles)
            yield "cudaq",asm


def inline_carry(source):
    """Expand the HQIR local carry subroutine for qasmviz, preserving every gate."""
    import re
    match=re.search(r"^def (\w+)\(qubit q0, qubit q1, qubit q2, qubit q3\) \{\n\tbit m0;\n(.*?)^\}",source,re.M|re.S)
    if not match:
        return source
    fn,body=match.groups()
    names=[]
    def expand(m):
        names.append("carrybit"+str(len(names)))
        raw=body.replace("m0",names[-1])
        for i,wire in enumerate(m.group(1).split(", ")):
            raw=raw.replace("q"+str(i),wire)
        return raw
    rest=re.sub(r"^"+fn+r"\((.*?)\);",expand,source[match.end():],flags=re.M)
    return source[:match.start()]+"".join(f"bit {x};\n" for x in names)+rest


def synthesis_input(qasm):
    return b.lower_multi_controlled(
        b.canonicalize_symmetric_gates(b.normalize_signed_controls(qasm)))


def toolchain():
    """Use actual checkout IDs. Never substitute a revision from an earlier run."""
    def revision(path):
        directory = Path(path).resolve().parent
        try:
            def git(*args):
                return subprocess.check_output(["git","-C",str(directory),*args],
                                               stderr=subprocess.DEVNULL,text=True).strip()
            head = git("rev-parse", "HEAD")
            return head + ("-modified" if git("status", "--porcelain", "-uno") else "")
        except (OSError, subprocess.CalledProcessError):
            return "unknown"
    def algorithms_revision():
        origin = Path(importlib.util.find_spec("cudaq_algorithms").origin).resolve()
        if (origin.parents[2] / ".git").exists():
            return revision(origin)
        try:
            dist = importlib.metadata.distribution("cudaq-algorithms")
            direct = json.loads(dist.read_text("direct_url.json") or "{}")
            return direct.get("vcs_info", {}).get("commit_id", dist.version)
        except importlib.metadata.PackageNotFoundError:
            return "unknown"
    if b.HQIR_FLAGS != cu.HQIR_FLAGS or b.EPSILON != cu.EPSILON:
        raise ValueError("Inconsistent exporter flags or synthesis tolerance")
    return {
        "Silq": revision(shutil.which(b.SILQ_COMPILER) or b.SILQ_COMPILER),
        "HQIR-RS": revision(shutil.which(b.HQIR_EXECUTABLE) or b.HQIR_EXECUTABLE),
        "qasmviz": revision(shutil.which("qasmviz")),
        "CUDA-Q Algorithms": algorithms_revision(),
        "Qrisp": importlib.metadata.version("qrisp"),
        "CUDA-Q": importlib.metadata.version("cudaq"),
    }


def run(name):
    print("Start",name)
    result=WORK/(name+".json")
    result.unlink(missing_ok=True)
    s,c,q,target=case(name)
    versions = toolchain()
    rows,states,report = {},{},{}
    for k,qasm in export(name,s,c,q,rows):
        path=WORK/f"{name}_{k}.qasm"
        path.write_text(qasm)
        adaptive_lookup = name == "lookup" and k == "silq"
        if adaptive_lookup:
            normalized = synthesis_input(qasm)
            m = cu.qroam_metrics(normalized)
        else:
            m = b.common_metrics(qasm)
        (WORK/f"{name}_{k}.cost").write_text(json.dumps(m))
        print(k,m["width"],m["depth"],m["t-count"],m.get("t-depth"),m.get("depth-bounds",{}).get("t-depth"))
        try:
            rows[k]=metrics(m)
        except ValueError:
            rows[k]=[m["width"],m["depth"],m["t-count"],None]
        if adaptive_lookup:
            from cudaq_comp.verify_states import simulate_dynamic_silq
            from test_lookup_export import verify_lookup
            dump = b.run(["qasmviz","--clifford-t","--eps",str(b.EPSILON),"--opt","3",
                          "--no-cost","--dump"], stdin=normalized)
            report["all_branches"] = {basis:verify_lookup(src)
                                      for basis,src in (("hqir",qasm),("clifford_t",dump))}
            states[k]=simulate_dynamic_silq(WORK/"wide_lookup.slq")
        elif name in ("qsp","inv") and k not in ("silq","qrisp"):
            from wide_models import phase_sensitive
            states[k]=phase_sensitive(path)
        else:
            states[k]=v.simulate(path,prefer_explicit_lowering=k in ("silq","qrisp"))
        if name in ("addition","subtract"):
            # These circuits are already exact. Verify that synthesis preserves
            # the carry uncomputation and all 4096 terms of the expected output.
            normalized = synthesis_input(qasm)
            lowered = WORK / f"{name}_{k}_checked.qasm"
            lowered.write_text(b.run(["qasmviz","--clifford-t","--eps",str(b.EPSILON),
                                      "--opt","3","--no-cost","--dump"],stdin=normalized))
            obs,w = v.remove_clean_zero_qubits(v.simulate(lowered))
            err = v.state_error(target,obs,tuple(range(len(w))))
            if not err < 1e-8:
                raise ValueError(f"Arithmetic synthesis mismatch in {name} {k}")
            report.setdefault("synthesized_errors",{})[k] = err
        print("state",len(states[k]), v.remove_clean_zero_qubits(states[k])[1])
    if name in ("conv","fourier"):
        n=8
        for k in states:
            start=int(k=="silq" and name=="conv")
            raw,_=v.raw_zero_branch(states[k],tuple(range(start,start+n)))
            states[k],report[k+"_probability"]=v.normalize_state(raw)
    if name in ("addition","comparator","subtract","constant","register","chain",
                "lookup","prepare","select","slater","givens","pauli","ising",
                "qft","iqft","phase","hhl","qpe","qae","conv","fourier"):
        for k,state in states.items():
            if name in ("conv","fourier"):
                obs,w = state,range(8)
            else:
                obs,w=v.remove_clean_zero_qubits(state)
            if target is None:
                raise ValueError(f"{name} is missing its reference state")
            if len(w)!=len(next(iter(target))): raise ValueError("wire count")
            perm=list(range(len(w)))
            if name in ("qpe","qae") and k=="qrisp":
                perm=perm[1:]+[0]
            if k=="qrisp" and name=="hhl":perm=perm[4:]+perm[:4]
            if k=="cudaq" and name=="select":perm=[2,1,0]+perm[3:]
            if k=="qrisp" and name=="select":perm=perm[6:]+perm[:6]
            err=v.state_error(target,obs,tuple(perm))
            print(k,err)
            if not err<1e-8: raise ValueError("amplitude mismatch")
            report[k]=err
    else:
        from wide_models import verify
        verify(name,states,target,report,rows)
    payload = dict(metrics=rows,checks=report,versions=versions,flags=b.HQIR_FLAGS,
                   epsilon=b.EPSILON,
                   qrisp_workspace=json.loads((WORK/f"{name}.workspace").read_text()))
    if name=="prepare":
        from matched_prepare import check_controls
        print("Qrisp controlled Ry error", check_controls())
        payload.update(matched_tree=True, qrisp_controls="split")
    result.write_text(json.dumps(payload,indent=2))


if __name__=="__main__":
    run(sys.argv[1])
