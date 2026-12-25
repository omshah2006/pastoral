#include <math.h>
#include "ckcore.c"  // make with: sed "s/^int main(/int main_unused(/" ck.c > ckcore.c
#include <time.h>
// annealing: cost = number of chords lying on a power cycle with <=K chords
int cost(){ int c=0; for(int i=0;i<n;i++) if(m[i]>i && !check_new(i)) c++; return c; }
int valid(int a,int b){ int d=abs(a-b); return d>=2 && d<=n-2; }
int main(int argc,char**argv){ n=atoi(argv[1]);K=atoi(argv[2]); double secs=atof(argv[3]); srand(argc>4?atoi(argv[4]):time(0));
  if(pw(n)){puts("power");return 0;}
  // random valid matching
  int p[1024]; again: for(int i=0;i<n;i++)p[i]=i; for(int i=n-1;i>0;i--){int r=rand()%(i+1),t=p[i];p[i]=p[r];p[r]=t;}
  for(int i=0;i<n;i+=2){ if(!valid(p[i],p[i+1])) goto again; m[p[i]]=p[i+1]; m[p[i+1]]=p[i]; }
  int c=cost(),best=c; double T=2.0; clock_t t0=clock(); long it=0;
  while(c>0 && (double)(clock()-t0)/CLOCKS_PER_SEC<secs){ it++;
    int a=rand()%n,b=m[a],x=rand()%n; if(x==a||x==b) continue; int y=m[x];
    int na,nb; if(rand()&1){na=x;nb=y;}else{na=y;nb=x;} // new pairs (a,na),(b,nb)
    if(!valid(a,na)||!valid(b,nb)) continue;
    m[a]=na;m[na]=a;m[b]=nb;m[nb]=b; int c2=cost();
    if(c2<=c || exp((c-c2)/T) > (double)rand()/RAND_MAX){ c=c2; if(c<best){best=c;} }
    else { m[a]=b;m[b]=a;m[x]=y;m[y]=x; }
    T*=0.9995; if(T<0.05)T=0.05; }
  printf("n=%d K=%d best=%d final=%d iters=%ld\n",n,K,best,c,it);
  if(c==0){ for(int i=0;i<n;i++) if(m[i]>i) printf("%d %d\n",i,m[i]); }
}
