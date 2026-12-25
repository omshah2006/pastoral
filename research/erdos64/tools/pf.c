#include <stdio.h>
#include <string.h>
#include <stdint.h>
/* reads graph6 lines; prints those with no cycle of length 8 or 16 (C4 assumed absent by geng -f) */
static int n, adj[64][4], deg[64];
static int target, found, start;
static void dfs(int v, uint64_t used, int len){
  if(found) return;
  for(int i=0;i<deg[v];i++){int w=adj[v][i];
    if(w==start){ if(len+1==target && len>=2){found=1;return;} continue;}
    if(w<start || (used>>w&1) || len+1>=target) continue;
    dfs(w, used|1ULL<<w, len+1); if(found) return;}
}
static int hascycle(int L){ target=L; found=0;
  for(start=0;start<n && !found;start++) dfs(start,1ULL<<start,0);
  return found;}
int main(){ char s[256];
  while(fgets(s,sizeof s,stdin)){ int k=0; n=s[0]-63; memset(deg,0,sizeof deg);
    int bit=0; unsigned char *p=(unsigned char*)s+1; int byte=0,bi=6;
    for(int j=1;j<n;j++) for(int i=0;i<j;i++){
      if(bi==6){byte=(*p++)-63;bi=0;}
      int b=(byte>>(5-bi))&1; bi++;
      if(b){adj[i][deg[i]++]=j; adj[j][deg[j]++]=i;} }
    (void)k;(void)bit;
    if(!hascycle(8) && !hascycle(16)) fputs(s,stdout);
  }}
