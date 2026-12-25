// Even-span, 2-chord power cycles only. Branch on the unmatched vertex with fewest valid partners.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int n,m[512]; long long nodes,lim;
static int pw(int L){return L>=4&&(L&(L-1))==0;}
static int ok2(int a,int b,int c,int d){
  int P[4]={a,b,c,d}, id[4]={0,0,1,1};
  for(int i=0;i<4;i++)for(int j=i+1;j<4;j++) if(P[j]<P[i]){int t=P[i];P[i]=P[j];P[j]=t;t=id[i];id[i]=id[j];id[j]=t;}
  int ar[4]; for(int i=0;i<4;i++) ar[i]=(i<3?P[i+1]:P[0]+n)-P[i];
  if(id[0]==id[2]) return !pw(ar[0]+ar[2]+2) && !pw(ar[1]+ar[3]+2);
  if(id[0]==id[1]) return !pw(ar[1]+ar[3]+2);
  return !pw(ar[0]+ar[2]+2);}
static int valid(int a,int b){ // can chord a-b be added?
  int d=abs(a-b); if(d<2||d>n-2||(d&1)) return 0;
  for(int c=0;c<n;c++){ if(m[c]<0||c>m[c]) continue; if(!ok2(a,b,c,m[c])) return 0;} return 1;}
int rec(){ if(++nodes>lim) return -1;
  int best=-1,bc=1<<30; static int cand[512][512]; int cnt[512];
  for(int i=0;i<n;i++){ if(m[i]>=0) continue; int k=0;
    for(int j=0;j<n;j++) if(j!=i&&m[j]<0&&valid(i,j)) k++;
    if(k<bc){bc=k;best=i; if(k==0) return 0;} }
  if(best<0) return 1;
  int i=best, list[512], k=0; for(int j=0;j<n;j++) if(j!=i&&m[j]<0&&valid(i,j)) list[k++]=j;
  for(int t=0;t<k;t++){int j=list[t]; m[i]=j;m[j]=i; int r=rec(); if(r) return r; m[i]=m[j]=-1;}
  return 0;}
int main(int c,char**v){n=atoi(v[1]);lim=atoll(v[2]);for(int i=0;i<n;i++)m[i]=-1;
  m[0]=-1; int r=rec(); printf("n=%d result=%d nodes=%lld\n",n,r,nodes);
  if(r==1){for(int i=0;i<n;i++) if(m[i]>i) printf("%d-%d ",i,m[i]); printf("\n");}}
