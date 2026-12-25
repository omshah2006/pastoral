#include <stdio.h>
#include <string.h>
#include <stdlib.h>
typedef unsigned __int128 u128;
static int n, adj[128][8], deg[128], eid[128][128], ne, L;
static u128 *cyc; static int nc, cap;
static int start; static int path[64];
static void add(u128 m){ if(nc==cap){cap=cap?cap*2:1024;cyc=realloc(cyc,cap*sizeof(u128));} cyc[nc++]=m; }
static void dfs(int v,int len,unsigned long long *used,u128 m){
  for(int i=0;i<deg[v];i++){int w=adj[v][i];
    if(w==start&&len>=2){ /* count each cycle once: require path[1]<last vertex */
      if(path[1]<v) add(m|((u128)1<<eid[v][w])); continue;}
    if(w<=start||(used[w>>6]>>(w&63)&1)||len+1>=L) continue;
    used[w>>6]|=1ULL<<(w&63); path[len+1]=w; dfs(w,len+1,used,m|((u128)1<<eid[v][w])); used[w>>6]&=~(1ULL<<(w&63));}}
int main(int argc,char**argv){ L=atoi(argv[1]); char s[1024];
 while(fgets(s,sizeof s,stdin)){ n=s[0]-63; memset(deg,0,sizeof deg); ne=0; unsigned char*p=(unsigned char*)s+1;int byte=0,bi=6;
  for(int j=1;j<n;j++)for(int i=0;i<j;i++){if(bi==6){byte=(*p++)-63;bi=0;}int b=(byte>>(5-bi))&1;bi++;
   if(b){adj[i][deg[i]++]=j;adj[j][deg[j]++]=i;eid[i][j]=eid[j][i]=ne++;}}
  nc=0; for(start=0;start<n;start++){unsigned long long used[2]={0,0};used[start>>6]|=1ULL<<(start&63);path[0]=start;dfs(start,0,used,0);}
  int none=0,paired=0,ok=0;
  for(int e=0;e<ne;e++){ u128 all=~(u128)0; int any=0;
    for(int c=0;c<nc;c++) if(cyc[c]>>e&1){all&=cyc[c];any=1;}
    if(!any) none++; else { all&=~((u128)1<<e); if(all) paired++; else ok++; } }
  printf("n=%d L=%d cycles=%d edges=%d no_short_cycle=%d paired=%d separated=%d\n",n,L,nc,ne,none,paired,ok); }}
