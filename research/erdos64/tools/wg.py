# Weighted GHLM with one heavy edge: H 2-connected, every vertex except x,y degree >= 3, one edge f of weight w.
# Are there two x-y paths with weighted lengths differing by 1 or 2?  Exhaustive over geng, n given, w given.
import sys, itertools, subprocess, networkx as nx
from multiprocessing import Pool
W=int(sys.argv[1])
def job(g6):
    G=nx.from_graph6_bytes(g6.encode()); adj={v:list(G[v]) for v in G}; bad=[]
    low=[v for v in G if G.degree(v)<3]
    if len(low)>2: return bad
    for x,y in itertools.combinations(G.nodes(),2):
        if any(v not in (x,y) for v in low): continue
        # enumerate x-y paths once, record (len, set of edges)
        P=[]; st=[(x,1<<x,[])]
        while st:
            v,m,es=st.pop()
            for w in adj[v]:
                e=(min(v,w),max(v,w))
                if w==y: P.append(es+[e])
                elif not m>>w&1: st.append((w,m|1<<w,es+[e]))
        for f in G.edges():
            f=(min(f),max(f))
            s=sorted({len(p)+(W-1)*(f in p) for p in P})
            if not any(b-a in (1,2) for a,b in zip(s,s[1:])): bad.append((g6,x,y,f,s))
    return bad
if __name__=='__main__':
    for n in map(int,sys.argv[2:]):
        gs=subprocess.run(['nauty-geng','-Cq','-d2',str(n)],capture_output=True,text=True).stdout.split()
        B=[]
        with Pool(4) as p:
            for r in p.imap_unordered(job,gs,chunksize=32): B+=r
        print(f"w={W} n={n}: graphs {len(gs)}, bad {len(B)}",B[:3],flush=True)
