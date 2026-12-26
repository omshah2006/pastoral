# R4c, generated directly. H 2-connected, x,y roots, every other vertex degree >= 3, H+xy 3-connected,
# ab an edge of H with a,b non-roots of degree exactly 3, G' = H - ab 2-connected.
# Claim: G' has two x-y paths whose lengths differ by 1 or 2. Also record how GHLM pairs in H sit relative to ab.
import sys, itertools, subprocess, networkx as nx
from multiprocessing import Pool
def d12s(s): s=sorted(s); return any(b-c in (1,2) for c,b in zip(s,s[1:]))
def job(g6):
    H=nx.from_graph6_bytes(g6.encode()); deg=dict(H.degree()); out=[0,0,[]]
    low=[v for v in H if deg[v]<3]
    if len(low)>2: return out
    for x,y in itertools.combinations(H.nodes(),2):
        if any(v not in (x,y) for v in low): continue
        K=H.copy(); K.add_edge(x,y)
        if nx.node_connectivity(K)<3: continue
        for a,b in H.edges():
            if a in (x,y) or b in (x,y) or deg[a]!=3 or deg[b]!=3: continue
            G=H.copy(); G.remove_edge(a,b)
            if not nx.is_biconnected(G): continue
            adj={v:list(G[v]) for v in G}; S=set(); st=[(x,1<<x,0)]
            while st:
                v,m,l=st.pop()
                for w in adj[v]:
                    if w==y: S.add(l+1)
                    elif not m>>w&1: st.append((w,m|1<<w,l+1))
            out[0]+=1
            if not d12s(S): out[1]+=1; out[2].append((g6,x,y,(a,b),sorted(S)))
    return out
if __name__=='__main__':
    for n in map(int,sys.argv[1:]):
        gs=subprocess.run(['nauty-geng','-Cq','-d2',str(n)],capture_output=True,text=True).stdout.split()
        T=F=0;X=[]
        with Pool(4) as p:
            for r in p.imap_unordered(job,gs,chunksize=64): T+=r[0];F+=r[1];X+=r[2]
        print(f"n={n}: R4c instances {T}, failures {F}",X[:4],flush=True)
