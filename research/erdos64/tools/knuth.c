// Knuth's estimator for the size of the bandc search tree (T, Lmax): random root-to-leaf probes.
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#define N 400
int T,Lmax,adj[N][3],deg[N]; unsigned char vis[N];
int path(int x,int home,int len,int tgt){ for(int k=0;k<deg[x];k++){int y=adj[x][k]; if(y==home){ if(len+1==tgt) return 1; continue;}
  if(vis[y]||len+1>=tgt) continue; if(abs(y-home)>(tgt-len-1)*T) continue; vis[y]=1; int r=path(y,home,len+1,tgt); vis[y]=0; if(r) return 1;} return 0;}
int bad(int u,int v){ for(int L=4;L<=Lmax;L*=2){ vis[u]=vis[v]=1; int r=0;
  for(int k=0;k<deg[v]&&!r;k++){int y=adj[v][k]; if(y==u) continue; vis[y]=1; r=path(y,u,2,L); vis[y]=0;} vis[u]=vis[v]=0; if(r) return 1;} return 0;}
int main(int c,char**v){ T=atoi(v[1]);Lmax=atoi(v[2]); int P=atoi(v[3]); srand(7); double tot=0; int maxd=0; double dsum=0;
  for(int p=0;p<P;p++){ memset(deg,0,sizeof deg); double w=1,est=1; int i=0;
    while(1){ int cc=deg[i], lo=(i<T)?0:3-cc, hi=3-cc; int cand[8],m=0; for(int j=i+1;j<=i+T;j++) if(deg[j]<3) cand[m++]=j;
      int opts[64][8],on[64],no=0;
      for(int mask=0;mask<(1<<m);mask++){ int k=__builtin_popcount(mask); if(k<lo||k>hi) continue; int ok=1,added=0,addl[8];
        for(int t=0;t<m&&ok;t++) if(mask>>t&1){int j=cand[t]; adj[i][deg[i]++]=j; adj[j][deg[j]++]=i; addl[added++]=j; if(bad(i,j)) ok=0;}
        if(ok){ on[no]=added; memcpy(opts[no],addl,sizeof addl); no++; }
        while(added>0){added--; deg[i]--; deg[addl[added]]--;} }
      if(!no) break; int ch=rand()%no; w*=no; est+=w;
      for(int t=0;t<on[ch];t++){int j=opts[ch][t]; adj[i][deg[i]++]=j; adj[j][deg[j]++]=i;} i++; if(i>N-10) break; }
    tot+=est; if(i>maxd) maxd=i; dsum+=i; }
  printf("T=%d Lmax=%d probes=%d estimated tree nodes=%.3g  mean leaf depth=%.1f max depth seen=%d\n",T,Lmax,P,tot/P,dsum/P,maxd); }
