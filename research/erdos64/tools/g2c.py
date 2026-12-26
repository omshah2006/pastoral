# Strong G on 2-connected cubic graphs: are all exceptions 2-edge-cut pairs (or K4 opposite edges)?
import sys, itertools, subprocess, networkx as nx
from multiprocessing import Pool
def job(g6):
    G=nx.from_graph6_bytes(g6.encode())
    E=[tuple(sorted(e)) for e in G.edges()]; ix={e:i for i,e in enumerate(E)}; m=len(E)
    L=[set() for _ in range(m*m)]
    for c in nx.simple_cycles(G):
        es=[ix[tuple(sorted(p))] for p in zip(c,c[1:]+c[:1])]
        for a,b in itertools.combinations(sorted(es),2): L[a*m+b].add(len(c))
    ex_cut=ex_other=cut_ok=0; other=[]
    k4=G.number_of_nodes()==4
    for a,b in itertools.combinations(range(m),2):
        s=sorted(L[a*m+b]); bad=not any(y-x in (1,2) for x,y in zip(s,s[1:]))
        H=G.copy(); H.remove_edges_from([E[a],E[b]]); cut=not nx.is_connected(H)
        if bad and cut: ex_cut+=1
        elif bad and not k4:
            ex_other+=1
            if len(s)!=1: other.append((g6,E[a],E[b],s))
        elif cut: cut_ok+=1
    return ex_cut,ex_other,cut_ok,other
if __name__=='__main__':
    for n in map(int,sys.argv[1:]):
        gs=subprocess.run(['nauty-geng','-Cq','-d3','-D3',str(n)],capture_output=True,text=True).stdout.split()
        T=[0,0,0];O=[]
        with Pool(4) as p:
            for r in p.imap_unordered(job,gs,chunksize=8):
                for i in range(3): T[i]+=r[i]
                O+=r[3]
        print(f"n={n}: graphs {len(gs)}; exceptions that are 2-edge cuts {T[0]}, other exceptions {T[1]} (listed: those with >=2 distinct lengths), 2-edge-cut pairs that are fine {T[2]}",O[:3],flush=True)
