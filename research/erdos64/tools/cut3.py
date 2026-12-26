# (1) single-edge G2: 2-connected cubic G, edge e: do cycles through e have two lengths differing by 1 or 2?
# (2) count cyclically 4-edge-connected graphs among 3-connected cubic graphs.
# (3) split case of the cyclic 3-edge-cut reduction: L in X, R in Y. A_ij = lengths of t_i-t_j paths inside X through L,
#     B_ij likewise in Y through R. Condition C1: some pair {i,j} has A_ij with a difference 1 or 2 and B_ij nonempty, or vice versa.
import sys, itertools, subprocess, networkx as nx
from multiprocessing import Pool
def d12(s): s=sorted(s); return any(b-a in (1,2) for a,b in zip(s,s[1:]))
def paths(adj,allowed,x,y,L):
    out=set(); st=[(x,frozenset([x]),0,False)]
    while st:
        v,seen,l,u=st.pop()
        for w in adj[v]:
            if w not in allowed: continue
            uu=u or {v,w}==set(L)
            if w==y:
                if uu: out.add(l+1)
            elif w not in seen: st.append((w,seen|{w},l+1,uu))
    return out
def job(g6):
    G=nx.from_graph6_bytes(g6.encode()); n=G.number_of_nodes()
    adj={v:set(G[v]) for v in G}; E=[tuple(sorted(e)) for e in G.edges()]
    # (1)
    se_bad=0
    lens={e:set() for e in E}
    for c in nx.simple_cycles(G):
        for p in zip(c,c[1:]+c[:1]): lens[tuple(sorted(p))].add(len(c))
    for e in E:
        if not d12(lens[e]): se_bad+=1
    k3=nx.node_connectivity(G)>=3
    if not k3: return se_bad,None,0,0,[]
    # nontrivial 3-edge cuts: each side has >=2 vertices (then each side contains a cycle in a 3-connected cubic graph)
    cuts=[]
    for T in itertools.combinations(E,3):
        H=G.copy(); H.remove_edges_from(T)
        cc=list(nx.connected_components(H))
        if len(cc)==2 and min(len(c) for c in cc)>=2:
            X,Y=cc
            if all((a in X)!=(b in X) for a,b in T): cuts.append((T,X,Y))
    c4=len(cuts)==0
    tot=fail=0; F=[]
    for T,X,Y in cuts:
        tx=[a if a in X else b for a,b in T]; ty=[a if a in Y else b for a,b in T]
        EX=[e for e in E if e[0] in X and e[1] in X]; EY=[e for e in E if e[0] in Y and e[1] in Y]
        for L in EX:
            A={(i,j):paths(adj,X,tx[i],tx[j],L) for i,j in itertools.combinations(range(3),2)}
            for R in EY:
                B={(i,j):paths(adj,Y,ty[i],ty[j],R) for i,j in itertools.combinations(range(3),2)}
                tot+=1
                if not any((d12(A[p]) and B[p]) or (d12(B[p]) and A[p]) for p in A):
                    fail+=1; F.append((g6,T,L,R,{p:(sorted(A[p]),sorted(B[p])) for p in A}))
    return se_bad,c4,tot,fail,F[:2]
if __name__=='__main__':
    for n in map(int,sys.argv[1:]):
        gs=subprocess.run(['nauty-geng','-Cq','-d3','-D3',str(n)],capture_output=True,text=True).stdout.split()
        SE=0;N3=0;C4=0;TOT=0;FA=0;FF=[]
        with Pool(4) as p:
            for se,c4,tot,fail,F in p.imap_unordered(job,gs,chunksize=4):
                SE+=se
                if c4 is not None: N3+=1; C4+=c4; TOT+=tot; FA+=fail; FF+=F
        print(f"n={n}: 2-conn cubic {len(gs)}, single-edge failures {SE}; 3-conn {N3}, cyclically 4-edge-connected {C4}; split cases {TOT}, not settled by C1 {FA}",FF[:2],flush=True)
