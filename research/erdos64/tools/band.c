// Cubic graphs of bandwidth <= T on the line Z: every vertex gets exactly 3 neighbours within distance T.
// Branch on the deficient vertex near 0 with fewest valid new edges; prune any edge closing a cycle of length in {4,8,..,Lmax}.
// Tree closes => every cubic graph with bandwidth <= T whose ordering is long enough (stretch > 2*reach+T) has such a cycle.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define O 3000
int T,Lmax,W; long long nodes,lim; int adj[2*O][3],deg[2*O]; unsigned char vis[2*O]; int tgt,home,reach,maxd;
static int has(int a,int b){for(int k=0;k<deg[a+O];k++) if(adj[a+O][k]==b) return 1; return 0;}
static int dfs(int x,int len){ int rem=tgt-len; if(abs(x-home)>rem*T) return 0;
  for(int k=0;k<deg[x+O];k++){int y=adj[x+O][k];
    if(y==home){ if(len+1==tgt) return 1; continue;}
    if(len+1>=tgt||vis[y+O]) continue; vis[y+O]=1; int f=dfs(y,len+1); vis[y+O]=0; if(f) return 1;}
  return 0;}
static void addE(int a,int b){adj[a+O][deg[a+O]++]=b; adj[b+O][deg[b+O]++]=a;}
static void delE(int a,int b){deg[a+O]--; deg[b+O]--;}
static int bad(int a,int b){ // cycle through new edge ab: path b->a of length L-1 not using ab (ab is last-added, so skip it as first step)
  addE(a,b); home=a; vis[a+O]=vis[b+O]=1; int f=0;
  for(tgt=3;!f && tgt+1<=Lmax;){ // tgt = path length; cycle length tgt+1 in {4,8,16,..}
    // first step from b must not go back to a directly
    for(int k=0;k<deg[b+O]-1&&!f;k++){int y=adj[b+O][k]; if(y==a) continue; if(tgt==1) continue; vis[y+O]=1; f=dfs(y,1)&&0; vis[y+O]=0;}
    break; }
  vis[a+O]=vis[b+O]=0; delE(a,b); return f;}
static int badc(int a,int b){ addE(a,b); int f=0;
  for(int L=4;L<=Lmax&&!f;L*=2){ tgt=L; home=a; vis[a+O]=1; vis[b+O]=1;
    for(int k=0;k<deg[b+O]&&!f;k++){int y=adj[b+O][k]; if(y==a) continue; if(y==home) continue; if(vis[y+O]) continue; vis[y+O]=1; f=dfs(y,2); vis[y+O]=0;}
    vis[a+O]=vis[b+O]=0; }
  delE(a,b); return f;}
int rec(int depth){ if(++nodes>lim) return -1; if(depth>maxd)maxd=depth;
  int best=-1<<30,bc=1<<30,bl[256];
  for(int w=0;w<=W;w++) for(int sg=0;sg<2;sg++){ int i=sg?-w:w; if(w==0&&sg) continue; if(deg[i+O]>=3) continue;
    int l[256],k=0; for(int x=-T;x<=T&&k<bc;x++){ int j=i+x; if(!x||deg[j+O]>=3||has(i,j)) continue; if(!badc(i,j)) l[k++]=j; }
    if(k<bc){bc=k;best=i;memcpy(bl,l,sizeof(int)*k); if(!k) return 0;} }
  if(best==(-1<<30)) return 1;
  for(int k=0;k<bc;k++){int j=bl[k]; if(depth==0&&j<best) continue; // reflection at root
    addE(best,j); if(abs(j)>reach)reach=abs(j); int r=rec(depth+1); delE(best,j); if(r) return r;}
  return 0;}
int main(int c,char**v){ T=atoi(v[1]);Lmax=atoi(v[2]);W=atoi(v[3]);lim=atoll(v[4]);
  int r=rec(0); printf("T=%d Lmax=%d W=%d result=%d nodes=%lld maxdepth=%d reach=%d\n",T,Lmax,W,r,nodes,maxd,reach);
  if(r==1&&c>5){ for(int i=-W;i<=W;i++){printf("%d:",i); for(int k=0;k<deg[i+O];k++) printf(" %d",adj[i+O][k]); printf("\n");} } }
