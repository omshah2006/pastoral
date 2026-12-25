// Does H = C_n + periodic chords have a cycle of length L? DFS from base vertices (periodicity), with distance pruning.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int n,s,t[64],adj[1024][3],dist[1024],vis[1024],L,src; long long cnt;
int bfsd[1024];
int dfs(int x,int len){
  for(int k=0;k<3;k++){int y=adj[x][k];
    if(y==src&&len+1==L) return 1;
    if(vis[y]||y<src&&y<s) continue; // canonical: src is the smallest base-residue vertex? (keep simple: only skip smaller base vertices)
    if(len+1+bfsd[y]>L) continue;
    vis[y]=1; if(dfs(y,len+1)) {vis[y]=0;return 1;} vis[y]=0;}
  return 0;}
int main(int c,char**v){ n=atoi(v[1]); L=atoi(v[2]); s=c-3; for(int i=0;i<s;i++) t[i]=atoi(v[3+i]);
  for(int i=0;i<n;i++){adj[i][0]=(i+1)%n; adj[i][1]=(i+n-1)%n; adj[i][2]=(i+t[i%s])%n;}
  for(src=0;src<s;src++){
    // BFS distances from src
    for(int i=0;i<n;i++) bfsd[i]=1<<20; int q[1024],h=0,tl=0; q[tl++]=src; bfsd[src]=0;
    while(h<tl){int x=q[h++]; for(int k=0;k<3;k++){int y=adj[x][k]; if(bfsd[y]>bfsd[x]+1){bfsd[y]=bfsd[x]+1;q[tl++]=y;}}}
    memset(vis,0,sizeof vis); vis[src]=1;
    if(dfs(src,0)){ printf("n=%d L=%d: cycle FOUND through vertex %d\n",n,L,src); return 0;} }
  printf("n=%d L=%d: no cycle\n",n,L); }
