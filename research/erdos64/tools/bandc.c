// Chunked plain DFS for cyclic-bandwidth-T cubic strips (relaxed start), forbidding cycles of length 4,8,..,Lmax.
// Usage: bandc T Lmax K M idx   -> processes subtrees whose depth-K prefix counter % M == idx; prints max prefix length and nodes.
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#define N 400
int T,Lmax,K,M,IDX,adj[N][3],deg[N],best=0; long long nodes=0,ctr=0; unsigned char vis[N];
int path(int x,int home,int len,int tgt){ for(int k=0;k<deg[x];k++){int y=adj[x][k]; if(y==home){ if(len+1==tgt) return 1; continue;}
  if(vis[y]||len+1>=tgt) continue; if(abs(y-home)>(tgt-len-1)*T) continue; vis[y]=1; int r=path(y,home,len+1,tgt); vis[y]=0; if(r) return 1;} return 0;}
int bad(int u,int v){ for(int L=4;L<=Lmax;L*=2){ vis[u]=vis[v]=1; int r=0;
  for(int k=0;k<deg[v]&&!r;k++){int y=adj[v][k]; if(y==u) continue; vis[y]=1; r=path(y,u,2,L); vis[y]=0;} vis[u]=vis[v]=0; if(r) return 1;} return 0;}
void rec(int i){ if(i==K){ if((ctr++)%M!=IDX) return; } nodes++; if(i>best) best=i; if(i>N-T-2){printf("DEPTH LIMIT HIT (infinite strip likely)\n"); fflush(stdout); exit(2);}
  int c=deg[i], lo=(i<T)?0:3-c, hi=3-c; int cand[8],m=0;
  for(int j=i+1;j<=i+T;j++) if(deg[j]<3) cand[m++]=j;
  for(int mask=0;mask<(1<<m);mask++){ int k=__builtin_popcount(mask); if(k<lo||k>hi) continue; int ok=1,added=0,addl[8];
    for(int t=0;t<m&&ok;t++) if(mask>>t&1){ int j=cand[t]; adj[i][deg[i]++]=j; adj[j][deg[j]++]=i; addl[added++]=j; if(bad(i,j)) ok=0; }
    if(ok) rec(i+1);
    while(added>0){ added--; deg[i]--; deg[addl[added]]--; } }
}
int main(int c,char**v){ T=atoi(v[1]);Lmax=atoi(v[2]);K=atoi(v[3]);M=atoi(v[4]);IDX=atoi(v[5]); memset(vis,0,sizeof vis);
  rec(0); printf("T=%d Lmax=%d chunk %d/%d: longest prefix=%d nodes=%lld\n",T,Lmax,IDX,M,best,nodes); }
