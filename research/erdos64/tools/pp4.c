#include <stdio.h>
#include <string.h>
#include <stdint.h>
/* for each cubic graph6 line: delete edge {0, first nbr}; print n and the set of a-b path lengths;
   also longest run of step 1 and step 2 */
static int n, adj[64][4], deg[64], a, b; static uint64_t S;
static void dfs(int v, uint64_t used, int len){
  for(int i=0;i<deg[v];i++){int w=adj[v][i];
    
    if(w==b){S|=1ULL<<(len+1);continue;}
    if(used>>w&1) continue; dfs(w,used|1ULL<<w,len+1);} }

static int eu[200],ev[200],ne;
static int conn_without(int x,int y){int seen[64]={0},st[64],sp=0;seen[0]=1;st[sp++]=0;int cnt=1;
 while(sp){int v=st[--sp];for(int i=0;i<deg[v];i++){int w=adj[v][i];
  int k=-1;for(int e=0;e<ne;e++)if((eu[e]==v&&ev[e]==w)||(eu[e]==w&&ev[e]==v)){k=e;break;}
  if(k==x||k==y)continue; if(!seen[w]){seen[w]=1;cnt++;st[sp++]=w;}}}
 return cnt==n;}
static int threeconn(){ne=0;for(int v=0;v<n;v++)for(int i=0;i<deg[v];i++)if(adj[v][i]>v){eu[ne]=v;ev[ne]=adj[v][i];ne++;}
 for(int x=0;x<ne;x++)for(int y=x;y<ne;y++)if(!conn_without(x,y))return 0;return 1;}
int run(uint64_t s,int step){int best=0;for(int i=0;i<64;i++){int k=0;while(i+k*step<64&&(s>>(i+k*step)&1))k++;if(k>best)best=k;}return best;}
int main(){char s[512];
 while(fgets(s,sizeof s,stdin)){n=s[0]-63;memset(deg,0,sizeof deg);unsigned char*p=(unsigned char*)s+1;int byte=0,bi=6;
  for(int j=1;j<n;j++)for(int i=0;i<j;i++){if(bi==6){byte=(*p++)-63;bi=0;}int bt=(byte>>(5-bi))&1;bi++;if(bt){adj[i][deg[i]++]=j;adj[j][deg[j]++]=i;}}
  a=-1;b=-1;for(int i=0;i<n;i++)if(deg[i]==2){if(a<0)a=i;else b=i;}S=0;dfs(a,1ULL<<a,0);
  adj[a][deg[a]++]=b;adj[b][deg[b]++]=a; int tc=threeconn(); deg[a]--;deg[b]--; if(!tc) continue;
  int mn=64,mx=0,c=0;for(int i=0;i<64;i++)if(S>>i&1){if(i<mn)mn=i;mx=i;c++;}
  printf("%llx %d min %d max %d count %d run1 %d run2 %d\n",(unsigned long long)S,n,mn,mx,c,run(S,1),run(S,2));}}
