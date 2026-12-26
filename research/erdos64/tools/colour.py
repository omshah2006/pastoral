# Test: G 3-connected cubic, D cycle avoiding L,R with B=G-V(D) 2-connected and D induced, L,R in B. w_i = neighbour of v_i in B.
# feasible(i,j): B has a w_i-w_j path through L and R.
# (1) infeasibility graph is a disjoint union of complete bipartite graphs (so 2-colourable, same colour => feasible)
# (2) gcd of length differences through L,R is a power of two (0 not allowed)   (3) q=4 pattern: m%4==0 and feasible iff same parity
# (4) pairs L,R with no cycle C through them disjoint from another cycle
import sys, itertools, math, subprocess, networkx as nx
from multiprocessing import Pool
def comps(adj,V):
    seen=set();out=[]
    for v in V:
        if v in seen: continue
        st=[v];c={v}
        while st:
            x=st.pop()
            for y in adj[x]:
                if y not in c:c.add(y);st.append(y)
        seen|=c;out.append(c)
    return out
def job(a):
    g6,no4=a
    G=nx.from_graph6_bytes(g6.encode())
    if nx.node_connectivity(G)<3: return None
    cyc=list(nx.simple_cycles(G))
    if no4 and any(len(c)==4 for c in cyc): return None
    E=[tuple(sorted(e)) for e in G.edges()]
    r=dict(g=1,conf=0,bad1=0,bad2=0,pat4=0,pairs=0,nod=0,ex=[])
    es=[(frozenset(tuple(sorted(p)) for p in zip(c,c[1:]+c[:1])),frozenset(c)) for c in cyc]
    has=set(); 
    vs=[(e,v) for e,v in es]
    allv=[v for _,v in es]
    for e,v in es:
        if len(G)-len(v)<3: continue
        if any(not(v&u) for u in allv):
            for p in itertools.combinations(sorted(e),2): has.add(p)
    allp=set(itertools.combinations(sorted(E),2)); r['pairs']=len(allp); miss=allp-has; r['nod']=len(miss)
    if miss: r['ex']=[(g6,)+min(miss)]
    for c in cyc:
        m=len(c); S=set(c)
        if len(G)-m<3 or G.subgraph(S).number_of_edges()!=m: continue
        B=G.subgraph(set(G)-S).copy()
        if not nx.is_biconnected(B): continue
        w=[next(x for x in G[v] if x not in S) for v in c]
        BE=[tuple(sorted(e)) for e in B.edges()]
        feas={}
        for i,j in itertools.combinations(range(m),2):
            f=set()
            for p in nx.all_simple_paths(B,w[i],w[j]):
                pe=sorted(tuple(sorted(q)) for q in zip(p,p[1:])); f.update(itertools.combinations(pe,2))
            feas[i,j]=f
        for LR in itertools.combinations(sorted(BE),2):
            r['conf']+=1
            adj={i:set() for i in range(m)}
            for (i,j),f in feas.items():
                if LR not in f: adj[i].add(j);adj[j].add(i)
            ok=True
            for K in comps(adj,range(m)):
                x=min(K); 
                if len(K)==1: continue
                Y=adj[x]; X=K-Y
                if any(adj[u]!=Y for u in X) or any(adj[u]!=X for u in Y): ok=False
            if not ok: r['bad1']+=1; r['ex'].append(('BAD1',g6,c,LR))
            ls=[len(v) for e,v in es if LR[0] in e and LR[1] in e]
            g=0
            for l in ls: g=math.gcd(g,l-ls[0])
            if g==0 or g&(g-1): r['bad2']+=1; r['ex'].append(('BAD2',g6,c,LR,g))
            if m%4==0 and all(((j-i)%2==0)==(LR in f) for (i,j),f in feas.items()): r['pat4']+=1
    return r
if __name__=='__main__':
    no4=sys.argv[1]=='1'
    for n in map(int,sys.argv[2:]):
        gs=subprocess.run(['nauty-geng','-cq','-d3','-D3']+(['-f'] if no4 else [])+[str(n)],capture_output=True,text=True).stdout.split()
        T=dict(g=0,conf=0,bad1=0,bad2=0,pat4=0,pairs=0,nod=0);ex=[]
        with Pool(4) as pool:
            for r in pool.imap_unordered(job,[(g,no4) for g in gs]):
                if r:
                    for k in T:T[k]+=r[k]
                    ex+=r['ex']
        print("no4" if no4 else "all","n",n,T,[x for x in ex if str(x[0]).startswith('BAD')][:2],"no disjoint D e.g.",[x for x in ex if not str(x[0]).startswith('BAD')][:2],flush=True)
