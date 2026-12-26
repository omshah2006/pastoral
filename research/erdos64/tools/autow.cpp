// Transfer automaton for cubic graphs of bandwidth <= T, forbidding cycles of length 4,8,...,Lmax.
// State after processing vertex i (all vertices <= i have final degree; first T vertices may be deficient = relaxation):
// edges with at least one endpoint in [i-H, i], H = (Lmax/2)*T, stored relative to i; plus phase counter (min(i+1,T)).
// Decide: does the state graph reachable from the empty start contain a cycle (=> arbitrarily long / infinite strips)?
// If not, the longest path N bounds the number of vertices of any such graph.
#include <bits/stdc++.h>
using namespace std;
int T,Lmax,H;
typedef vector<pair<int,int>> St; // edges (a<b) relative to i; phase stored as extra pair (-999,phase)
map<St,int> id; vector<St> sts; vector<int> color, longest, nxt; vector<vector<pair<int,int>>> nedge; long long trans=0; bool cyc=false; int maxlong=0;
struct G{ map<int,vector<int>> a; };
bool pathlen(G&g,int x,int home,int len,int tgt,set<int>&vis){
  for(int y:g.a[x]){ if(y==home){ if(len+1==tgt) return true; continue;} if(vis.count(y)||len+1>=tgt) continue;
    vis.insert(y); bool r=pathlen(g,y,home,len+1,tgt,vis); vis.erase(y); if(r) return true;}
  return false;}
bool badEdge(G&g,int u,int v){ // cycle through uv of forbidden length (uv already in g)
  for(int L=4;L<=Lmax;L*=2){ set<int> vis={u,v}; for(int y:g.a[v]){ if(y==u) continue; vis.insert(y); bool r=pathlen(g,y,u,2,L,vis); vis.erase(y); if(r) return true;} }
  return false;}
vector<St> succ(const St&s){
  int phase=0; G g; vector<pair<int,int>> E;
  for(auto&e:s){ if(e.first==-999){phase=e.second;continue;} E.push_back(e); g.a[e.first].push_back(e.second); g.a[e.second].push_back(e.first);}
  // process vertex 1 (relative to old i=0)
  int c=g.a[1].size(); vector<St> out;
  vector<int> cand; for(int d=2;d<=T+1;d++){ int j=d; if((int)g.a[j].size()<3) cand.push_back(j);} // j = 1+(d-1)... targets 2..T+1
  int needMin = (phase<T)?0:3-c, needMax=3-c; if(needMax<0) return out;
  // enumerate subsets of cand of size in [needMin,needMax]
  int m=cand.size();
  for(int mask=0;mask<(1<<m);mask++){ int k=__builtin_popcount(mask); if(k<needMin||k>needMax) continue;
    G h=g; bool ok=true; vector<pair<int,int>> NE=E;
    for(int t=0;t<m&&ok;t++) if(mask>>t&1){ int j=cand[t]; h.a[1].push_back(j); h.a[j].push_back(1); NE.push_back({1,j}); if(badEdge(h,1,j)) ok=false; }
    if(!ok) continue;
    // shift by 1, drop edges with both endpoints < 1-H (relative to new i=1 means rel < -H)
    St ns; for(auto&e:NE){ int a=e.first-1,b=e.second-1; if(a>b) swap(a,b); if(b< -H) continue; if(a< -H) continue; ns.push_back({a,b}); }
    sort(ns.begin(),ns.end()); ns.push_back({-999,min(phase+1,T)}); out.push_back(ns); }
  return out; }
int getid(const St&s){ auto it=id.find(s); if(it!=id.end()) return it->second; int k=sts.size(); id[s]=k; sts.push_back(s); color.push_back(0); longest.push_back(0); nxt.push_back(-1); return k;}
int dfs(int u){ // returns longest path length from u; sets cyc
  color[u]=1; int best=0; vector<St> ss=succ(sts[u]); trans+=ss.size();
  for(auto&s:ss){ int v=getid(s); if(color[v]==1){ cyc=true; continue;} if(color[v]==0) dfs(v); if(longest[v]+1>best){best=longest[v]+1; nxt[u]=v;} if(cyc) break; }
  color[u]=2; longest[u]=best; return best;}
int main(int c,char**v){ T=atoi(v[1]); Lmax=atoi(v[2]); H=(Lmax/2)*T;
  St s0; s0.push_back({-999,0}); // empty, i=-1 conceptually; processing "vertex 1" relative = vertex 0
  int r=getid(s0); dfs(r);
  int u=r,i=0; while(u>=0){ printf("STEP %d:",i); for(auto&e:sts[u]) if(e.first!=-999) printf(" %d,%d",e.first,e.second); printf("\n"); u=nxt[u]; i++; }
  printf("T=%d Lmax=%d H=%d states=%zu transitions=%lld %s longest=%d\n",T,Lmax,H,sts.size(),trans,cyc?"CYCLE (infinite strips not excluded)":"ACYCLIC",longest[r]); }
