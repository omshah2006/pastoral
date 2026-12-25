#include <stdio.h>
#include <string.h>
/* for each cubic graph: count cycles of each length (total, and through edge {0,adj0[0]}) and print parities */
static int n,adj[64][4],deg[64],start,a,b; static long tot[64],thr[64];
static void dfs(int v,unsigned long long used,int len,int has){
  for(int i=0;i<deg[v];i++){int w=adj[v][i];
    if(w==start&&len>=2){ /* closing edge v-start */ int h=has||((v==a&&w==b)||(v==b&&w==a)); tot[len+1]++; if(h)thr[len+1]++; continue;}
    if(w<start||(used>>w&1))continue;
    dfs(w,used|1ULL<<w,len+1,has||((v==a&&w==b)||(v==b&&w==a)));}}
int main(){char s[512];
 while(fgets(s,sizeof s,stdin)){n=s[0]-63;memset(deg,0,sizeof deg);unsigned char*p=(unsigned char*)s+1;int byte=0,bi=6;
  for(int j=1;j<n;j++)for(int i=0;i<j;i++){if(bi==6){byte=(*p++)-63;bi=0;}int bt=(byte>>(5-bi))&1;bi++;if(bt){adj[i][deg[i]++]=j;adj[j][deg[j]++]=i;}}
  memset(tot,0,sizeof tot);memset(thr,0,sizeof thr);a=0;b=adj[0][0];
  for(start=0;start<n;start++)dfs(start,1ULL<<start,0,0);
  /* each cycle counted twice (two directions) */
  printf("tot:");for(int l=3;l<=n;l++)printf("%ld",(tot[l]/2)&1);printf(" thr:");for(int l=3;l<=n;l++)printf("%ld",(thr[l]/2)&1);printf("\n");}}
