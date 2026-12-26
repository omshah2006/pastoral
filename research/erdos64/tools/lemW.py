# Lemma W test. G 3-connected cubic, L,R distinct edges. V = {w: E->F_p : w(C) is the same for every cycle C through L and R}.
# Claim (p odd): V is spanned by: 1_L, 1_R, and for each end z of L or R, the indicator of the edges at z other than L,R
# (for adjacent L,R sharing v: the third edge at v). i.e. dim V = 6 (disjoint) or 5 (adjacent).
import sys, itertools, math, networkx as nx
from multiprocessing import Pool
def rank(rows,p):
    piv={}
    for r in rows:
        r=[a%p for a in r]
        for c in sorted(piv):
            if r[c]:
                f=r[c]; q=piv[c]; r=[(a-f*b)%p for a,b in zip(r,q)]
        c=next((i for i,a in enumerate(r) if a),None)
        if c is None: continue
        inv=pow(r[c],-1,p); piv[c]=[a*inv%p for a in r]
    return len(piv)
def job(g6):
    G=nx.from_graph6_bytes(g6.encode())
    if nx.node_connectivity(G)<3: return None
    E=[tuple(sorted(e)) for e in G.edges()]; ix={e:i for i,e in enumerate(E)}
    cyc=[]
    for c in nx.simple_cycles(G):
        s=0
        for a,b in zip(c,c[1:]+c[:1]): s|=1<<ix[tuple(sorted((a,b)))]
        cyc.append(s)
    out=[]
    for i,j in itertools.combinations(range(len(E)),2):
        M=(1<<i)|(1<<j); cs=[s for s in cyc if s&M==M]
        adj=bool(set(E[i])&set(E[j])); want=5 if adj else 6
        g=0
        for s in cs: g=math.gcd(g,abs(bin(s).count('1')-bin(cs[0]).count('1')))
        # reduce cs rows: differences
        rows=[[((s>>t)&1)-((cs[0]>>t)&1) for t in range(len(E))] for s in cs[1:]]
        dims=tuple(len(E)-rank(rows,p) for p in ((3,5) if len(E)<=18 else (3,)))
        out.append((adj,g,all(d==want for d in dims),dims,E[i],E[j]))
    return g6,len(E),out
if __name__=='__main__':
    import subprocess
    for n in map(int,sys.argv[1:]):
        gs=subprocess.run(['nauty-geng','-cq','-d3','-D3',str(n)],capture_output=True,text=True).stdout.split()
        N=P=0; badw=[]; badg=[]
        with Pool(4) as pool:
            for r in pool.imap_unordered(job,gs):
                if not r: continue
                N+=1
                for (adj,g,ok,d,e,f) in r[2]:
                    P+=1
                    if not ok: badw.append((r[0],adj,d,e,f))
                    if g not in (1,2): badg.append((r[0],adj,g,e,f))
        print(f"n={n}: 3-connected {N}, pairs {P}, Lemma W failures {len(badw)}, gcd not 1/2: {len(badg)}",badw[:3],badg[:3],flush=True)
