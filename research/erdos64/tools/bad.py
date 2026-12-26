import networkx as nx, itertools, subprocess
from colour import comps
def show(g6,c,LR):
    G=nx.from_graph6_bytes(g6.encode()); S=set(c); B=G.subgraph(set(G)-S).copy(); m=len(c)
    w=[next(x for x in G[v] if x not in S) for v in c]
    print("B",sorted(B.edges()),"w",w,"LR",LR,"D",c)
    inf=[]
    for i,j in itertools.combinations(range(m),2):
        ok=any(set(LR)<={tuple(sorted(q)) for q in zip(p,p[1:])} for p in nx.all_simple_paths(B,w[i],w[j]))
        if not ok: inf.append((i,j))
    print(" infeasible",inf)
show('I?`cmPoM?',[1,5,2,8],((0,4),(0,7))); show('K?`@E`gFCKEO',[0,4,8,1,7],((2,6),(6,11))); show('M??CBBOQcWAgM?H_?',[0,8,3,12,4,10],((2,7),(5,11)))
# weaker claims actually needed: infeasibility graph triangle-free / bipartite, over all configurations
def scan(n,no4):
    gs=subprocess.run(['nauty-geng','-cq','-d3','-D3']+(['-f'] if no4 else [])+[str(n)],capture_output=True,text=True).stdout.split()
    N=nb=0;sing=0;ex=[]
    for g6 in gs:
        G=nx.from_graph6_bytes(g6.encode())
        if nx.node_connectivity(G)<3: continue
        for c in nx.simple_cycles(G):
            m=len(c);S=set(c)
            if len(G)-m<3 or G.subgraph(S).number_of_edges()!=m: continue
            B=G.subgraph(set(G)-S).copy()
            if not nx.is_biconnected(B): continue
            w=[next(x for x in G[v] if x not in S) for v in c]
            feas={}
            for i,j in itertools.combinations(range(m),2):
                f=set()
                for p in nx.all_simple_paths(B,w[i],w[j]): f.update(itertools.combinations(sorted(tuple(sorted(q)) for q in zip(p,p[1:])),2))
                feas[i,j]=f
            for LR in itertools.combinations(sorted(tuple(sorted(e)) for e in B.edges()),2):
                N+=1; H=nx.Graph(); H.add_nodes_from(range(m)); H.add_edges_from(k for k,f in feas.items() if LR not in f)
                if not nx.is_bipartite(H):
                    nb+=1
                    if len(ex)<2: ex.append((g6,c,LR,sorted(H.edges())))
    print("n",n,"no4",no4,"configs",N,"infeasibility graph not bipartite:",nb,ex,flush=True)
for a in ((8,0),(10,0),(12,0),(12,1),(14,1)): scan(*a)
