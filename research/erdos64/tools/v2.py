# Cross-check two.c's 2-chord cycle lengths against brute-force cycle enumeration.
import random, itertools, networkx as nx, subprocess
def pw(L): return L>=4 and L&(L-1)==0
def formula(n,a,b,c,d):
    P=sorted([(a,0),(b,0),(c,1),(d,1)]); pos=[p for p,_ in P]; ids=[i for _,i in P]
    ar=[(pos[i+1] if i<3 else pos[0]+n)-pos[i] for i in range(4)]
    if ids[0]==ids[2]: return {ar[0]+ar[2]+2, ar[1]+ar[3]+2}
    if ids[0]==ids[1]: return {ar[1]+ar[3]+2}
    return {ar[0]+ar[2]+2}
bad=0
for t in range(4000):
    n=random.randrange(10,40,2)
    vs=random.sample(range(n),4)
    a,b,c,d=vs
    G=nx.cycle_graph(n); G.add_edge(a,b); G.add_edge(c,d)
    if G.number_of_edges()<n+2: continue
    L=set()
    for cyc in nx.simple_cycles(G.to_directed()):
        if len(cyc)<3: continue
        es={frozenset((cyc[i],cyc[(i+1)%len(cyc)])) for i in range(len(cyc))}
        if frozenset((a,b)) in es and frozenset((c,d)) in es: L.add(len(cyc))
    if L!=formula(n,a,b,c,d): bad+=1; print(n,vs,L,formula(n,a,b,c,d)); break
print("mismatches",bad)
