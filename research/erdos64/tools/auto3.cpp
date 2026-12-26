// Compact transfer automaton for cyclic bandwidth <= T (T<=4), forbidding cycles of length 4,8,..,Lmax.
// Window positions p = 0..W-1 map to vertices i-H .. i+T (i = last processed). Vertex at p stores forward-edge mask (bit d-1: edge to p+d).
// State = masks of positions 0..H (processed part; future vertices hold no forward edges yet) + phase. Packed in 3 x uint64 (4 bits each).
#include <bits/stdc++.h>
using namespace std;
int T,Lmax,H,W; 
struct K{ uint64_t a[3]; uint8_t ph; bool operator==(const K&o)const{return a[0]==o.a[0]&&a[1]==o.a[1]&&a[2]==o.a[2]&&ph==o.ph;} };
struct Hs{ size_t operator()(const K&k)const{ uint64_t h=k.a[0]*0x9E3779B97F4A7C15ULL^k.a[1]*0xC2B2AE3D27D4EB4FULL^k.a[2]*0x165667B19E3779F9ULL^k.ph; return h^(h>>29);} };
static inline int getm(const K&k,int p){ return (k.a[p/16]>>(4*(p%16)))&15; }
static inline void setm(K&k,int p,int m){ k.a[p/16]&=~(15ULL<<(4*(p%16))); k.a[p/16]|=(uint64_t)m<<(4*(p%16)); }
int adjL[64][3],dg[64]; unsigned char vis[64];
void build(const K&k){ memset(dg,0,sizeof dg); for(int p=0;p<W;p++){int m=getm(k,p); for(int d=1;d<=T;d++) if(m>>(d-1)&1){int q=p+d; if(q<W){adjL[p][dg[p]++]=q; adjL[q][dg[q]++]=p;}}} }
bool path(int x,int home,int len,int tgt){ for(int t=0;t<dg[x];t++){int y=adjL[x][t]; if(y==home){ if(len+1==tgt) return true; continue;}
  if(vis[y]||len+1>=tgt) continue; vis[y]=1; bool r=path(y,home,len+1,tgt); vis[y]=0; if(r) return true;} return false;}
bool badE(int u,int v){ for(int L=4;L<=Lmax;L*=2){ memset(vis,0,sizeof vis); vis[u]=vis[v]=1;
  for(int t=0;t<dg[v];t++){int y=adjL[v][t]; if(y==u) continue; vis[y]=1; if(path(y,u,2,L)) return true; vis[y]=0;} } return false;}
vector<K> succ(const K&k){ vector<K> out; build(k); int cur=H+1; // next vertex position
  int c=dg[cur]; int lo=(k.ph<T)?0:3-c, hi=3-c; if(hi<0) return out;
  vector<int> cand; for(int d=1;d<=T;d++){int q=cur+d; if(q<W && dg[q]<3) cand.push_back(d);}
  int m=cand.size();
  for(int mask=0;mask<(1<<m);mask++){ int kk=__builtin_popcount(mask); if(kk<lo||kk>hi) continue;
    build(k); bool ok=true; int fm=0;
    for(int t=0;t<m&&ok;t++) if(mask>>t&1){ int q=cur+cand[t]; adjL[cur][dg[cur]++]=q; adjL[q][dg[q]++]=cur; fm|=1<<(cand[t]-1); if(badE(cur,q)) ok=false; }
    if(!ok) continue;
    K n2; n2.a[0]=n2.a[1]=n2.a[2]=0; setm(n2,0,0);
    // shift: new position p corresponds to old p+1; set mask for cur
    for(int p=0;p+1<=H;p++) setm(n2,p,getm(k,p+1));
    setm(n2,H,fm);
    // drop edges from position 0 that go... (edges with lower endpoint shifted out are lost automatically; old position 0 dropped)
    n2.ph=min<int>(k.ph+1,T); out.push_back(n2); }
  return out; }
int main(int c,char**v){ T=atoi(v[1]); Lmax=atoi(v[2]); H=(Lmax/2)*T; W=H+1+T+1; if(H+1>48||W>64){puts("too big");return 1;}
  unordered_map<K,int,Hs> col; col.reserve(1<<26); // value: -1 = on stack, >=0 = longest path from state
  K s0; s0.a[0]=s0.a[1]=s0.a[2]=0; s0.ph=0;
  // iterative DFS
  struct F{K k; vector<K> s; size_t i; int best;}; vector<F> st; st.push_back({s0,succ(s0),0,0}); col[s0]=-1; bool cyc=false; long long trans=0; int lgst=0;
  while(!st.empty()&&!cyc){ F&f=st.back(); if(f.i<f.s.size()){ K nk=f.s[f.i++]; trans++; auto it=col.find(nk);
      if(it==col.end()){ col[nk]=-1; st.push_back({nk,succ(nk),0,0}); }
      else if(it->second==-1){ cyc=true; } else { f.best=max(f.best,it->second+1);} }
    else { col[f.k]=f.best; int b=f.best; K kk=f.k; st.pop_back(); if(!st.empty()) st.back().best=max(st.back().best,b+1); else lgst=b; if(col.size()%5000000==0) {fprintf(stderr,"%zu states, stack %zu\n",col.size(),st.size());} } }
  printf("T=%d Lmax=%d H=%d states=%zu transitions=%lld %s longest=%d\n",T,Lmax,H,col.size(),trans,cyc?"CYCLE":"ACYCLIC",lgst); }
