# Strong Statement G: for 3-connected cubic G (no 4-cycles) and every pair of edges L!=R, some two cycles through both have lengths
# differing by 1 or 2. Exhaustive over geng -f (no 4-cycles), n given.
import sys, itertools, subprocess, networkx as nx
from multiprocessing import Pool
K=int(__import__("os").environ.get("K","3"))
def job(g6):
    G=nx.from_graph6_bytes(g6.encode())
    if nx.node_connectivity(G)<K: return None
    E=[tuple(sorted(e)) for e in G.edges()]; ix={e:i for i,e in enumerate(E)}; m=len(E)
    L=[set() for _ in range(m*m)]
    for c in nx.simple_cycles(G):
        es=[ix[tuple(sorted(p))] for p in zip(c,c[1:]+c[:1])]
        for a,b in itertools.combinations(sorted(es),2): L[a*m+b].add(len(c))
    bad=[]
    for a,b in itertools.combinations(range(m),2):
        s=sorted(L[a*m+b])
        if not any(y-x in (1,2) for x,y in zip(s,s[1:])) : bad.append((E[a],E[b],s))
    return m*(m-1)//2,bad,g6
if __name__=='__main__':
    for n in map(int,sys.argv[1:]):
        gs=subprocess.run(['nauty-geng','-Cq','-d3','-D3',str(n)],capture_output=True,text=True).stdout.split()
        P=0;B=[];NG=0
        with Pool(4) as p:
            for r in p.imap_unordered(job,gs):
                if r: NG+=1; P+=r[0]; B+=[(r[2],)+x for x in r[1]]
        print(f"n={n}: 3-connected no-C4 graphs {NG}, pairs {P}, pairs with no two lengths differing by 1 or 2: {len(B)}",B[:3],flush=True)
