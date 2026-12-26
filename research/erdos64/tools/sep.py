# Lemma check on rings. Chord cycle C(c) = chord + the H-arc it spans. e is "separated from f" if some even set in the span
# of chord cycles contains e and misses f. Claim: e fails to be separated from some f iff
# (i) e is an H-edge crossed by no chord, or (ii) some H-edge is crossed by exactly one chord, and {e,f} is that pair, or
# (iii) e,f are H-edges crossed by exactly the same nonempty chord set.
import random
def run(n,T):
    while True:
        p={}; ok=True
        for i in range(n):
            if i in p: continue
            c=[j%n for j in range(i-T,i+T+1) if abs(j-i)>=2 and j%n not in p and j%n!=i]
            if not c: ok=False;break
            j=random.choice(c); p[i]=j;p[j]=i
        if ok: break
    gens=[]; cross={i:set() for i in range(n)}   # H-edge i = (i,i+1)
    for a in range(n):
        b=p[a]
        if a>b: continue
        d=(b-a)%n
        arc=[(a+t)%n for t in range(d)] if d<=n-d else [(b+t)%n for t in range(n-d)]
        gens.append(frozenset([('c',a)]+[('h',x) for x in arc]))
        for x in arc: cross[x].add(a)
    E=[('h',i) for i in range(n)]+[('c',a) for a in range(n) if a<p[a]]
    sig={e:frozenset(k for k,g in enumerate(gens) if e in g) for e in E}
    cnt=[0,0,0]
    for e in E:
        for f in E:
            if e==f: continue
            # span element with e=1,f=0 exists iff sig[e] nonzero and sig[e]!=sig[f]
            sep = any(k not in sig[f] for k in sig[e]) or (sig[e] and any(k not in sig[e] for k in sig[f]))
            pred=False
            if e[0]=='h' and not cross[e[1]]: pred=True;cnt[0]+=1
            elif {e[0],f[0]}=={'h','c'}:
                h=e if e[0]=='h' else f; c=f if e[0]=='h' else e
                if cross[h[1]]=={c[1]}: pred=True;cnt[1]+=1
            elif e[0]=='h'==f[0] and cross[e[1]]==cross[f[1]] and cross[e[1]]: pred=True;cnt[2]+=1
            assert bool(sep)!=pred,(n,T,e,f)
            # (iii): the interval between must be closed under the chords
            if pred and e[0]=='h'==f[0] and cross[e[1]]:
                I={(e[1]+1+t)%n for t in range((f[1]-e[1])%n)}
                assert all(p[x] in I for x in I),(n,T,e,f)
    return cnt
tot=[0,0,0]
for _ in range(400):
    c=run(random.randrange(30,60,2),random.choice([3,4,5,7,10])); tot=[a+b for a,b in zip(tot,c)]
print("lemma holds on 400 random rings; cases seen (i,ii,iii):",tot)
