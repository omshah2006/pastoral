// Periodic cubic strips on Z: period s, edge orbits (r,d), 1<=d<=T: edges i~i+d for all i = r mod s. Each residue gets degree 3.
// Prune when an orbit closes a cycle of length in {4,8,...,Lmax}. Report survivors (all residues degree 3).
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define O 4096
int s,T,Lmax; int od[64][16],on[64]; // offsets (signed) per residue
int deg[64]; long long nodes,sols; unsigned char vis[2*O]; int tgt,home;
static inline int md(int x){x%=s;return x<0?x+s:x;}
int dfs(int x,int len){ int rem=tgt-len; if(abs(x-home)>rem*T) return 0; int r=md(x);
  for(int k=0;k<on[r];k++){int y=x+od[r][k];
    if(y==home){ if(len+1==tgt) return 1; continue;}
    if(len+1>=tgt||vis[y+O]) continue; vis[y+O]=1; int f=dfs(y,len+1); vis[y+O]=0; if(f) return 1;}
  return 0;}
int bad(int r,int d){ // cycle through edge r -- r+d of forbidden length
  for(int L=4;L<=Lmax;L*=2){ tgt=L; home=r; vis[r+O]=1; int b=r+d; vis[b+O]=1; int f=0; int rb=md(b);
    for(int k=0;k<on[rb]&&!f;k++){int y=b+od[rb][k]; if(y==r) continue; if(vis[y+O]) continue; vis[y+O]=1; f=dfs(y,2); vis[y+O]=0;}
    vis[r+O]=vis[b+O]=0; if(f) return 1;}
  return 0;}
void pr(){printf("  s=%d T=%d:",s,T); for(int r=0;r<s;r++){printf(" [%d:",r); for(int k=0;k<on[r];k++)printf("%+d",od[r][k]); printf("]");} printf("\n"); fflush(stdout);}
void rec(){ nodes++; int r=-1; for(int i=0;i<s;i++) if(deg[i]<3){r=i;break;} if(r<0){ sols++; if(sols<=3) pr(); return; }
  for(int d=1;d<=T;d++) for(int sg=-1;sg<=1;sg+=2){ int dd=sg*d; int q=md(r+dd);
    // avoid duplicate edges: offset dd at r must not exist; for q==r (d multiple of s) the orbit adds +2 degree at r
    int dup=0; for(int k=0;k<on[r];k++) if(od[r][k]==dd) dup=1; if(dup) continue;
    if(q==r){ if(deg[r]+2>3) continue; } else if(deg[q]>=3) continue;
    od[r][on[r]++]=dd; od[q][on[q]++]=-dd; deg[r]++; deg[q]++;
    if(!bad(r,dd)) rec();
    on[r]--; on[q]--; deg[r]--; deg[q]--;
    if(sols>=1000000) return; }
}
int main(int c,char**v){ int smax=atoi(v[1]); T=atoi(v[2]); Lmax=atoi(v[3]);
  for(s=2;s<=smax;s+=2){ memset(deg,0,sizeof deg); memset(on,0,sizeof on); nodes=sols=0; rec(); printf("s=%d T=%d Lmax=%d survivors=%lld nodes=%lld\n",s,T,Lmax,sols,nodes); fflush(stdout);} }
