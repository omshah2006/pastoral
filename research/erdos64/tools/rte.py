# Rooted through-edge lemma, strong form. G 3-connected cubic, y a vertex, L an edge not at y, {f,g} two edges at y.
# Cycles through L, f, g: either none, or two lengths differing by 1 or 2?  Also the weak form: some pair {f,g} works.
import sys, itertools, subprocess, networkx as nx
from multiprocessing import Pool
def d12(s): s=sorted(s); return any(b-a in (1,2) for a,b in zip(s,s[1:]))
def job(g6):
    G=nx.from_graph6_bytes(g6.encode())
    if nx.node_connectivity(G)<3: return None
    E=[tuple(sorted(e)) for e in G.edges()]; ix={e:i for i,e in enumerate(E)}
    C=[]
    for c in nx.simple_cycles(G):
        C.append((len(c),frozenset(ix[tuple(sorted(p))] for p in zip(c,c[1:]+c[:1]))))
    strong=weak=tot=0; ex=[]
    for y in G:
        F=[ix[tuple(sorted((y,w)))] for w in G[y]]
        for L in range(len(E)):
            if y in E[L]: continue
            tot+=1; good=0
            for f,g in itertools.combinations(F,2):
                s={l for l,es in C if L in es and f in es and g in es}
                if s and not d12(s): strong+=1; ex.append((g6,y,E[L],E[f],E[g],sorted(s)))
                if d12(s): good=1
            if not good: weak+=1
    return tot,strong,weak,ex[:2]
if __name__=='__main__':
    for n in map(int,sys.argv[1:]):
        gs=subprocess.run(['nauty-geng','-Cq','-d3','-D3',str(n)],capture_output=True,text=True).stdout.split()
        T=S=W=0;X=[]
        with Pool(4) as p:
            for r in p.imap_unordered(job,gs,chunksize=4):
                if r: T+=r[0];S+=r[1];W+=r[2];X+=r[3]
        print(f"n={n}: (y,L) cases {T}, strong-form failures (nonempty pair, no difference 1 or 2) {S}, weak-form failures {W}",X[:3],flush=True)
