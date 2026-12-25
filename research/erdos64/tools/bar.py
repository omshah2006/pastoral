import sys; sys.path.insert(0,'.')
from spec import *
import subprocess
from itertools import combinations
DY={4,8,16,32,64}
# Petersen from its definition (2-subsets of 5, adjacent iff disjoint)
V=list(combinations(range(5),2)); P=[[j for j,b in enumerate(V) if not set(a)&set(b)] for a in V]
s=spec(P); print('Petersen spectrum',sorted(s),'dyadic part',sorted(s&DY),'degrees',{len(x) for x in P})
# max edges of C4-free graph on n vertices vs edges forced by min degree 3 : independent backtracking
def ex(n):
    pairs=[(i,j) for j in range(n) for i in range(j)]
    best=0; adj=[0]*n
    def rec(k,e):
        nonlocal best
        if e+len(pairs)-k<=best: return
        if k==len(pairs): best=e; return
        i,j=pairs[k]
        # adding ij creates C4 iff a 3-edge path i-x-y-j exists
        ok=True; ax=adj[i]&~(1<<j); x=0
        while ax:
            if ax&1 and adj[x]&adj[j]&~(1<<i): ok=False;break
            ax>>=1;x+=1
        if ok:
            adj[i]|=1<<j;adj[j]|=1<<i; rec(k+1,e+1); adj[i]&=~(1<<j);adj[j]&=~(1<<i)
        rec(k+1,e)
    rec(0,0); return best
for n in range(4,8): print('n',n,'ex(C4)',ex(n),'needed',-(-3*n//2),flush=True)
G='./nauty/nauty2_8_8/geng'
for n in range(4,10):
    r=subprocess.run([G,'-c','-d3','-f','-u',str(n)],capture_output=True,text=True).stderr
    print('geng C4-free min-degree-3 order',n,[l for l in r.splitlines() if 'generated' in l],flush=True)
if len(sys.argv)<2: sys.exit()
M=open(sys.argv[1]).read().split()
for g in M:
    a=g6(g); s=spec(a); print('Markstrom n=%d'%len(a),'degrees',{len(x) for x in a},'dyadic part',sorted(s&DY),flush=True)
