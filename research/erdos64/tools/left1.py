# Leftover pieces K: connected, max degree 3, attachments = degree-2 vertices (t>=3), min degree 2, contains a cycle; K + z (z joined to all
# attachments) 3-edge-connected. "Stuck": for every pair of attachments, every path P between them leaves K-P a forest.
# (If not stuck, B can be enlarged by P while a cycle remains outside.)
import sys, itertools, subprocess, networkx as nx
from multiprocessing import Pool
def job(g6):
    K=nx.from_graph6_bytes(g6.encode()); U=[v for v in K if K.degree(v)<3]; t=sum(3-K.degree(v) for v in U)
    if t<3: return None
    S=nx.MultiGraph(K); [S.add_edge('z',u) for u in U for _ in range(3-K.degree(u))]
    if nx.edge_connectivity(S)<3: return None
    for a,b in itertools.combinations(U,2):
        for p in nx.all_simple_paths(K,a,b):
            H=K.subgraph(set(K)-set(p))
            if H.number_of_edges()>H.number_of_nodes()-nx.number_connected_components(H): return ('free',)
    # lengths of paths between attachments
    d={(a,b):sorted({len(p)-1 for p in nx.all_simple_paths(K,a,b)}) for a,b in itertools.combinations(U,2)}
    return ('stuck',g6,t,nx.is_isomorphic(K,nx.cycle_graph(len(K))),sorted(K.edges()),d)
if __name__=='__main__':
    for k in range(3,int(sys.argv[1])+1):
        gs=subprocess.run(['nauty-geng','-cq','-d1','-D3',str(k)],capture_output=True,text=True).stdout.split()
        n=0;st=[]
        with Pool(4) as p:
            for r in p.imap_unordered(job,gs,chunksize=64):
                if r: n+=1; st+= [r] if r[0]=='stuck' else []
        print(f"|K|={k}: candidates {n}, stuck {len(st)}, of which cycles {sum(s[3] for s in st)}",flush=True)
        for s in st:
            if not s[3]: print("   non-cycle:",s[1],"t",s[2],s[4],"path lengths",s[5],flush=True)
