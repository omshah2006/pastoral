import sys
def g6(s):
    s=s.strip().encode()
    if s.startswith(b'>>graph6<<'): s=s[10:]
    d=[c-63 for c in s]; n=d[0]; assert n<63; bits=[(x>>(5-i))&1 for x in d[1:] for i in range(6)]
    a=[[] for _ in range(n)]; k=0
    for j in range(1,n):
        for i in range(j):
            if bits[k]: a[i].append(j);a[j].append(i)
            k+=1
    return a
def spec(a):
    n=len(a); L=set()
    for r in range(n):   # cycles whose least vertex is r
        st=[(r,1<<r,1)]
        while st:
            v,m,l=st.pop()
            for w in a[v]:
                if w==r and l>=3: L.add(l)
                elif w>r and not m>>w&1: st.append((w,m|1<<w,l+1))
    return L
