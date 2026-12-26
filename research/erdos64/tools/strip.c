// Infinite periodic strips: vertices Z, edges i~i+1 and chords i~i+t[i mod s], 2<=|t|<=T, involution.
// Enumerate all with no cycle of length in {4,8,16,..,<=Lmax}. A partial assignment's cycles persist, so pruning is sound.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define O 4096
int s,T,Lmax,t[64],st[64]; long long nodes,sol; unsigned char vis[2*O]; int tgt,home,step1;
static inline int md(int x){x%=s;return x<0?x+s:x;}
int dfs(int x,int len){ // reach home with total length tgt; each edge moves <= step1
  int d=abs(x-home); if(d>(tgt-len)*step1) return 0;
  int r=md(x), nb[3]={x+1,x-1,0},k=2; if(st[r]) nb[k++]=x+t[r];
  for(int i=0;i<k;i++){int y=nb[i];
    if(y==home){ if(len+1==tgt) return 1; continue;}
    if(len+1>=tgt||vis[y+O]) continue;
    vis[y+O]=1; int f=dfs(y,len+1); vis[y+O]=0; if(f) return 1;}
  return 0;}
int bad(int r){ step1=1; for(int i=0;i<s;i++) if(st[i]&&abs(t[i])>step1) step1=abs(t[i]);
  home=r; int y=r+t[r]; vis[home+O]=vis[y+O]=1; int f=0;
  for(tgt=4;tgt<=Lmax&&!f;tgt*=2) f=dfs(y,1);
  vis[home+O]=vis[y+O]=0; return f;}
void rec(int r){ nodes++; while(r<s&&st[r]) r++;
  if(r==s){ sol++; if(sol<=3){printf("  s=%d t=",s);for(int i=0;i<s;i++)printf("%d ",t[i]);printf("\n");fflush(stdout);} return;}
  for(int x=-T;x<=T;x++){ if(abs(x)<2) continue; int q=md(r+x); if(q==r||st[q]) continue;
    t[r]=x;t[q]=-x;st[r]=st[q]=1; if(!bad(r)) rec(r+1); st[r]=st[q]=0; } }
int main(int c,char**v){ s=atoi(v[1]);T=atoi(v[2]);Lmax=atoi(v[3]); rec(0);
  printf("s=%d T=%d Lmax=%d strips=%lld nodes=%lld\n",s,T,Lmax,sol,nodes);}
