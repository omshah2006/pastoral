// Blocks between consecutive pinches: vertices 0..k-1 on a path; x has the chord coming from the left, y the chord to the right;
// all other vertices matched inside; every internal path edge crossed by >=2 chords (counting the two outer ones).
// Power-free inside. A = total lengths of two disjoint paths {0,x}->{k-1,y}; CL, CR = cap lengths 0..x and k-1..y (as bitsets).
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <set>
#include <vector>
#include <numeric>
#include <tuple>
using namespace std; typedef unsigned long long U;
int k,m[64],x,y; long long total=0,rigid=0; bool vis[64];
struct E{int to,id;}; vector<E> g[64]; U S[4]; int src;
const U PW=(1ULL<<4)|(1ULL<<8)|(1ULL<<16)|(1ULL<<32);
bool cyc(int v,int len,int home){ // any power cycle through home (path so far length len)
  int nb[3]={v-1,v+1,m[v]};
  for(int i=0;i<3;i++){int w=nb[i]; if(w<0||w>=k)continue; if(w==home){ if(len>=2&&(PW>>(len+1)&1))return true; continue;}
    if(vis[w]||len>=31)continue; vis[w]=1; bool r=cyc(w,len+1,home); vis[w]=0; if(r)return true;}
  return false;}
bool bad(int a){int b=m[a]; vis[a]=vis[b]=1; bool r=false;
  // start along the chord a->b
  int nb[2]={b-1,b+1}; for(int i=0;i<2&&!r;i++){int w=nb[i]; if(w<0||w>=k||vis[w])continue; vis[w]=1; r=cyc(w,2,a); vis[w]=0;}
  vis[a]=vis[b]=0; return r;}
void en(int v,int len,int fl,int first){ // enumerate simple cycles with minimum vertex src in multigraph; L id 1000, R id 1001
  for(auto&e:g[v]){ int nf=fl|(e.id==1000?1:0)|(e.id==1001?2:0);
    if(e.to==src){ if(len>=1&&e.id!=first) S[nf]|=1ULL<<(len+1); continue;}
    if(e.to<src||vis[e.to])continue; vis[e.to]=1; en(e.to,len+1,nf,len==0?e.id:first); vis[e.to]=0;}}
map<tuple<U,U,U>,vector<int>> types; map<int,long long> gc;
void leaf(){ // crossing condition
  for(int j=0;j<k-1;j++){int c=0; if(j<x)c++; if(j>=y)c++; for(int i=0;i<=j;i++) if(m[i]>j)c++; if(c<2)return;}
  for(int i=0;i<k;i++)g[i].clear(); int id=0; auto add=[&](int a,int b,int d){g[a].push_back({b,d});g[b].push_back({a,d});};
  for(int i=0;i+1<k;i++)add(i,i+1,id++); for(int i=0;i<k;i++) if(m[i]>i)add(i,m[i],id++); add(0,x,1000); add(k-1,y,1001);
  memset(S,0,sizeof S); for(src=0;src<k;src++){vis[src]=1; en(src,0,0,-1); vis[src]=0;}
  
  U A=S[3]>>2,CL=S[1]>>1,CR=S[2]>>1; total++;
  int g0=0,f=-1; for(int i=0;i<64;i++) if(A>>i&1){ if(f<0)f=i; g0=gcd(g0,i-f);} if(!A)g0=-1; gc[g0]++; if(g0!=1&&g0!=2){ fprintf(stderr,"EXC k=%d gcd=%d x=%d y=%d four=%d m:",k,g0,x,y,(int)(S[0]>>4&1)); for(int i=0;i<k;i++)fprintf(stderr," %d",m[i]); fprintf(stderr,"\n");}
  auto key=make_tuple(A,CL,CR); if(!types.count(key)){vector<int> d(m,m+k); d.push_back(x);d.push_back(y); types[key]=d;}}
void rec(int i){ while(i<k&&(m[i]>=0||i==x||i==y))i++; if(i==k){leaf();return;}
  for(int j=i+2;j<k;j++){ if(m[j]>=0||j==x||j==y)continue; m[i]=j;m[j]=i; rec(i+1); m[i]=m[j]=-1;}}
int main(int c,char**v){ k=atoi(v[1]); memset(m,-1,sizeof m);
  for(x=1;x<k;x++)for(y=0;y<k-1;y++) if(x!=y)rec(0);
  printf("# k=%d blocks=%lld types=%zu gcd:",k,total,types.size()); for(auto&p:gc)printf(" %d:%lld",p.first,p.second); printf("\n");
  for(auto&t:types){ printf("%d %llu %llu %llu |",k,get<0>(t.first),get<1>(t.first),get<2>(t.first)); for(int z:t.second)printf(" %d",z); printf("\n"); }}
