// C port of line_verify.py (independent of line.c): branch on 0,1,-1,2,-2,...; cycle test = plain simple-path enumeration, no distance pruning.
#include <stdio.h>
#include <stdlib.h>
#define O 5000
#define N 1000000
int T,LM,W,m[2*O],lo,hi,extlo,exthi; char seen[2*O],isL[256]; long long nodes;
int go(int x,int l,int a,int b){ int nb[3]={x-1,x+1,m[x+O]};
  for(int i=0;i<3;i++){int y=nb[i]; if(y==N)continue;
    if(y==a){ if(x==b)continue; if(isL[l+1])return 1; continue;}
    if(y<lo||y>hi||seen[y+O]||l+1>=LM)continue;
    seen[y+O]=1; int r=go(y,l+1,a,b); seen[y+O]=0; if(r)return 1;}
  return 0;}
int rec(){ nodes++; int i=0; while(m[i+O]!=N) i=i>0?-i:-i+1; if(abs(i)>W) return 1;
  for(int x=-T;x<=T;x++){ int j=i+x; if(abs(x)<2||m[j+O]!=N)continue;
    int sl=lo,sh=hi; m[i+O]=j;m[j+O]=i; if(i<lo)lo=i; if(j<lo)lo=j; if(i>hi)hi=i; if(j>hi)hi=j;
    seen[i+O]=seen[j+O]=1; int b=go(j,1,i,j); seen[i+O]=seen[j+O]=0; int r=0;
    if(!b){ if(lo<extlo)extlo=lo; if(hi>exthi)exthi=hi; r=rec(); }
    m[i+O]=m[j+O]=N; lo=sl;hi=sh; if(r) return 1;}
  return 0;}
int main(int c,char**v){ T=atoi(v[1]);W=atoi(v[2]); for(int i=3;i<c;i++){int L=atoi(v[i]);isL[L]=1;if(L>LM)LM=L;}
  for(int i=0;i<2*O;i++)m[i]=N; int r=rec(); printf("T=%d W=%d LM=%d %s nodes=%lld extent=[%d,%d]\n",T,W,LM,r?"SURVIVOR":"closed",nodes,extlo,exthi);}
