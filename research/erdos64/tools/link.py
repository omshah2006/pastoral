# Candidate inductive statement for the disjoint case of strong Statement G.
# H: k-connected, min degree >= 3. r: a vertex, N(r) = A u B (both nonempty). L: an edge not at r.
# Want two cycles through L and r that use one A-neighbour and one B-neighbour of r, lengths differing by 1 or 2.
# Args: k (connectivity), dr (restrict deg(r)==dr, 0 = any), others cubic? (c=1 means all vertices except r have degree 3), n...
import sys, itertools, subprocess, networkx as nx
from multiprocessing import Pool
P22=int(__import__('os').environ.get('P22','0'))
def job(a):
    g6,k,dr,cub=a
    G=nx.from_graph6_bytes(g6.encode())
    if nx.node_connectivity(G)<k: return []
    E=[tuple(sorted(e)) for e in G.edges()]
    cyc=[]
    for c in nx.simple_cycles(G):
        es=set(tuple(sorted(p)) for p in zip(c,c[1:]+c[:1])); m=len(c)
        nb={c[i]:(c[i-1],c[(i+1)%m]) for i in range(m)}
        cyc.append((m,es,nb))
    bad=[]
    for r in G:
        d=G.degree(r)
        if dr and d!=dr: continue
        if cub and any(G.degree(v)!=3 for v in G if v!=r): continue
        N=sorted(G[r])
        for t in range(1,2**(d-1)):
            if P22 and bin(t).count('1')!=2: continue
            A={N[i] for i in range(d) if t>>i&1}
            for L in E:
                if r in L: continue
                s=sorted({m for m,es,nb in cyc if L in es and r in nb and ((nb[r][0] in A)!=(nb[r][1] in A))})
                if not any(y-x in (1,2) for x,y in zip(s,s[1:])): bad.append((g6,r,sorted(A),L,s))
    return bad
if __name__=='__main__':
    k,dr,cub=map(int,sys.argv[1:4]); import os; P22=int(os.environ.get('P22','0'))
    for n in map(int,sys.argv[4:]):
        gs=subprocess.run(['nauty-geng','-Cq','-d3','-D4',str(n),'%d:%d'%((3*n+1)//2,(3*n+1)//2)] if cub else ['nauty-geng','-Cq','-d3',str(n)],capture_output=True,text=True).stdout.split()
        B=[]
        with Pool(4) as p:
            for r in p.imap_unordered(job,[(g,k,dr,cub) for g in gs],chunksize=16): B+=r
        print(f"k={k} dr={dr} cub={cub} n={n}: graphs {len(gs)}, bad {len(B)}, bad graphs {len(set(b[0] for b in B))}",B[:3],flush=True)
