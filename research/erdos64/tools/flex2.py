import sys
from spec import g6
def cycles(adj,n,maxlen):
    out=[]
    for s in range(n):
        st=[(s,[s])]
        def dfs(v,path,seen):
            for w in adj[v]:
                if w==s and len(path)>=3 and path[1]<path[-1]: out.append(list(path))
                elif w>s and w not in seen and len(path)<maxlen:
                    seen.add(w); path.append(w); dfs(w,path,seen); path.pop(); seen.discard(w)
        dfs(s,[s],{s})
    return out
def flex(C,packing):
    Cs=set(C); pos={v:i for i,v in enumerate(C)}; m=len(C); tot=0; used=0
    for Q in packing:
        inter=[v for v in Q if v in Cs]
        if len(inter)<2: continue
        # C∩Q must be a single arc of Q traversed consecutively by C
        q=len(Q); idx=[i for i,v in enumerate(Q) if v in Cs]
        # find contiguous run in cyclic order of Q
        k=len(idx)
        if k==q: continue
        # rotate so a non-C vertex is first
        r=next(i for i,v in enumerate(Q) if v not in Cs); QQ=Q[r:]+Q[:r]
        runs=[];cur=[]
        for v in QQ:
            if v in Cs: cur.append(v)
            else:
                if cur: runs.append(cur); cur=[]
        if cur: runs.append(cur)
        if len(runs)!=1: continue
        arc=runs[0]
        # C must traverse arc consecutively
        ok=all(abs(pos[arc[i]]-pos[arc[i+1]]) in (1,m-1) for i in range(len(arc)-1))
        if not ok or len(arc)<2: continue
        a=len(arc)-1; tot+=abs(q-2*a); used+=1
    return tot,used
best=[]
for line in sys.stdin:
    adj=g6(line.strip()); n=len(adj)
    short=sorted(cycles(adj,n,9),key=len)
    packing=[];cov=set()
    for Q in short:
        if not cov&set(Q): packing.append(Q); cov|=set(Q)
    cs=cycles(adj,n,n)
    vals=[(flex(C,packing)[0],len(C)) for C in cs]
    b12=max((f/l,l,f) for f,l in vals if l>=12)
    bs=max((f,l) for f,l in vals)
    print(n,len(packing),"pieces cov",len(cov),"| best ratio len>=12: %.3f (len %d flex %d) | max flex %d at len %d"%(b12+bs), flush=True)
