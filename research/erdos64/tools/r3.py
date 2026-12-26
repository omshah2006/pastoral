# Rooted two-path test. G 2-connected; S = set of vertices allowed degree < 3 (x, y, plus optional z).
# Question: are there two x-y paths whose lengths differ by 1 or 2?  mode 2: only x,y low degree (GHLM k=2). mode 3: one extra low vertex z.
import sys, itertools, subprocess, networkx as nx
from multiprocessing import Pool
def plens(G,x,y):
    out=set(); n=G.number_of_nodes()
    st=[(x,1<<x,0)]
    adj={v:list(G[v]) for v in G}
    while st:
        v,m,l=st.pop()
        for w in adj[v]:
            if w==y: out.add(l+1)
            elif not m>>w&1: st.append((w,m|1<<w,l+1))
    return sorted(out)
def ok(s): return any(b-a in (1,2) for a,b in zip(s,s[1:]))
def job(args):
    g6,mode=args
    G=nx.from_graph6_bytes(g6.encode()); bad=[]
    low=[v for v in G if G.degree(v)<3]
    if len(low)>mode: return bad
    for x,y in itertools.combinations(G.nodes(),2):
        rest=[v for v in low if v not in (x,y)]
        if len(rest)>mode-2: continue
        if not ok(plens(G,x,y)): bad.append((g6,x,y,rest,plens(G,x,y)))
    return bad
if __name__=='__main__':
    mode=int(sys.argv[1])
    for n in map(int,sys.argv[2:]):
        gs=subprocess.run(['nauty-geng','-Cq','-d2',str(n)],capture_output=True,text=True).stdout.split()
        B=[]
        with Pool(4) as p:
            for r in p.imap_unordered(job,[(g,mode) for g in gs],chunksize=64): B+=r
        print(f"mode {mode} n={n}: graphs {len(gs)}, bad {len(B)}",B[:4],flush=True)
