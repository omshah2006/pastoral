import sys, itertools, time
sys.path.insert(0, sys.argv[2])
from pysat.solvers import Cadical153
from pysat.card import CardEnc, EncType
from pysat.formula import IDPool
n=int(sys.argv[1]); pool=IDPool()
x={}
for i in range(n):
    for j in range(i+1,n): x[i,j]=x[j,i]=pool.id(('e',i,j))
cl=[]
for v in range(n):
    lits=[x[v,u] for u in range(n) if u!=v]
    k=2 if v<2 else 3
    enc=CardEnc.equals(lits=lits,bound=k,vpool=pool,encoding=EncType.seqcounter)
    cl+=enc.clauses
for a,b,c,d in itertools.combinations(range(n),4):
    for p in [(a,b,c,d),(a,b,d,c),(a,c,b,d)]:
        cl.append([-x[p[0],p[1]],-x[p[1],p[2]],-x[p[2],p[3]],-x[p[3],p[0]]])
# light symmetry breaking: vertex 2 is adjacent to vertex 0 (graph must be connected to port 0's component; port has 2 nbrs)
cl.append([x[0,2]])
s=Cadical153(bootstrap_with=cl)
def cycles_of(adj,L,limit=200):
    out=[]
    for st in range(n):
        stack=[(st,[st])]
        def dfs(v,path):
            if len(out)>=limit: return
            for w in adj[v]:
                if w==st and len(path)==L and path[1]<path[-1]: out.append(list(path)); continue
                if w>st and w not in path and len(path)<L: path.append(w); dfs(w,path); path.pop()
        dfs(st,[st])
        if len(out)>=limit: break
    return out
it=0; t0=time.time(); added=0
while True:
    if not s.solve():
        print("UNSAT n=%d after %d rounds, %d cycle clauses, %.0fs"%(n,it,added,time.time()-t0),flush=True); break
    m=set(l for l in s.get_model() if l>0)
    adj=[[u for u in range(n) if u!=v and x[v,u] in m] for v in range(n)]
    found=[]
    for L in (8,16):
        if L<=n: found+=cycles_of(adj,L)
    if not found:
        e=[(i,j) for i in range(n) for j in adj[i] if i<j]
        print("FOUND part n=%d edges=%s"%(n,e),flush=True); break
    for C in found:
        s.add_clause([-x[C[i],C[(i+1)%len(C)]] for i in range(len(C))]); added+=1
    it+=1
    if it%200==0: print("round",it,"clauses",added,"%.0fs"%(time.time()-t0),flush=True)
