// Random 3-connected-ish cubic graphs (pairing model, simple, girth>=5): for sampled edge pairs L,R, enumerate cycles through both
// of length <= LMAX; report gcd of differences and whether two lengths differ by 1 or 2.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int n,adj[512][3],LMAX; unsigned char vis[512]; unsigned long long lens[4]; // bitset up to 255
int La,Lb,Ra,Rb;
void add(int L){lens[L>>6]|=1ULL<<(L&63);}
int isR(int x,int y){return (x==Ra&&y==Rb)||(x==Rb&&y==Ra);}
void dfs(int x,int len,int usedR){ // path from Lb ... x, started La-Lb; close at La
  for(int k=0;k<3;k++){int y=adj[x][k];
    if(y==La){ if(len+1>=3 && !(x==Lb) && (usedR||isR(x,y))) add(len+1); continue;}
    if(vis[y]||len+1>=LMAX) continue;
    vis[y]=1; dfs(y,len+1,usedR||isR(x,y)); vis[y]=0;}
}
int gen(){ int pts[1536]; for(int i=0;i<3*n;i++)pts[i]=i/3;
  for(int i=3*n-1;i>0;i--){int j=rand()%(i+1),t=pts[i];pts[i]=pts[j];pts[j]=t;}
  int d[512]={0}; for(int i=0;i<3*n;i+=2){int a=pts[i],b=pts[i+1]; if(a==b) return 0; for(int k=0;k<d[a];k++) if(adj[a][k]==b) return 0; adj[a][d[a]++]=b; adj[b][d[b]++]=a;}
  // girth >=5 via BFS depth 2
  for(int v=0;v<n;v++){int dist[512]; memset(dist,-1,sizeof(int)*n); int q[512],h=0,t=0; q[t++]=v; dist[v]=0; int par[512]; par[v]=-1;
    while(h<t){int x=q[h++]; if(dist[x]>=2) continue; for(int k=0;k<3;k++){int y=adj[x][k]; if(y==par[x]) continue; if(dist[y]>=0) return 0; dist[y]=dist[x]+1; par[y]=x; q[t++]=y;}}}
  return 1;}
int main(int c,char**v){ n=atoi(v[1]); int graphs=atoi(v[2]),pairs=atoi(v[3]); LMAX=atoi(v[4]); srand(atoi(v[5]));
  long tot=0,ok=0,ok12=0,inconc=0;
  for(int gI=0;gI<graphs;gI++){ while(!gen()); 
    for(int p=0;p<pairs;p++){ int a=rand()%n,b=adj[a][rand()%3],cc=rand()%n,dd=adj[cc][rand()%3];
      if(a==cc&&b==dd||a==dd&&b==cc) {p--; continue;}
      La=a;Lb=b;Ra=cc;Rb=dd; memset(lens,0,sizeof lens); memset(vis,0,n); vis[La]=vis[Lb]=1; dfs(Lb,1,isR(La,Lb)); 
      int first=-1,g=0,d12=0,prev=-1; for(int L=0;L<256;L++) if(lens[L>>6]>>(L&63)&1){ if(first<0)first=L; int x=L-first; while(x){int t=g%x; g=x; x=t;} if(prev>=0&&L-prev<=2)d12=1; prev=L;}
      tot++; if(g==1||g==2) ok++; else inconc++; if(d12) ok12++; }
  }
  printf("n=%d graphs=%d pairs=%ld  gcd in{1,2}: %ld  inconclusive: %ld  two lengths differ by 1 or 2: %ld  (cycles <= %d)\n",n,graphs,tot,ok,inconc,ok12,LMAX);}
