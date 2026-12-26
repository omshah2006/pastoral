// Search Hamiltonian cubic graphs C_n + perfect matching with no cycle of length 4,8,16 (<=n).
#include <stdio.h>
#include <stdlib.h>
int Ls[8]={4,8,16,32,64},nL=5; int maxd=0;
int TS=12;
int n, adj[512][3], deg[512], mate[512], vis[512];
long long nodes=0, sols=0;
int target, src;
int dfs(int x,int len){ // path from src to x of length len so far
  if(len==target) return x==src? 0:0;
  for(int k=0;k<deg[x];k++){int y=adj[x][k];
    if(len+1==target){ if(y==src) return 1; continue;}
    if(vis[y]) continue; vis[y]=1; if(dfs(y,len+1)){vis[y]=0;return 1;} vis[y]=0;}
  return 0;}
int bad(int u,int v){ // cycle through edge uv of forbidden length
  extern int Ls[]; extern int nL;
  for(int i=0;i<nL;i++){int L=Ls[i]; if(L>n) break;
    // path v->...->u of length L-1 not using edge uv directly: start at v, forbid first step to u
    target=L-1; src=u; for(int j=0;j<n;j++)vis[j]=0; vis[v]=1;
    for(int k=0;k<deg[v];k++){int y=adj[v][k]; if(y==u) continue; vis[y]=1; if(dfs(y,1)) return 1; vis[y]=0;}
  } return 0;}
void rec(int d){ nodes++; if(d>maxd)maxd=d;
  int v=-1; for(int i=0;i<n;i++) if(mate[i]<0){v=i;break;}
  if(v<0){ sols++; if(sols<=3){for(int i=0;i<n;i++) if(i<mate[i]) printf("%d-%d ",i,mate[i]); printf("\n");} return;}
  for(int u=v+2;u<n;u++){ if(mate[u]>=0) continue; {int d=u-v; if(d>n-d)d=n-d; if(d>TS) continue;} if(v==0&&u==n-1) continue;
    mate[v]=u;mate[u]=v; adj[v][deg[v]++]=u; adj[u][deg[u]++]=v;
    if(!bad(u,v)) rec(d+1);
    deg[v]--;deg[u]--; mate[v]=mate[u]=-1; }
}
int main(int c,char**a){ n=atoi(a[1]); TS=atoi(a[3]);
  for(int i=0;i<n;i++){deg[i]=0;mate[i]=-1;}
  for(int i=0;i<n;i++){int j=(i+1)%n; adj[i][deg[i]++]=j; adj[j][deg[j]++]=i;}
  // vertex 0 chord WLOG: by rotation/reflection any chord length; fix via loop in rec
  if(c>2) nL=atoi(a[2]); rec(0); printf("n=%d nL=%d nodes=%lld solutions=%lld maxdepth=%d\n",n,nL,nodes,sols,maxd); }
