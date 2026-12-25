import subprocess
from spec import *
G='./nauty/nauty2_8_8/geng'
D={4,8,16,32,64}
for miss in (4,8):
    F=D-{miss}
    for n in range(4,12):
        out=subprocess.run([G,'-cdq3' if False else '-c','-d3','-q']+(['-f'] if miss!=4 else [])+[str(n)],capture_output=True,text=True).stdout.split() if n<=(8 if miss==4 else 11) else []
        ok=[s for s in out if not spec(g6(s))&F]
        print('L = powers of two except',miss,'n=',n,'graphs',len(out),'L-free',len(ok),ok[:2],[sorted(spec(g6(s))) for s in ok[:2]],flush=True)
        if ok: break
