// For each graph6 input: report #vertices and #edges NOT on any power-of-two cycle.
#include <stdio.h>
#include <string.h>
int n, adj[64][64], deg[64], A[64][64], vis[64], tgt, s, onv[64], one[64][64];
int path[70];
void dfs(int x,int len){ // found path s..x of length len
  for(int k=0;k<deg[x];k++){int y=adj[x][k];
    if(y==s && len+1==tgt){ for(int i=0;i<=len;i++){onv[path[i]]=1; int a=path[i], b=(i<len)?path[i+1]:s; one[a][b]=one[b][a]=1;} continue;}
    if(vis[y]||len+1>=tgt||y<s) continue; vis[y]=1; path[len+1]=y; dfs(y,len+1); vis[y]=0;}
}
int main(){ char line[1000]; long tot=0, badv=0, bade=0; int worst=0;
 while(fgets(line,1000,stdin)){ n=line[0]-63; memset(A,0,sizeof A); int k=0;
  for(int j=1;j<n;j++)for(int i=0;i<j;i++){int c=line[1+k/6]-63; if(c&(1<<(5-k%6))) A[i][j]=A[j][i]=1; k++;}
  for(int i=0;i<n;i++){deg[i]=0; for(int j=0;j<n;j++) if(A[i][j]) adj[i][deg[i]++]=j;}
  memset(onv,0,sizeof onv); memset(one,0,sizeof one);
  for(tgt=4;tgt<=n;tgt*=2) for(s=0;s<n;s++){ memset(vis,0,sizeof vis); vis[s]=1; path[0]=s; dfs(s,0);}
  int bv=0,be=0; for(int i=0;i<n;i++){ if(!onv[i]) bv++; for(int j=i+1;j<n;j++) if(A[i][j]&&!one[i][j]) be++;}
  tot++; if(bv) badv++; if(be) bade++;
  if(bv>worst){worst=bv; printf("new worst: %d vertices off power cycles (edges %d): %s",bv,be,line);}
 }
 printf("graphs=%ld with_bad_vertex=%ld with_bad_edge=%ld\n",tot,badv,bade);}
