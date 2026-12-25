#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int n,K,m[1024],vis[1024]; long long nodes,lim; int bad;
int nxt[1024],prv[1024];
static int pw(int L){ return L>=4 && (L&(L-1))==0; }
int start;
void dfs2(int v,int len,int ch,int dir){
  if(bad) return;
  int w=m[v];
  if(w==start){ if(pw(len+1)){bad=1;return;} }
  else if(!vis[w] && ch<K){ vis[w]=1;
     int u=nxt[w],d=(u-w+n)%n; if(u==start){ if(pw(len+1+d)){bad=1;} } else if(!vis[u]){vis[u]=1;dfs2(u,len+1+d,ch+1,1);vis[u]=0;}
     if(bad){vis[w]=0;return;}
     u=prv[w];d=(w-u+n)%n; if(u==start){ if(pw(len+1+d)){bad=1;} } else if(!vis[u]){vis[u]=1;dfs2(u,len+1+d,ch+1,-1);vis[u]=0;}
     vis[w]=0; if(bad) return; }
  int u = dir>0?nxt[v]:prv[v]; int d = dir>0?(u-v+n)%n:(v-u+n)%n;
  if(u==start){ if(pw(len+d)){bad=1;} } else if(!vis[u]){vis[u]=1;dfs2(u,len+d,ch,dir);vis[u]=0;}
}
void links(){ int first=-1,last=-1; for(int i=0;i<n;i++) if(m[i]>=0){ if(first<0)first=i; else {nxt[last]=i;prv[i]=last;} last=i; } nxt[last]=first; prv[first]=last; }
int check_new(int a){
  links(); bad=0; memset(vis,0,sizeof(int)*n); start=a; vis[a]=1; int b=m[a]; vis[b]=1;
  int u=nxt[b],d=(u-b+n)%n; if(u==a){ if(pw(1+d)) return 0; } else { vis[u]=1; dfs2(u,1+d,1,1); vis[u]=0; }
  if(bad) return 0;
  u=prv[b]; d=(b-u+n)%n; if(u==a){ if(pw(1+d)) return 0; } else { vis[u]=1; dfs2(u,1+d,1,-1); vis[u]=0; }
  return !bad;
}
int s,t[64],set_[64]; long long found; int Kmax;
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
int kcheck(){ for(int i=0;i<n;i++) m[i]=P(i); for(int r=0;r<s;r++){ if(!check_new(r)) return 0;} return 1; }
void rec(int r){
  if(found) return;
  while(r<s&&set_[r]) r++;
  if(r==s){ if(full() && kcheck()){found++; printf("n=%d s=%d FOUND t=",n,s); for(int i=0;i<s;i++)printf("%d ",t[i]); printf("\n");} return;}
  for(int x=2;x<=n-2;x++){ int q=(r+x)%s; int y=n-x;
    if(q==r){ if(x!=y) continue; } // self-paired residue needs x == n/2 (chord to antipode)
    else if(set_[q]) continue;
    t[r]=x; set_[r]=1; if(q!=r){t[q]=y; set_[q]=1;}
    // quick prune: check chord r against itself shifts
    int good=1; int a=r,b=(r+x)%n;
    for(int c=0;c<n&&good;c++){int tc=t[c%s]; if(!set_[c%s]) continue; int d=(c+tc)%n; if(c==a||c==b||d==a||d==b) continue; if(!ok2(a,b,c,d)) good=0;}
    if(good) rec(r+1);
    set_[r]=0; if(q!=r) set_[q]=0; if(found) return; }
}
int main(int c,char**v){ int smax=atoi(v[1]), nmax=atoi(v[2]); K=atoi(v[3]); lim=0;
  for(s=1;s<=smax;s++) for(n=22;n<=nmax;n+=2){ if(n%s) continue; if((n&(n-1))==0) continue; for(int i=0;i<s;i++)set_[i]=0; found=0; rec(0); }
  printf("done smax=%d nmax=%d\n",smax,nmax);}
