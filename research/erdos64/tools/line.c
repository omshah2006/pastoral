// Arbitrary (non-periodic) chord diagrams on the infinite line Z: every vertex has one chord, span in [2,T].
// Branch on the unmatched vertex near 0 with fewest valid partners; prune on cycles of length 4,8,..,Lmax through the new chord.
// Finite tree with no survivor => every such diagram (and every ring with n > 2*reach) has a cycle with length in {4,..,Lmax}.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define O 20000
int T,Lmax,W; long long nodes,lim; int m[2*O]; unsigned char vis[2*O]; int tgt,home,reach,maxd;
#define NONE (-1<<30)
int dfs(int x,int len){
  int d=abs(x-home), rem=tgt-len; if(d>rem*T) return 0;
  int nb[3]={x+1,x-1,m[x+O]};
  for(int i=0;i<3;i++){int y=nb[i]; if(y==NONE) continue;
    if(y==home){ if(len+1==tgt) return 1; continue;}
    if(len+1>=tgt||vis[y+O]) continue;
    vis[y+O]=1; int f=dfs(y,len+1); vis[y+O]=0; if(f) return 1;}
  return 0;}
int bad(int a,int b){ m[a+O]=b;m[b+O]=a; home=a; vis[a+O]=vis[b+O]=1; int f=0;
  for(tgt=4;tgt<=Lmax&&!f;tgt*=2) f=dfs(b,1);
  vis[a+O]=vis[b+O]=0; m[a+O]=m[b+O]=NONE; return f;}
int rec(int depth){ if(++nodes>lim) return -1; if(depth>maxd)maxd=depth;
  int best=NONE,bc=1<<30,bl[512]; 
  for(int w=0;w<=W;w++) for(int sg=0;sg<2;sg++){ int i=sg?-w:w; if((w==0&&sg)||m[i+O]!=NONE) continue;
    int l[512],k=0; for(int x=-T;x<=T&&k<bc;x++){ if(abs(x)<2||m[i+x+O]!=NONE) continue; if(!bad(i,i+x)) l[k++]=i+x; }
    if(k<bc){bc=k;best=i;memcpy(bl,l,sizeof(int)*k); if(!k) return 0;}
  }
  if(best==NONE) return 1; // window [-W,W] fully matched
  for(int k=0;k<bc;k++){int j=bl[k]; if(depth==0&&j<best) continue; // reflection symmetry at the root
    m[best+O]=j;m[j+O]=best; if(abs(j)>reach)reach=abs(j);
    int r=rec(depth+1); if(r) return r; m[best+O]=m[j+O]=NONE;}
  return 0;}
int main(int c,char**v){ T=atoi(v[1]);Lmax=atoi(v[2]);W=atoi(v[3]);lim=atoll(v[4]); for(int i=0;i<2*O;i++)m[i]=NONE;
  int r=rec(0); printf("T=%d Lmax=%d W=%d result=%d nodes=%lld maxdepth=%d reach=%d\n",T,Lmax,W,r,nodes,maxd,reach);
  if(r==1&&c>5){for(int i=-W;i<=W;i++) printf("%d ",m[i+O]-i); printf("\n");} }
