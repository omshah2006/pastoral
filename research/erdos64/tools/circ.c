// Periodic even-span chord diagrams: p(i)=i+t[i mod s] (mod n), s | n. Involution: t[(r+t[r]) mod s] == -t[r] mod n.
// Search for ones with no power-of-two 2-chord cycle.
#include <stdio.h>
#include <stdlib.h>
int n,s,t[64],set_[64]; long long found;
static int pw(int L){return L>=4&&(L&(L-1))==0;}
static int ok2(int a,int b,int c,int d){
  int P[4]={a,b,c,d}, id[4]={0,0,1,1};
  for(int i=0;i<4;i++)for(int j=i+1;j<4;j++) if(P[j]<P[i]){int x=P[i];P[i]=P[j];P[j]=x;x=id[i];id[i]=id[j];id[j]=x;}
  int ar[4]; for(int i=0;i<4;i++) ar[i]=(i<3?P[i+1]:P[0]+n)-P[i];
  if(id[0]==id[2]) return !pw(ar[0]+ar[2]+2) && !pw(ar[1]+ar[3]+2);
  if(id[0]==id[1]) return !pw(ar[1]+ar[3]+2);
  return !pw(ar[0]+ar[2]+2);}
int P(int i){return (i+t[((i%s)+s)%s])%n;}
int full(){ // check all pairs with first chord at base residue r, partner c anywhere
  for(int r=0;r<s;r++){int a=r,b=P(r);
    for(int c=0;c<n;c++){int d=P(c); if(c==a||c==b||d==a||d==b) continue; if(c>d) continue; if(!ok2(a,b,c,d)) return 0;}}
  return 1;}
void rec(int r){
  if(found) return;
  while(r<s&&set_[r]) r++;
  if(r==s){ if(full()){found++; printf("n=%d s=%d FOUND t=",n,s); for(int i=0;i<s;i++)printf("%d ",t[i]); printf("\n");} return;}
  for(int x=2;x<=n-2;x+=2){ int q=(r+x)%s; int y=n-x;
    if(q==r){ if(x!=y) continue; } // self-paired residue needs x == n/2 (chord to antipode)
    else if(set_[q]) continue;
    t[r]=x; set_[r]=1; if(q!=r){t[q]=y; set_[q]=1;}
    // quick prune: check chord r against itself shifts
    int good=1; int a=r,b=(r+x)%n;
    for(int c=0;c<n&&good;c++){int tc=t[c%s]; if(!set_[c%s]) continue; int d=(c+tc)%n; if(c==a||c==b||d==a||d==b) continue; if(!ok2(a,b,c,d)) good=0;}
    if(good) rec(r+1);
    set_[r]=0; if(q!=r) set_[q]=0; if(found) return; }
}
int main(int c,char**v){ int smax=atoi(v[1]), nmax=atoi(v[2]);
  for(s=2;s<=smax;s+=2) for(n=22;n<=nmax;n+=2){ if(n%s) continue; for(int i=0;i<s;i++)set_[i]=0; found=0; rec(0); }
  printf("done smax=%d nmax=%d\n",smax,nmax);}
