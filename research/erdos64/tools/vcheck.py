# Independent check of a periodic diagram: involution, even spans, and all 2-chord cycle lengths (validated formula).
import sys
def pw(L): return L>=4 and L&(L-1)==0
def formula(n,a,b,c,d):
    P=sorted([(a,0),(b,0),(c,1),(d,1)]); pos=[p for p,_ in P]; ids=[i for _,i in P]
    ar=[(pos[i+1] if i<3 else pos[0]+n)-pos[i] for i in range(4)]
    if ids[0]==ids[2]: return {ar[0]+ar[2]+2, ar[1]+ar[3]+2}
    if ids[0]==ids[1]: return {ar[1]+ar[3]+2}
    return {ar[0]+ar[2]+2}
n=int(sys.argv[1]); t=list(map(int,sys.argv[2:])); s=len(t)
p=[(i+t[i%s])%n for i in range(n)]
assert all(p[p[i]]==i and p[i]!=i for i in range(n)), "not an involution"
assert all(((p[i]-i)%n)%2==0 for i in range(n))
ch=[(i,p[i]) for i in range(n) if i<p[i]]
powers=[(e,f,L) for x,e in enumerate(ch) for f in ch[x+1:] for L in formula(n,*e,*f) if pw(L)]
print("n",n,"chords",len(ch),"power 2-chord cycles:",len(powers), powers[:3])
