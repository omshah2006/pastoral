# For each 3-connected cubic G and edges L,R: is there one cycle D (avoiding L,R) whose single-segment intersections s with
# cycles C through L,R satisfy gcd over pairs/all of {2s-|D|} in {1,2}?   Also G+: two such cycles with lengths differing by 1 or 2.
import sys, itertools, math, subprocess, networkx as nx
from multiprocessing import Pool
def job(g6):
    G=nx.from_graph6_bytes(g6.encode())
    if nx.node_connectivity(G)<3: return None
    E=[tuple(sorted(e)) for e in G.edges()]; ix={e:i for i,e in enumerate(E)}; m=len(E)
    cyc=[]
    for c in nx.simple_cycles(G):
        s=0;v=0
        for a,b in zip(c,c[1:]+c[:1]): s|=1<<ix[tuple(sorted((a,b)))]; v|=1<<a
        cyc.append((s,v,len(c)))
    cyc.sort(key=lambda t:t[2])
    ns=set()   # nonseparating induced cycles
    for s,v,l in cyc:
        S=[x for x in G if v>>x&1]
        H=G.subgraph([x for x in G if not v>>x&1])
        if G.subgraph(S).number_of_edges()==l and len(H) and nx.is_connected(H): ns.add(s)
    bad=[];badns=[];badp=[];mx=0;bad01=[]
    for i,j in itertools.combinations(range(m),2):
        M=(1<<i)|(1<<j); cs=[t for t in cyc if t[0]&M==M]
        ls=sorted({t[2] for t in cs})
        if not any(b-a in(1,2) for a in ls for b in ls): badp.append((g6,E[i],E[j],ls))
        best=False;bn=False;b1=False
        for s,v,l in cyc:
            if s&M: continue
            g=0; segs=set()
            for cs_,cv,cl in cs:
                e=bin(cs_&s).count('1'); 
                if e and bin(cv&v).count('1')==e+1: g=math.gcd(g,abs(2*e-l)); segs.add(e); segs.add(l-e)
            if g in(1,2):
                if not best: best=True; mx=max(mx,l)
                if s in ns: bn=True
                if any(x+1 in segs for x in segs): b1=True
            if bn and b1: break
        if not best: bad.append((g6,E[i],E[j]))
        if not bn: badns.append((g6,E[i],E[j]))
        if not b1: bad01.append((g6,E[i],E[j]))
    return m*(m-1)//2,bad,badns,badp,mx,bad01
if __name__=='__main__':
    for n in map(int,sys.argv[1:]):
        gs=subprocess.run(['nauty-geng','-cq','-d3','-D3',str(n)],capture_output=True,text=True).stdout.split()
        T=0;B=[];N=[];Pp=[];mx=0;O=[]
        with Pool(4) as pool:
            for r in pool.imap_unordered(job,gs):
                if r: T+=r[0];B+=r[1];N+=r[2];Pp+=r[3];mx=max(mx,r[4]);O+=r[5]
        print(f"n={n} pairs={T} | no single D: {len(B)} {B[:3]} | none nonseparating: {len(N)} {N[:2]} | no D with s,s+1: {len(O)} | no two lengths differing by 1 or 2: {len(Pp)} {Pp[:2]} | largest min D {mx}",flush=True)
