// Even-span chord diagrams on C_n. Forbid power-of-two cycles that use exactly 2 chords
// (mode 2 = all 2-chord cycles; mode 1 = only those through two consecutive vertices).
#include <stdio.h>
#include <stdlib.h>
int n,mode,m[256]; long long nodes,lim,sols;
static int pw(int L){return L>=4&&(L&(L-1))==0;}
int ok2(int a,int b,int c,int d){ // chords a-b, c-d, all distinct
  int P[4]={a,b,c,d}, id[4]={0,0,1,1};
  // sort positions
  for(int i=0;i<4;i++)for(int j=i+1;j<4;j++) if(P[j]<P[i]){int t=P[i];P[i]=P[j];P[j]=t;t=id[i];id[i]=id[j];id[j]=t;}
  int ar[4]; for(int i=0;i<4;i++) ar[i]=(i<3?P[i+1]:P[0]+n)-P[i]; // arc i between P[i],P[i+1]
  if(id[0]==id[2]){ // crossing
    if(pw(ar[0]+ar[2]+2)) return 0; if(pw(ar[1]+ar[3]+2)) return 0; }
  else if(id[0]==id[1]){ // chords P0P1 and P2P3: cycle uses arcs 1 and 3
    if(pw(ar[1]+ar[3]+2)) return 0; }
  else { // id[0]==id[3]: chords P0P3, P1P2: arcs 0 and 2
    if(pw(ar[0]+ar[2]+2)) return 0; }
  return 1;}
int adjacent(int x,int y){int d=abs(x-y); return d==1||d==n-1;}
int check(int a){int b=m[a];
  for(int c=0;c<n;c++){ if(m[c]<0||c==a||c==b||c>m[c]) continue; int d=m[c];
    if(mode==1 && !(adjacent(a,c)||adjacent(a,d)||adjacent(b,c)||adjacent(b,d))) continue;
    if(!ok2(a,b,c,d)) return 0;}
  return 1;}
int rec(){ if(++nodes>lim) return -1;
  int i=0; while(i<n&&m[i]>=0)i++; if(i==n){sols++; return 1;}
  for(int j=i+2;j<n;j+=2){ if(m[j]>=0) continue; if(i==0&&j==n-1) continue;
    m[i]=j;m[j]=i; if(check(i)){int r=rec(); if(r) return r;} m[i]=m[j]=-1;}
  return 0;}
int main(int c,char**v){n=atoi(v[1]);mode=atoi(v[2]);lim=atoll(v[3]);for(int i=0;i<n;i++)m[i]=-1;
  int r=rec(); printf("n=%d mode=%d result=%d nodes=%lld\n",n,mode,r,nodes);
  if(r==1){for(int i=0;i<n;i++) if(m[i]>i) printf("%d-%d ",i,m[i]); printf("\n");}}
