# Reducibility of 3-edge-cut pieces in a minimal Erdős–Gyárfás counterexample.
# Piece Y with three attachment points (cut edges e1,e2,e3 land on t1,t2,t3; repeats allowed). Profile: S_ij = lengths of
# t_i-t_j paths inside Y (0 if t_i = t_j). If Y' is smaller, has no power-of-two cycle, satisfies degree >= 3 counting
# attachments, and S'_ij is a subset of S_ij for all pairs (under some matching of the cut edges), then replacing Y by Y'
# gives a smaller graph with min degree >= 3 and no power-of-two cycle: crossing cycles use exactly two cut edges, so their
# lengths in G' are lengths of crossing cycles of G. So a minimal counterexample has no such Y.
# Y here: H - y for H a 3-connected cubic graph (the general cubic piece across a cyclic 3-edge cut), Y itself power-of-two free.
import sys, itertools, subprocess, networkx as nx, pickle, os
P2={4,8,16,32,64}
def plens(adj,s,t):
    if s==t: return frozenset([0])
    out=set(); st=[(s,1<<s,0)]
    while st:
        v,m,l=st.pop()
        for w in adj[v]:
            if w==t: out.add(l+1)
            elif not m>>w&1: st.append((w,m|1<<w,l+1))
    return frozenset(out)
def p2free(G):
    return not any(len(c) in P2 for c in nx.simple_cycles(G))
def profile(G,T):
    adj={v:list(G[v]) for v in G}
    return (plens(adj,T[0],T[1]),plens(adj,T[0],T[2]),plens(adj,T[1],T[2]))
PERMS=[(0,1,2),(0,2,1),(1,0,2),(1,2,0),(2,0,1),(2,1,0)]
def permprof(p,perm):
    # profile under relabelling terminals: pair (a,b) -> index
    idx={(0,1):0,(0,2):1,(1,2):2}
    def S(a,b): a,b=min(a,b),max(a,b); return p[idx[(a,b)]]
    a,b,c=perm
    return (S(a,b),S(a,c),S(b,c))
def library(maxn):
    fn=f'/tmp/claude-0/s/703812852108/scratchpad/lib3_{maxn}.pkl'
    if os.path.exists(fn): return pickle.load(open(fn,'rb'))
    L=[]
    for n in range(1,maxn+1):
        gs=subprocess.run(['nauty-geng','-cq',str(n)],capture_output=True,text=True).stdout.split()
        for g6 in gs:
            G=nx.from_graph6_bytes(g6.encode())
            if not p2free(G): continue
            for T in itertools.combinations_with_replacement(range(n),3):
                if any(G.degree(v)+T.count(v)<3 for v in G): continue
                L.append((n,G.number_of_edges(),g6,T,profile(G,T)))
    pickle.dump(L,open(fn,'wb')); return L
def job(a):
    g6,LIB=a
    H=nx.from_graph6_bytes(g6.encode())
    if nx.node_connectivity(H)<3: return []
    res=[]
    for y in H:
        Y=H.copy(); T=tuple(Y[y]); Y.remove_node(y)
        if not p2free(Y): continue
        p=profile(Y,T); nY=Y.number_of_nodes()
        red=None
        for (n,m,lg,LT,lp) in LIB:
            if n>=nY: break
            for perm in PERMS:
                q=permprof(lp,perm)
                if all(q[i]<=p[i] for i in range(3)): red=(lg,LT); break
            if red: break
        res.append((g6,y,nY,red,[sorted(s) for s in p]))
    return res
if __name__=='__main__':
    maxlib=int(sys.argv[1]); LIB=sorted(library(maxlib)); print('library pieces',len(LIB),flush=True)
    from multiprocessing import Pool
    for n in map(int,sys.argv[2:]):
        gs=subprocess.run(['nauty-geng','-cq','-d3','-D3',str(n)],capture_output=True,text=True).stdout.split()
        tot=0; irr=[]
        with Pool(4) as pool:
            for r in pool.imap_unordered(job,[(g,LIB) for g in gs],chunksize=2):
                for o in r:
                    tot+=1
                    if o[3] is None: irr.append(o)
        print(f"H n={n}: power-of-two-free pieces Y=H-y {tot}, irreducible by library (<= {maxlib} vertices) {len(irr)}",[ (o[0],o[1],o[4]) for o in irr[:3]],flush=True)
