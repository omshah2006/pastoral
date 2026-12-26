import networkx as nx, math, sys
from collections import defaultdict
def check(line):
    L,R=line.split('|'); k,A,CL,CR=map(int,L.split()); d=list(map(int,R.split())); m=d[:k]; x,y=d[k],d[k+1]
    G=nx.Graph(); G.add_edges_from((i,i+1) for i in range(k-1)); G.add_edges_from((i,m[i]) for i in range(k) if m[i]>i)
    # subdivide L and R to avoid multi-edges: L=0-'l'-x, R=(k-1)-'r'-y
    G.add_edges_from([(0,'l'),('l',x),(k-1,'r'),('r',y)])
    s=defaultdict(int)
    for c in nx.simple_cycles(G):
        l,r='l' in c,'r' in c; s[(l,r)]|=1<<(len(c)-2*l-2*r)
    pw=sum(1<<p for p in (4,8,16,32))
    return s[(1,1)]==A and s[(1,0)]==CL and s[(0,1)]==CR and not s[(0,0)]&pw
n=0
for k in (4,6,8,10,12,14):
    for line in open(f'bl{k}.txt'):
        if line[0]!='#': n+=1; assert check(line),line
print("independent check ok on",n,"block types")
