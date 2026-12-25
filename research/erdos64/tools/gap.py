# Adversarial check of the gap lemma: for consecutive i,i+1 with chords to p(i),p(i+1) (p(i)!=i+1),
# the cycle i -> i+1 -> p(i+1) ->(arc avoiding i,i+1)-> p(i) -> i has length 3+g, g = that arc length.
import random
def arc(a,b,n,avoid):  # length of the arc from a to b not containing any vertex in avoid
    f=(b-a)%n; fw=[(a+t)%n for t in range(1,f)]
    if not any(v in avoid for v in fw): return f
    bw=[(a-t)%n for t in range(1,n-f)]
    assert not any(v in avoid for v in bw); return n-f
bad=0;tests=0
for trial in range(3000):
    n=random.choice(range(10,60,2)); v=list(range(n)); random.shuffle(v)
    p={}
    for k in range(0,n,2): p[v[k]]=v[k+1]; p[v[k+1]]=v[k]
    for i in range(n):
        j=(i+1)%n
        if p[i]==j: continue
        g=arc(p[j],p[i],n,{i,j})
        # explicit cycle vertices: i, j, p[j], arc..., p[i]; check simple
        cyc=[i,j]; f=(p[i]-p[j])%n
        path=[(p[j]+t)%n for t in range(0,f+1)]
        if i in path or j in path: path=[(p[j]-t)%n for t in range(0,n-f+1)]
        cyc+=path; tests+=1
        if len(set(cyc))!=len(cyc) or len(cyc)!=3+g-0 and len(cyc)!=g+3: bad+=1
print("tests",tests,"failures",bad)
