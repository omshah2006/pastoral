// Independent check of auto.cpp for T=3: plain DFS over all vertex-by-vertex extensions, no windowing or state merging.
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#define N 200
long long finite_=0; int maxfin=0; int T=3,Lmax=16,adj[N][3],deg[N],best=0; long long nodes=0; unsigned char vis[N];
int path(int x,int home,int len,int tgt){ for(int k=0;k<deg[x];k++){int y=adj[x][k]; if(y==home){ if(len+1==tgt) return 1; continue;}
  if(vis[y]||len+1>=tgt) continue; vis[y]=1; int r=path(y,home,len+1,tgt); vis[y]=0; if(r) return 1;} return 0;}
int bad(int u,int v){ for(int L=4;L<=Lmax;L*=2){ memset(vis,0,sizeof vis); vis[u]=vis[v]=1;
  for(int k=0;k<deg[v];k++){int y=adj[v][k]; if(y==u) continue; vis[y]=1; if(path(y,u,2,L)) return 1; vis[y]=0;} } return 0;}
void rec(int i){ nodes++; if(i>N-10){printf("overflow\n");exit(1);} if(i>best) best=i; // vertices < i processed
  int c=deg[i], lo=3-c, hi=3-c;
  { int pend=0; for(int j=i;j<=i+T;j++) if(deg[j]) pend=1; if(i>0&&!pend){ finite_++; if(i>maxfin) maxfin=i; return; } } int cand[8],m=0;
  for(int j=i+1;j<=i+T;j++) if(deg[j]<3) cand[m++]=j;
  for(int mask=0;mask<(1<<m);mask++){ int k=__builtin_popcount(mask); if(k<lo||k>hi) continue; int ok=1,added=0,addl[8];
    for(int t=0;t<m&&ok;t++) if(mask>>t&1){ int j=cand[t]; adj[i][deg[i]++]=j; adj[j][deg[j]++]=i; addl[added++]=j; if(bad(i,j)) ok=0; }
    printf("%*s vertex %d +{",2*i,"",i); for(int t=0;t<added;t++) printf(" %d",addl[t]); printf(" } %s\n", ok?"ok":"REJECTED (forbidden cycle)"); if(ok) rec(i+1);
    while(added>0){ added--; deg[i]--; deg[addl[added]]--; } }
}
int main(){ rec(0); printf("strict (no relaxation): finite power-free cubic graphs found=%lld (largest %d), longest prefix=%d nodes=%lld\n",finite_,maxfin,best,nodes); }
