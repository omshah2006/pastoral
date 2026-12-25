// Hamiltonian cubic graph = cycle 0..n-1 + perfect matching of chords.
// Find matching s.t. no cycle using 1 or 2 chords has power-of-two length (>=4).
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
int n, m[512], ord[512]; long long nodes, lim;
static int pw(int L){ return L>=4 && (L&(L-1))==0; }
static int okpair(int a,int b,int c,int e){ // a<b, c<e chords
  if(a>c){int t;t=a;a=c;c=t;t=b;b=e;e=t;}
  if(c<b && b<e){ // crossing a<c<b<e
    int A1=c-a,A2=b-c,A3=e-b,A4=n-(e-a);
    if(pw(A1+A3+2)||pw(A2+A4+2)) return 0;
  } else if(e<b){ // nested a<c<e<b: arcs [a,c],[c,e],[e,b],[b,a]
    int A1=c-a,A3=b-e,A4=n-(b-a);
    // cycle: a-b chord, b->...wrap? use arcs a..c and e..b: a->c arc, c-e chord, e->b arc, b-a chord
    if(pw(A1+A3+2)) return 0;
    // the other: c..e arc + wrap arc b..a : c-e chord inside, can't join to a-b both... cycle: a->c? no. arc c-e plus chord gives 1-chord.
    (void)A4;
  } else { // disjoint a<b<c<e
    int A2=c-b,A4=n-(e-a);
    if(pw(A2+A4+2)) return 0;
  }
  return 1;
}
int matched[512];
int rec(int k){ // k = number of chords placed
  if(++nodes>lim) return -1;
  int i=0; while(i<n && m[i]>=0) i++;
  if(i==n) return 1;
  // random order of partners
  int cand[512],nc=0;
  for(int j=0;j<n;j++){ if(j==i||m[j]>=0) continue; int d=abs(j-i); if(d<2||d>n-2) continue;
    int a=i<j?i:j,b=i<j?j:i; d=b-a; if(pw(d+1)||pw(n-d+1)) continue;
    int ok=1; for(int x=0;x<n&&ok;x++) if(m[x]>x){ if(!okpair(a,b,x,m[x])) ok=0; }
    if(ok) cand[nc++]=j; }
  for(int t=nc-1;t>0;t--){int r=rand()%(t+1),z=cand[t];cand[t]=cand[r];cand[r]=z;}
  for(int t=0;t<nc;t++){ int j=cand[t]; m[i]=j;m[j]=i; int r=rec(k+1); if(r) return r; m[i]=-1;m[j]=-1; }
  return 0;
}
int main(int argc,char**argv){ n=atoi(argv[1]); lim=atoll(argv[2]); srand(argc>3?atoi(argv[3]):1);
  for(int i=0;i<n;i++)m[i]=-1; int r=rec(0);
  printf("n=%d result=%d nodes=%lld\n",n,r,nodes);
  if(r==1){ for(int i=0;i<n;i++) if(m[i]>i) printf("%d-%d ",i,m[i]); printf("\n"); }
}
