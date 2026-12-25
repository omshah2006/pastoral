import sys
from spec import g6
def enc(a):
    n=len(a); bits=[]
    for j in range(1,n):
        for i in range(j): bits.append(1 if j in a[i] else 0)
    while len(bits)%6: bits.append(0)
    return chr(n+63)+''.join(chr(63+int(''.join(map(str,bits[k:k+6])),2)) for k in range(0,len(bits),6))
for gi,line in enumerate(sys.stdin):
    a=g6(line)
    for u in range(len(a)):
        for v in a[u]:
            if u<v:
                b=[list(x) for x in a]; b[u].remove(v); b[v].remove(u)
                print(enc(b))
