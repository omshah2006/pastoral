# Independent verification of line.c: different language, branching order (leftmost gap first from 0 outward),
# and cycle test (explicit simple-path enumeration in a dict graph on the matched region; no distance pruning).
import sys
sys.setrecursionlimit(10000)
T=int(sys.argv[1]); LS=[int(x) for x in sys.argv[2].split(',')]; W=int(sys.argv[3])
m={}; nodes=0; ext=[0,0]; LM=max(LS); LSs=set(LS)
def has(a,b):
    # any simple path b..a (not using chord ab) with path length+1 in LS. Paths live on line edges + chords.
    lo=min(m); hi=max(m)
    seen={a,b}
    def go(x,l):
        for y in (x-1,x+1,m.get(x)):
            if y is None: continue
            if y==a:
                if x==b: continue          # chord itself (span>=2, so never a line edge)
                if l+1 in LSs: return True
                continue
            if y<lo or y>hi or y in seen or l+1>=LM: continue
            seen.add(y); r=go(y,l+1); seen.discard(y)
            if r: return True
        return False
    return go(b,1)
def rec():
    global nodes; nodes+=1
    i=0
    while i in m: i=-i if i>0 else -i+1      # 0,1,-1,2,-2,...
    if abs(i)>W: return True
    for x in range(-T,T+1):
        if abs(x)<2 or i+x in m: continue
        m[i]=i+x; m[i+x]=i
        r=False
        if not has(i,i+x):
            ext[0]=min(ext[0],*m); ext[1]=max(ext[1],*m); r=rec()
        del m[i]; del m[i+x]
        if r: return True
    return False
r=rec(); print("T",T,"L",LS,"survivor" if r else "NO survivor: closed","nodes",nodes,"extent",ext,flush=True)
