# Claim V: V(G;L,R) (weightings mod p constant on cycles through L and R) = span of 1_L, 1_R and the 3-edge cuts that
# contain L or R or separate them (each met exactly twice by every such cycle). Test p=3,5 (and p=2 for information).
import sys, itertools, subprocess, networkx as nx
from multiprocessing import Pool
from lemW import rank
def job(g6):
    G=nx.from_graph6_bytes(g6.encode())
    if nx.node_connectivity(G)<3: return None
    E=[tuple(sorted(e)) for e in G.edges()]; ix={e:i for i,e in enumerate(E)}; m=len(E)
    cyc=[]
    for c in nx.simple_cycles(G):
        s=0
        for a,b in zip(c,c[1:]+c[:1]): s|=1<<ix[tuple(sorted((a,b)))]
        cyc.append(s)
    cuts=[]
    for t in itertools.combinations(range(m),3):
        H=G.copy(); H.remove_edges_from(E[i] for i in t)
        if not nx.is_connected(H):
            comp=set(next(nx.connected_components(H))); cuts.append((t,comp))
    res=[]
    for i,j in itertools.combinations(range(m),2):
        M=(1<<i)|(1<<j); cs=[s for s in cyc if s&M==M]
        rows=[[((s>>t)&1)-((cs[0]>>t)&1) for t in range(m)] for s in cs[1:]]
        gens=[[int(t==i) for t in range(m)],[int(t==j) for t in range(m)]]
        for t,X in cuts:
            if i in t or j in t or (E[i][0] in X)!=(E[j][0] in X):
                mask=sum(1<<z for z in t)
                assert all(bin(s&mask).count('1')==2 for s in cs)
                gens.append([int(z in t) for z in range(m)])
        sh=set(E[i])&set(E[j])
        if sh:
            v=sh.pop(); third=[z for z in range(m) if v in E[z] and z not in (i,j)][0]
            gens.append([int(z==third) for z in range(m)])
        for p in (3,5):
            d=m-rank(rows,p); s=rank(gens,p)
            res.append((p,d==s,d,s,E[i],E[j],bool(set(E[i])&set(E[j]))))
    return g6,res
if __name__=='__main__':
    for n in map(int,sys.argv[1:]):
        gs=subprocess.run(['nauty-geng','-cq','-d3','-D3',str(n)],capture_output=True,text=True).stdout.split()
        T=0;bad=[]
        with Pool(4) as pool:
            for r in pool.imap_unordered(job,gs):
                if r:
                    T+=len(r[1]); bad+=[(r[0],)+x for x in r[1] if not x[1]]
        print(f"n={n}: tests {T}, Claim V failures {len(bad)}",bad[:4],flush=True)
