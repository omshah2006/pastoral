# R3 core instances: G 2-connected, (G with z suppressed)+xy 3-connected, z non-root of degree 2 with non-root degree-3 neighbours z1,z2 (z1z2 not an edge),
# all other non-roots degree >= 3. Classify by which pairs give the difference 1 or 2:
#  A = two paths avoiding z; T = two paths through z; X = only a cross pair (one through z, one avoiding).
import sys, itertools, subprocess, networkx as nx
from multiprocessing import Pool
def d12(a,b): return any(0<abs(p-q)<=2 for p in a for q in b)
def d12s(a): s=sorted(a); return any(b-c in (1,2) for c,b in zip(s,s[1:]))
def job(g6):
    G=nx.from_graph6_bytes(g6.encode()); adj={v:list(G[v]) for v in G}; out=[]
    deg=dict(G.degree())
    for z in G:
        if deg[z]!=2: continue
        z1,z2=adj[z]
        if G.has_edge(z1,z2) or deg[z1]!=3 or deg[z2]!=3: continue
        for x,y in itertools.combinations(G.nodes(),2):
            if z in (x,y) or z1 in (x,y) or z2 in (x,y): continue
            if any(deg[v]<3 for v in G if v not in (x,y,z)): continue
            H=G.copy(); H.remove_node(z); H.add_edge(z1,z2); H.add_edge(x,y)
            if nx.node_connectivity(H)<3: continue
            A=set();T=set(); st=[(x,1<<x,0)]
            while st:
                v,m,l=st.pop()
                for w in adj[v]:
                    if w==y: (T if m>>z&1 else A).add(l+1)
                    elif not m>>w&1: st.append((w,m|1<<w,l+1))
            cls='A' if d12s(A) else ('T' if d12s(T) else ('X' if d12(A,T) else 'BAD'))
            out.append((cls,g6,x,y,z,sorted(A),sorted(T)))
    return out
if __name__=='__main__':
    for n in map(int,sys.argv[1:]):
        gs=subprocess.run(['nauty-geng','-Cq','-d2',str(n)],capture_output=True,text=True).stdout.split()
        C={};ex={}
        with Pool(4) as p:
            for r in p.imap_unordered(job,gs,chunksize=64):
                for o in r:
                    C[o[0]]=C.get(o[0],0)+1; ex.setdefault(o[0],[]).append(o[1:])
        print(f"n={n}: core instances by class {C}; X examples {ex.get('X',[])[:4]}",flush=True)
