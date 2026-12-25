# Independent check: H = C_n plus chords p(i)=i+t[i mod s]. For every set S of <=K chords, enumerate all
# cycles of H+S that use every chord in S (choose a subset of the 2|S| H-arcs; valid iff the result is one cycle).
import sys, itertools
def pw(L): return L>=4 and L&(L-1)==0
n=int(sys.argv[1]); K=int(sys.argv[2]); t=list(map(int,sys.argv[3:])); s=len(t)
p=[(i+t[i%s])%n for i in range(n)]
assert all(p[p[i]]==i and p[i]!=i and abs(p[i]-i) not in (1,n-1) for i in range(n))
ch=[(i,p[i]) for i in range(n) if i<p[i]]
base=[c for c in ch if c[0]<s or c[1]<s]
hits=[]
def cycles(S):
    pts=sorted(set(x for c in S for x in c)); k=len(pts)
    arcs=[(pts[i],pts[(i+1)%k],(pts[(i+1)%k]-pts[i])%n) for i in range(k)]
    for mask in range(1,1<<k):
        A=[arcs[i] for i in range(k) if mask>>i&1]
        deg={x:1 for x in pts}  # each point has its chord
        for a,b,_ in A: deg[a]+=1; deg[b]+=1
        if any(d!=2 for d in deg.values()): continue
        # connectivity: walk
        adj={x:[] for x in pts}
        for a,b,_ in A: adj[a].append(b); adj[b].append(a)
        for a,b in S: adj[a].append(b); adj[b].append(a)
        seen={pts[0]}; st=[pts[0]]
        while st:
            x=st.pop()
            for y in adj[x]:
                if y not in seen: seen.add(y); st.append(y)
        if len(seen)!=k: continue
        yield sum(L for _,_,L in A)+len(S)
for k in range(1,K+1):
    for S in itertools.combinations(ch,k):
        if not any(c in base for c in S): continue   # periodicity: some chord can be shifted to the base
        for L in cycles(S):
            if pw(L): hits.append((S,L))
print("n",n,"K",K,"power cycles with <=K chords:",len(hits),hits[:2])
