"""Expected critical path on an ideal MBU circuit, using an ordered decision diagram."""
from functools import lru_cache
from fractions import Fraction
import re


def propagate(dump):
    # Edges carry a depth offset. Factor out the smaller child offset so that
    # two subgraphs differing by an additive constant share the same node.
    nodes = [(-1, None, None)]
    ids = {}

    def decision(var, lo, hi):
        if lo == hi:
            return lo
        base = min(lo[1], hi[1])
        key = (var, (lo[0],lo[1]-base), (hi[0],hi[1]-base))
        if key not in ids:
            ids[key] = len(nodes)
            nodes.append(key)
        return ids[key],base

    def split(edge, var):
        top,lo,hi = nodes[edge[0]]
        if top < var:
            return edge,edge
        assert top == var
        return (lo[0],lo[1]+edge[1]),(hi[0],hi[1]+edge[1])

    def latest(a,b):
        if a[0]==b[0]:
            return a[0],max(a[1],b[1])
        if a[0]<b[0]:
            a,b=b,a
        node,d = maximum(a[0],b[0],b[1]-a[1])
        return node,d+a[1]

    @lru_cache(maxsize=200000)
    def maximum(i,j,offset):
        var=max(nodes[i][0],nodes[j][0])
        x,y=split((i,0),var)
        u,v=split((j,offset),var)
        return decision(var,latest(x,u),latest(y,v))

    def choose(var,lo,hi):
        if lo==hi:
            return lo
        top=max(nodes[lo[0]][0],nodes[hi[0]][0])
        if top<=var:
            return decision(var,split(lo,var)[0],split(hi,var)[1])
        a,b=split(lo,top)
        c,d=split(hi,top)
        return decision(top,choose(var,a,c),choose(var,b,d))

    clocks={}
    bits={}
    guard=None
    for line in map(str.strip,dump.splitlines()):
        if not line or line.startswith(("OPENQASM","include","bit ","qubit","gphase(")):
            continue
        if line=="}":
            assert guard is not None
            for w,before in saved.items():
                clocks[w]=choose(guard,before,clocks[w])
            guard=None
            continue
        if line.startswith("if"):
            assert guard is None
            guard,ready=bits[re.fullmatch(r"if \((mbu\d+)\) \{",line)[1]]
            saved={}
            continue
        wires=tuple(re.findall(r"\w+\[\d+\]",line))
        for w in wires:
            clocks.setdefault(w,(0,0))
        if "measure" in line:
            bit=line.split()[0]
            assert bit.startswith("mbu") and bit not in bits and guard is None
            bits[bit]=(len(bits),clocks[wires[0]])
            continue
        op=line.split()[0]
        assert op in ("t","tdg","cx","s","sdg","h","reset") and len(wires)==1+(op=="cx"),line
        if guard is not None:
            for w in wires:
                if w not in saved:
                    # Later uses must wait for this outcome even on the skipped arm.
                    saved[w]=clocks[w]=latest(clocks[w],ready)
        if op=="cx":
            i,j=wires
            clocks[i]=clocks[j]=latest(clocks[i],clocks[j])
        elif op in ("t","tdg"):
            node,c=clocks[wires[0]]
            clocks[wires[0]]=node,c+1
    assert guard is None
    last=(0,0)
    for edge in clocks.values():
        last=latest(last,edge)
    means=[Fraction(0)]
    for _,lo,hi in nodes[1:]:
        means.append((means[lo[0]]+lo[1]+means[hi[0]]+hi[1])/2)
    return means[last[0]]+last[1],len(bits)

import json
from extensions import b,ROOT
CACHE=ROOT/".wide_cache"

def fill(name,row):
    for k,m in row["metrics"].items():
        if m[3] is not None and row.get("mbu_mean",{}).get("framework")!=k:continue
        path=CACHE/f"{name}_{k}.qasm"
        bounds=json.loads(path.with_suffix(".cost").read_text())["depth-bounds"]["t-depth"]
        q=b.lower_multi_controlled(b.canonicalize_symmetric_gates(b.normalize_signed_controls(path.read_text())))
        dump=b.run(["qasmviz","--clifford-t","--eps",str(b.EPSILON),"--opt","3","--no-cost","--dump"],stdin=q)
        mean,count=propagate(dump)
        print(name, k, float(mean), count, bounds, flush=True)
        assert bounds["lower"] <= mean <= bounds["upper"]
        m[3]=float(mean)
        row["mbu_mean"]={"framework":k,"bounds":bounds,"bits":count,"exact_fraction":str(mean)}
    return row


if __name__=="__main__":
    import sys
    for name in sys.argv[1:]:
        path=CACHE/(name+".json")
        try:
            row=fill(name,json.loads(path.read_text()))
            path.write_text(json.dumps(row,indent=2))
        except Exception as exc:
            print(name,type(exc).__name__,str(exc)[:120],flush=True)
            raise
