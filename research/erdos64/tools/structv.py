import networkx as nx, itertools, subprocess, sys
from multiprocessing import Pool
def job(g6):
    G=nx.from_graph6_bytes(g6.encode())
    if nx.node_connectivity(G)<3: return None
    N=bad=allinf=0;ex=[]
    for c in nx.simple_cycles(G):
        m=len(c);S=set(c)
        if len(G)-m<3 or G.subgraph(S).number_of_edges()!=m: continue
        B=G.subgraph(set(G)-S).copy()
        if not nx.is_biconnected(B): continue
        w=[next(x for x in G[v] if x not in S) for v in c]; feas={}
        for i,j in itertools.combinations(range(m),2):
            f=set()
            for p in nx.all_simple_paths(B,w[i],w[j]): f.update(itertools.combinations(sorted(tuple(sorted(q)) for q in zip(p,p[1:])),2))
            feas[i,j]=f
        for LR in itertools.combinations(sorted(tuple(sorted(e)) for e in B.edges()),2):
            N+=1; H=nx.Graph(); H.add_nodes_from(range(m)); H.add_edges_from(k for k,f in feas.items() if LR not in f)
            K=[H.subgraph(x) for x in nx.connected_components(H)]
            for h in K:
                k=len(h); e=h.number_of_edges(); ok=(e==k*(k-1)//2)
                if not ok and nx.is_bipartite(h):
                    a,b=nx.bipartite.sets(h); ok=(e==len(a)*len(b))
                if not ok: bad+=1; ex.append((g6,c,LR,sorted(h.edges())))
            if len(K)==1 and H.number_of_edges()==m*(m-1)//2: allinf+=1
    return N,bad,allinf,ex
def counting():
    # abstract counting step: partition Z_m positions into groups (clique type or bipartite type with sides P,Q);
    # feasible pairs = different groups, or same side of a bipartite group. Look for assignments with 2(j-i)=m mod q on all feasible pairs.
    out=[]
    for m in (3,5,6,7,8,9,10):
        for q in (3,4,5,7,9,11,13):
            surv=0; pats=set()
            def rec(i,lab,groups):
                nonlocal surv
                if i==m:
                    if len(groups)==1 and groups[0]=='c': return    # single clique: excluded by 3-connectivity
                    if len(groups)==1 and False: return
                    surv+=1; pats.add(tuple(lab)); return
                opts=[]
                for g,t in enumerate(groups):
                    opts+= [(g,0)] if t=='c' else [(g,0),(g,1)]
                opts+=[(len(groups),0,'c'),(len(groups),0,'b')]
                for o in opts:
                    ng=groups+[o[2]] if len(o)==3 else groups; me=(o[0],o[1]); ok=True
                    for j,l in enumerate(lab):
                        same=l[0]==me[0]
                        feas=(not same) or (ng[me[0]]=='b' and l[1]==me[1])
                        if feas and (2*(i-j)-m)%q: ok=False;break
                    if ok: rec(i+1,lab+[me],ng)
            rec(0,[],[])
            if surv: out.append((m,q,surv,sorted(pats)[:2]))
    return out
if __name__=='__main__':
    for x in counting(): print("counting survivor m,q:",x)
    for n,no4 in ((8,0),(10,0),(12,0),(12,1),(14,1)):
        gs=subprocess.run(['nauty-geng','-cq','-d3','-D3']+(['-f'] if no4 else [])+[str(n)],capture_output=True,text=True).stdout.split()
        T=[0,0,0];ex=[]
        with Pool(4) as p:
            for r in p.imap_unordered(job,gs):
                if r: T=[a+b for a,b in zip(T,r)]; ex+=r[3]
        print("n",n,"no4",no4,"configs",T[0],"structure violations",T[1],"all pairs infeasible",T[2],ex[:2],flush=True)
