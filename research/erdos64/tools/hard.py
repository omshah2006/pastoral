# Hard pairs: L,R with no cycle through both that is disjoint from another cycle (3-connected cubic, no 4-cycles).
# Stats: are L,R adjacent? distance; is G - (ends of L,R) a forest? Which peripheral D work (touching L/R?), and does a
# "natural" choice always work: D = a shortest peripheral cycle through L (or R) only.
import sys, itertools, math, subprocess, networkx as nx
from multiprocessing import Pool
from collections import Counter
def job(g6):
    G=nx.from_graph6_bytes(g6.encode())
    if nx.node_connectivity(G)<3: return None
    E=[tuple(sorted(e)) for e in G.edges()]; ix={e:i for i,e in enumerate(E)}; m=len(E); cyc=[]
    for c in nx.simple_cycles(G):
        s=v=0
        for x,y in zip(c,c[1:]+c[:1]): s|=1<<ix[tuple(sorted((x,y)))]; v|=1<<x
        cyc.append((s,v,len(c)))
    if any(l==4 for *_,l in cyc): return None
    per=[]
    for s,v,l in cyc:
        S=[x for x in G if v>>x&1]; T=[x for x in G if not v>>x&1]
        if T and G.subgraph(S).number_of_edges()==l and nx.is_connected(G.subgraph(T)): per.append((s,v,l))
    st=Counter()
    for i,j in itertools.combinations(range(m),2):
        M=(1<<i)|(1<<j); cs=[t for t in cyc if t[0]&M==M]
        if any(not(cv&dv) for _,cv,_ in cs for _,dv,_ in cyc): continue      # not hard
        ends=set(E[i])|set(E[j]); adj=len(set(E[i])&set(E[j]))>0
        dist=min(nx.shortest_path_length(G,a,b) for a in E[i] for b in E[j])
        H=G.subgraph(set(G)-ends); forest=nx.is_forest(H)
        def gd(s,v,l):
            g=0
            for a,b,_ in cs:
                e=bin(a&s).count('1')
                if e and bin(b&v).count('1')==e+1: g=math.gcd(g,abs(2*e-l))
            return g
        works=[(s,v,l) for s,v,l in per if not s&M and gd(s,v,l) in(1,2)]
        tl=[sum(1 for e in (i,j) if v>>E[e][0]&1 or v>>E[e][1]&1) for s,v,l in works]
        # natural: shortest peripheral cycle avoiding L,R edges but through an end of L
        nat=False
        for e in (i,j):
            for z in E[e]:
                cand=sorted([p for p in per if not p[0]&M and p[1]>>z&1],key=lambda p:p[2])
                if cand and gd(*cand[0]) in(1,2): nat=True
        st[(adj,dist,forest,min(tl) if tl else None,nat)]+=1
    return st
if __name__=='__main__':
    for n in map(int,sys.argv[1:]):
        gs=subprocess.run(['nauty-geng','-cqf','-d3','-D3',str(n)],capture_output=True,text=True).stdout.split()
        C=Counter()
        with Pool(4) as p:
            for r in p.imap_unordered(job,gs):
                if r: C+=r
        print("n",n,"hard pairs:",sum(C.values()))
        for k,v in sorted(C.items(),key=str): print("   adjacent=%s dist=%s G-ends forest=%s min #ends touched by working D=%s shortest-through-end works=%s : %d"%(k+(v,)))
