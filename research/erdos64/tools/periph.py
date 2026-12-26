# Peripheral D (induced, G-V(D) connected). For edges L,R not on D: g_D = gcd of 2s-|D| over single-path intersections with cycles C through L,R.
# Classify by how many of L,R touch D. Report which pairs have a D with g_D in {1,2} (kills all q>=3), or odd part 1 (kills odd q).
import sys, itertools, math, subprocess, networkx as nx
from multiprocessing import Pool
from collections import Counter
def odd(g):
    if g==0: return 0
    while g%2==0: g//=2
    return g
def job(a):
    g6,no4=a; G=nx.from_graph6_bytes(g6.encode())
    if nx.node_connectivity(G)<3: return None
    E=[tuple(sorted(e)) for e in G.edges()]; ix={e:i for i,e in enumerate(E)}; m=len(E); cyc=[]
    for c in nx.simple_cycles(G):
        s=v=0
        for x,y in zip(c,c[1:]+c[:1]): s|=1<<ix[tuple(sorted((x,y)))]; v|=1<<x
        cyc.append((s,v,len(c)))
    if no4 and any(l==4 for _,_,l in cyc): return None
    per=[]
    for s,v,l in cyc:
        S=[x for x in G if v>>x&1]; T=[x for x in G if not v>>x&1]
        if T and G.subgraph(S).number_of_edges()==l and nx.is_connected(G.subgraph(T)): per.append((s,v,l,nx.is_biconnected(G.subgraph(T)) and len(T)>2))
    cnt=Counter(); miss=[];missodd=[];ex=[]; nofree=0
    for i,j in itertools.combinations(range(m),2):
        M=(1<<i)|(1<<j); cs=[t for t in cyc if t[0]&M==M]; good=goodo=False; anyfree=False
        for s,v,l,bi in per:
            if s&M: continue
            t=sum(1 for e in (i,j) if v>>E[e][0]&1 or v>>E[e][1]&1); g=0
            for a_,b_,_ in cs:
                e=bin(a_&s).count('1')
                if e and bin(b_&v).count('1')==e+1: g=math.gcd(g,abs(2*e-l))
            o=odd(g); cnt[(t,bi,'none' if g==0 else 'full' if g<3 else 'odd-ok' if o==1 else 'fail')]+=1
            if t==0:
                anyfree=True
                if o!=1 and len(ex)<3: ex.append((g6,E[i],E[j],[x for x in G if v>>x&1],g))
            good|=g in(1,2); goodo|=o==1
        if not good: miss.append((g6,E[i],E[j]))
        if not goodo: missodd.append((g6,E[i],E[j]))
        if not anyfree: nofree+=1
    return m*(m-1)//2,cnt,miss,missodd,ex,nofree
if __name__=='__main__':
    no4=sys.argv[1]=='1'
    for n in map(int,sys.argv[2:]):
        gs=subprocess.run(['nauty-geng','-cq','-d3','-D3']+(['-f'] if no4 else [])+[str(n)],capture_output=True,text=True).stdout.split()
        T=0;C=Counter();M=[];O=[];X=[];F=0
        with Pool(4) as p:
            for r in p.imap_unordered(job,[(g,no4) for g in gs]):
                if r: T+=r[0];C+=r[1];M+=r[2];O+=r[3];X+=r[4];F+=r[5]
        print(f"n={n} no4={no4} pairs={T} pairs with no D giving g in 1,2: {len(M)} {M[:2]}; none killing odd q: {len(O)} {O[:2]}; no D missing all ends: {F}")
        for k in sorted(C): print("   touches",k[0],"B 2-conn",k[1],k[2],C[k])
        print("   free-D failures:",X[:4],flush=True)
