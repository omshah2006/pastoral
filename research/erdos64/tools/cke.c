// Hamiltonian cubic: H = cycle 0..n-1, chords matching m[]. Search for matchings with no power cycle
// using <= K chords (K=99: all cycles). Pruning valid: cycles of partial graph persist.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int n,K,m[1024],vis[1024]; long long nodes,lim; int bad;
int nxt[1024],prv[1024]; // next/prev matched endpoint along H
static int pw(int L){ return L>=4 && (L&(L-1))==0; }
int start;
void dfs(int v,int len,int ch,int came_by_chord){ // at endpoint v
  if(bad) return;
  // options: chord (if not came by chord), arc to nxt, arc to prv (if not came along that arc - handled via vis)
  if(!came_by_chord){ int w=m[v];
    if(w==start){ if(pw(len+1)) {bad=1;return;} }
    else if(!vis[w] && ch<K){ vis[w]=1; dfs(w,len+1,ch+1,1); vis[w]=0; } }
  else {
    int w=nxt[v], d=(w-v+n)%n; if(w==start){ if(pw(len+d)) {bad=1;return;} } else if(!vis[w]){vis[w]=1;dfs(w,len+d,ch,0);vis[w]=0;}
    w=prv[v]; d=(v-w+n)%n; if(w==start){ if(pw(len+d)) {bad=1;return;} } else if(!vis[w]){vis[w]=1;dfs(w,len+d,ch,0);vis[w]=0;}
    return; }
  // arrived by arc: continue along arc in same direction possible too (walking H through endpoint without chord is impossible: endpoint has degree 3, can go chord or the other arc)
}
// arrival by arc: we must know direction; handle by separate function
void dfs2(int v,int len,int ch,int dir){ // arrived at v walking H in direction dir (+1 means came from prv)
  if(bad) return;
  int w=m[v];
  if(w==start){ if(pw(len+1)){bad=1;return;} }
  else if(!vis[w] && ch<K){ vis[w]=1;
     // from w go either direction along H
     int u=nxt[w],d=(u-w+n)%n; if(u==start){ if(pw(len+1+d)){bad=1;} } else if(!vis[u]){vis[u]=1;dfs2(u,len+1+d,ch+1,1);vis[u]=0;}
     if(bad){vis[w]=0;return;}
     u=prv[w];d=(w-u+n)%n; if(u==start){ if(pw(len+1+d)){bad=1;} } else if(!vis[u]){vis[u]=1;dfs2(u,len+1+d,ch+1,-1);vis[u]=0;}
     vis[w]=0; if(bad) return; }
  // continue straight along H
  int u = dir>0?nxt[v]:prv[v]; int d = dir>0?(u-v+n)%n:(v-u+n)%n;
  if(u==start){ if(pw(len+d)){bad=1;} } else if(!vis[u]){vis[u]=1;dfs2(u,len+d,ch,dir);vis[u]=0;}
}
void links(){ int first=-1,last=-1; for(int i=0;i<n;i++) if(m[i]>=0){ if(first<0)first=i; else {nxt[last]=i;prv[i]=last;} last=i; } nxt[last]=first; prv[first]=last; }
int check_new(int a){ // any power cycle through chord a-m[a] with <=K chords
  links(); bad=0; memset(vis,0,sizeof(int)*n); start=a; vis[a]=1; int b=m[a]; vis[b]=1;
  // cycle starts a -chord-> b then leaves b along H in either direction, ending back at a arriving via H
  int u=nxt[b],d=(u-b+n)%n; if(u==a){ if(pw(1+d)) return 0; } else { vis[u]=1; dfs2(u,1+d,1,1); vis[u]=0; }
  if(bad) return 0;
  u=prv[b]; d=(b-u+n)%n; if(u==a){ if(pw(1+d)) return 0; } else { vis[u]=1; dfs2(u,1+d,1,-1); vis[u]=0; }
  return !bad;
}
// note: dfs2 closing at start: arriving at start via H is fine; arriving via chord would reuse chord a-b (excluded since vis[b])
int rec(){
  if(++nodes>lim) return -1;
  int i=0; while(i<n && m[i]>=0) i++;
  if(i==n) return 1;
  int cand[1024],nc=0;
  for(int j=0;j<n;j++){ if(j==i||m[j]>=0) continue; int d=abs(j-i); if(d<2||d>n-2||(d&1)) continue; cand[nc++]=j; }
  for(int t=nc-1;t>0;t--){int r=rand()%(t+1),z=cand[t];cand[t]=cand[r];cand[r]=z;}
  for(int t=0;t<nc;t++){ int j=cand[t]; m[i]=j;m[j]=i; if(check_new(i)){ int r=rec(); if(r) return r; } m[i]=-1;m[j]=-1; }
  return 0;
}
int main(int argc,char**argv){ n=atoi(argv[1]);K=atoi(argv[2]);lim=atoll(argv[3]);srand(argc>4?atoi(argv[4]):1);
  if(pw(n)){printf("n power\n");return 0;}
  for(int i=0;i<n;i++)m[i]=-1; int r=rec(); printf("n=%d K=%d result=%d nodes=%lld\n",n,K,r,nodes);
  if(r==1&&argc>5){ for(int i=0;i<n;i++) if(m[i]>i) printf("%d %d\n",i,m[i]); }
}
