// Profiles of 3-terminal cubic pieces Y = H - y (H connected cubic, read as graph6 on stdin) that have no internal
// cycle of length 8 or 16 (input is expected to have girth >= 5, so no 4-cycles; checked anyway).
// Output one line per piece: nY m01 m02 m12 (bitmasks of t_i-t_j path lengths inside Y), canonical (masks sorted).
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#define MX 32
int n, adj[MX][3], deg[MX], dead;
static int g6(const char*s){ n=s[0]-63; memset(deg,0,sizeof deg); int k=0,bit=5; const char*p=s+1;
  for(int j=1;j<n;j++) for(int i=0;i<j;i++){ int b=((*p-63)>>bit)&1; if(--bit<0){bit=5;p++;} if(b){ if(deg[i]>=3||deg[j]>=3) return 0; adj[i][deg[i]++]=j; adj[j][deg[j]++]=i; } }
  for(int i=0;i<n;i++) if(deg[i]!=3) return 0; return 1; }
int on[MX], start, found;
static void cyc(int v,int len,int L){ if(found) return;
  for(int k=0;k<3;k++){ int w=adj[v][k]; if(w==dead) continue;
    if(w==start && len+1==L && len>=2){ found=1; return; }
    if(on[w]||w<start||len+1>=L) continue; on[w]=1; cyc(w,len+1,L); on[w]=0; if(found) return; } }
static int hascycle(int L){ found=0; for(start=0;start<n&&!found;start++){ if(start==dead) continue; memset(on,0,sizeof on); on[start]=1; cyc(start,0,L);} return found; }
uint32_t mask; int tgt;
static void paths(int v,int len){ for(int k=0;k<3;k++){ int w=adj[v][k]; if(w==dead) continue; if(w==tgt){ mask|=1u<<(len+1); continue;} if(on[w]) continue; on[w]=1; paths(w,len+1); on[w]=0; } }
static uint32_t pm(int s,int t){ mask=0; tgt=t; memset(on,0,sizeof on); on[s]=1; paths(s,0); return mask; }
int main(){ char line[256];
  while(fgets(line,sizeof line,stdin)){ line[strcspn(line,"\n")]=0; if(!g6(line)) continue;
    for(dead=0;dead<n;dead++){
      if(hascycle(4)||hascycle(8)||hascycle(16)) continue;
      int t0=adj[dead][0],t1=adj[dead][1],t2=adj[dead][2];
      uint32_t m[3]={pm(t0,t1),pm(t0,t2),pm(t1,t2)};
      for(int i=0;i<3;i++)for(int j=i+1;j<3;j++) if(m[j]<m[i]){uint32_t x=m[i];m[i]=m[j];m[j]=x;}
      printf("%d %u %u %u %s %d\n",n-1,m[0],m[1],m[2],line,dead); } }
  return 0; }
