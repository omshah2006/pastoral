import sys; sys.path.insert(0,'.')
from spec import *
from multiprocessing import Pool
def f(g):
    a=g6(g); s=spec(a); return len(a),{len(x) for x in a},sorted(s&{4,8,16,32})
if __name__=='__main__':
    with Pool(4) as p:
        for r in p.imap(f,open(sys.argv[1]).read().split()): print('Markstrom order, degrees, powers of two present:',r,flush=True)
