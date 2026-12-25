# Power-of-two cycles in graphs of large girth

**Theorem.** There is an absolute constant $`g_*`$ such that every nonempty finite simple graph of minimum degree at least three and girth at least $`g_*`$ contains a cycle whose length is a power of two.

**What is used.** The proof uses one published theorem as a black box: there is an absolute $`C`$ such that every finite simple graph of average degree at least $`C`$ has a cycle whose length is a power of two (Liu and Montgomery [LM]). It is used twice, first to control very large degrees and at the end to close a collection of paths. The rest is self-contained and elementary.

The proof has two reductions. In a counterexample, deleting vertices above a fixed degree bound costs very few edges. For the resulting bounded-degree graph we work directly with cycles at geometric length scales. A vertex with many unused edges can participate at several stages. We pay for these extra appearances using its original degree. The short connecting paths we obtain may meet, so we also check how to avoid intersections when assembling the final cycle.

## 1. The degree sum above a fixed threshold

Call a graph edge-minimal here if it has minimum degree at least three and deleting any one edge violates this condition. Its vertices of degree greater than three form an independent set. Indeed an edge between two of them could be deleted. In particular every edge touches a degree-three vertex, and the total degree is at most $`6n`$, where $`n`$ is the order.

**Lemma.** For every $`\varepsilon>0`$ there are constants $`\Delta,g_0`$ such that in every edge-minimal graph $`G`$ of girth at least $`g_0`$ with no power-of-two cycle,

```math
\sum_{v:\ d_G(v)>\Delta} d_G(v) \le \varepsilon n.
```

The idea is to put a wide gap between two degree thresholds. Paths of a fixed power-of-two length between vertices above the upper threshold give an auxiliary graph to which Liu–Montgomery applies. This makes their midpoints scarce below the lower threshold. We will see that if too many edges cross the gap, nonbacktracking walks from their low-degree ends force many such midpoints.

Suppose otherwise. For integers $`j`$ tending to infinity, set $`t_0=4`$ and $`t_{i+1}=t_i^j`$ for $`0\le i<j`$. Choose a counterexample to the lemma with girth at least $`j`$ and degree sum above $`t_j`$ greater than $`\varepsilon n`$. All little-oh estimates in this section are along this sequence. Among the $`j`$ disjoint degree intervals $`(t_i,t_{i+1}]`$ one carries degree sum at most $`6n/j`$. Write $`d=t_i`$ for its lower endpoint. Let

```math
H=\{v:d_G(v)>d^j\},\qquad U=\{v:d\lt d_G(v)\le d^j\},
\qquad F=G-(H\cup U).
```

Thus $`H`$ has degree sum greater than $`\varepsilon n`$ and size at most $`6n/d^j`$, while $`U`$ has degree sum $`o(n)`$. Every neighbor of $`H\cup U`$ has degree three in $`G`$ and lies in $`F`$.

### The midpoint bound

For each fixed power of two $`\ell\ge2`$, let $`Z_\ell`$ consist of the midpoints of length-$`\ell`$ paths with both ends in $`H`$ and all internal vertices in $`F`$. Then

```math
\sum_{v\in Z_\ell}(1+d_F(v))=o(n).\qquad (1)
```

Indeed, take a maximal such family disjoint on internal vertices, allowing shared ends. These paths give a simple graph on $`H`$ for $`j>2\ell`$, since parallel edges would yield a cycle of length $`2\ell`$. A power-of-two cycle in this graph would lift to a simple cycle of length multiplied by $`\ell`$, again a power of two. By Liu–Montgomery the family has $`O(|H|)`$ paths. By maximality every eligible path meets a chosen one at an internal vertex. Hence every midpoint lies within distance $`\ell`$ in $`F`$ of a chosen internal vertex. The left side of (1) is $`O_\ell(d^{\ell+1}|H|)=o(n)`$ since $`d\ge4`$.

Let $`M`$ consist of the vertices of $`F`$ having exactly one neighbor in $`H`$ and none in $`U`$. Every member of $`M`$ has degree two in $`F`$. Vertices with two or more neighbors in $`H`$ belong to $`Z_2`$, and only $`o(n)`$ vertices meet $`U`$. Since each neighbor of $`H`$ accounts for at most three edges to $`H`$,

```math
|M|\ge\varepsilon n-o(n),\qquad
|\{v\in V(F)\setminus M:d_F(v)\lt 3\}|=o(n).\qquad (2)
```

Also, vertices of $`F`$ with at least two neighbors in $`M`$ belong to $`Z_4`$ for large $`j`$. Extend the two incident edges to $`H`$ through those neighbors. The resulting walk has no immediate reversal and hence is a path by the girth bound.

### Growth of sets of directed edges

For $`i\ge1`$ let $`A_i`$ be the **set** of oriented last edges of nonbacktracking walks of length $`i`$ in $`F`$ starting in $`M`$. Write $`s_i(v)`$ for the number of these edges entering $`v`$. The number of edges of $`A_{i+1}`$ leaving $`v`$ is

```math
h_i(v)=
\begin{cases}
0 & s_i(v)=0,\\
d_F(v)-1 & s_i(v)=1,\\
d_F(v) & s_i(v)\ge2.
\end{cases}
```

Here an arrival or departure counts a distinct oriented edge, regardless of how many walks realize it. In the last case each possible departure can use an arrival other than its reverse. Put

```math
b_i=\sum_{d_F(v)\ge3}s_i(v),\qquad
g_i=\sum_{d_F(v)\ge3}(h_i(v)-s_i(v)).
```

Every summand in $`g_i`$ is nonnegative, and an arrival that is alone at such a vertex contributes at least one to $`g_i`$. At degree two the change is zero. By (2), for each fixed $`i`$,

```math
|A_1|=2|M|,\qquad |A_{i+1}|=|A_i|+g_i+o(n),\qquad |A_i|\le6n.\qquad (3)
```

Consider a fixed $`r=2^k-1`$ with $`k\ge2`$. If $`s_r(v)\ge2`$, follow the two witnessing walks from their starts to $`v`$ and concatenate one with the reverse of the other, extending both outer ends to $`H`$. The distinct arrivals ensure no immediate reversal at $`v`$. For $`j>2r+2`$ this nonbacktracking walk is a path. Hence $`v\in Z_{2r+2}`$, and (1) gives

```math
b_r\le g_r+o(n).\qquad (4)
```

We give two details ensuring that many arrivals cannot persist at degree two without causing growth. First, for every fixed $`i`$,

```math
b_{i+1}\le g_{i+1}+2(b_i+g_i)+o(n).\qquad (5)
```

Single arrivals at degrees at least three are covered by $`g_{i+1}`$. Outside $`Z_4`$, at most one arrival per vertex comes from $`M`$. Thus at a vertex outside $`Z_4`$ with multiple arrivals at least half come from outside $`M`$. The total departures from outside $`M`$ in $`A_{i+1}`$ are at most $`b_i+g_i+o(n)`$ by (2), and $`Z_4`$ costs $`o(n)`$ by (1).

Second,

```math
|A_i|\le b_i+b_{i+1}+b_{i+2}+o(n).\qquad (6)
```

Trace each arrival at a member of $`M`$ forward by the unique nonbacktracking continuation until it leaves $`M`$, for at most two steps. Three consecutive vertices of $`M`$ would put the middle one in $`Z_4`$. For each fixed number of steps the tracing is injective, since at a degree-two vertex the outgoing edge determines the incoming one. Thus continuations still in $`M`$ after two steps cost $`o(n)`$ by counting the arrivals at the middle vertex, and arrivals outside $`M`$ at degree below three cost $`o(n)`$ by (2). This proves (6).

Combining (4), two applications of (5), and (6) gives

```math
2\varepsilon n-o(n)\le |A_r|
\le 20(g_r+g_{r+1}+g_{r+2})+o(n).
```

Here the lower bound uses (2) and (3). For the upper bound, substitution gives coefficients $`13,5,1`$ on the three growth terms, each bounded by $`20`$. The triples starting at $`r=3,7,15,\ldots`$ are disjoint. Choose a fixed number of them greater than $`60/\varepsilon`$, then let $`j`$ tend to infinity. Their combined growth contradicts (3), which bounds the sum of all $`g_i`$ up to any fixed index by $`6n+o(n)`$. This proves the lemma.

In explicit terms, take $`K>60/\varepsilon`$ of these triples and let $`I`$ be the largest index they use. Summing the $`K`$ inequalities and using (3) for the sum of all $`g_i`$ with $`i\le I`$ gives
```math
2K\varepsilon n\le 120n+o(n),
```
where the $`o(n)`$ term depends only on $`I`$, $`K`$ and $`\varepsilon`$, since every path length used is at most $`2I+2`$. The left side exceeds $`120n`$ by a fixed multiple of $`n`$, so this is false once $`j`$ is large enough. Thus for each $`\varepsilon`$ one can choose $`g_0=j`$ and $`\Delta=t_j`$ explicitly, and no walks of unbounded length are used.

## 2. Finding many distinct positions with short connections

Fix $`\Delta\ge4`$ and $`g_0`$ from Section 1 for $`\varepsilon=1/100`$. Let $`L_0\ge g_0`$ be sufficiently large in terms of $`\Delta`$. Suppose a graph of girth at least $`L_0`$ contradicts the theorem. Delete edges until it is edge-minimal and call the resulting graph $`G`$, of order $`n`$. It still has girth at least $`L_0`$ and no power-of-two cycle. Delete all vertices of degree above $`\Delta`$ to obtain $`J`$.

Write $`v(Q),e(Q)`$ for the vertex and edge counts of a graph and set

```math
a=1.34,\qquad \Phi(Q)=e(Q)-a v(Q),\qquad
u(d)=\left\lfloor\frac{\max(d-2,0)}2\right\rfloor.
```

We have

```math
\Phi(J)-(a-1)\sum_{v\in V(J)}u(d_J(v))>0.1n.\qquad (7)
```

Indeed $`d/2-a-(a-1)u(d)`$ is increasing with increments at most $`1/2`$, and equals $`0.16`$ at three. At least $`0.99n`$ vertices remain and their degrees have dropped by at most $`0.01n`$ in total. In particular the left side of (7) is at least $`(0.99\cdot0.16-0.01/2)n`$. The subtraction in (7) pays for repeated use of vertices on cycles.

### Batches and their cost

Our goal is one collection of disjoint cycles of comparable length in which more than one third of the positions have short paths to other cycles. Section 3 uses that fraction to control divisibility of length differences.

Start with $`J`$. At each scale $`L=L_0(1.1)^i`$ for $`i=0,1,\ldots`$ the current graph $`Q`$ has girth at least $`L`$. While there is a cycle of length in $`[L,1.1L)`$, take a maximal family of vertex-disjoint such cycles. This is one batch. Call its cycles pieces, their vertices positions, their union of vertices $`S`$, and put $`s=|S|`$. Partition $`S`$ into $`X`$ of current degree at most three and $`Y`$ of current degree at least four.

Delete the piece edges and the vertices of $`X`$ to obtain $`Q'`$. Among induced subgraphs of $`Q'`$ take $`R`$ maximizing $`\Phi`$, allowing the empty graph. Put $`P=V(Q')\setminus V(R)`$. The next current graph is $`R`$. This completes a batch. On leaving the scale the girth is at least $`1.1L`$.

There are $`O_\Delta(L)`$ batches at the scale. Any piece of the last batch existed throughout and met the positions of each earlier batch by maximality. Each such meeting spent two incident edges at a vertex of this piece, out of at most $`1.1L\Delta`$ incident edge ends. Also, over **all** batches,

```math
\sum |Y|\le\sum_{v\in V(J)}u(d_J(v)),\qquad \sum |P|\le n.\qquad (8)
```

Each appearance in $`Y`$ requires current degree at least four and reduces it by at least two. Each vertex in $`P`$ is deleted.

Place a terminal at each vertex of $`Y`$ and at each degree-three vertex of $`X`$. Let $`T`$ be their number. Let $`z`$ count components of $`Q'[P]`$ with fewer than $`L`$ vertices and no edge to $`R`$. Then

```math
\Phi(Q)-\Phi(R)
\le (1-a)s+(a-1)|Y|+T-z.\qquad (9)
```

In passing to $`Q'`$ we lose $`s`$ piece edges and at most $`T-|Y|`$ extra edges at $`X`$, deleting $`s-|Y|`$ vertices. For each component of $`Q'[P]`$, its internal edges plus its edges to $`R`$ number at most $`a`$ times its order, by comparing $`R`$ with the result of adding that component. For components counted by $`z`$ there is slack at least one since they are trees. Summing gives (9).

### Pairing terminals with short paths

A link is a path of positive length joining positions, internally outside $`S`$ and using no piece edge. We will construct edge-disjoint links of length at most $`L^{1/10}`$. Let $`m`$ count the **distinct** positions incident with at least one of them. We claim

```math
m\ge T-z-\frac{n}{L^4}-O_\Delta\left(\frac{|P|}{L^{1/10}}\right).\qquad (10)
```

Maximizing $`\Phi`$ will make the error from $`R`$ at most $`n/L^4`$ per batch. This is small enough to sum over $`O_\Delta(L)`$ batches at a scale. We can afford larger errors on $`P`$, whose vertices are deleted permanently.

First partition $`R`$ into at most $`n/L^4`$ trees of diameter $`O_\Delta(\log L)`$, using only selected edges of $`R`$. For any vertex set $`W`$ of $`R`$, deleting it cannot improve $`\Phi`$. Hence the number of edges incident with $`W`$, counting internal edges once, is at least $`a|W|`$. A ball of radius $`i`$ with $`2i+1<L`$ induces a tree by girth, so at least $`(a-1)|W|`$ edges leave it when $`W`$ is that ball. The next ball has size at least $`(1+(a-1)/\Delta)|W|`$. Taking $`b=\lceil C_\Delta\log L\rceil`$ with $`C_\Delta`$ sufficiently large shows every radius-$`b`$ ball has size at least $`L^4`$. Take a maximal set of centers at pairwise distance greater than $`2b`$. Their radius-$`b`$ balls are disjoint and their radius-$`2b`$ balls cover $`R`$. Simultaneous breadth-first search from the centers gives the desired trees of radius at most $`2b`$. If $`R`$ is empty this step uses no trees.

Add a spanning tree of each component of $`Q'[P]`$, joining it by just one edge to the forest on $`R`$ if possible. There are at most $`z+|P|/L`$ additional trees left separate. Use the third edge at each degree-three vertex of $`X`$ as a pendant edge of this forest, except that a third edge joining two vertices of $`X`$ is already a link covering both. For each terminal at a vertex of $`Y`$ add an artificial pendant edge there representing that terminal.

In each tree pair all but at most one of the designated pendant ends by edge-disjoint paths. To do this, omit one end if needed for parity and keep the tree edges separating odd numbers of designated ends on the two sides. Degrees are even except at the designated ends being paired. Pair incident kept edges arbitrarily at each even vertex. The resulting trails are paths because the graph is a forest.

Strip off artificial edges and split each path at every internal position of $`Y`$. This gives links and covers every paired terminal. In particular no zero-length link is needed, since the terminals represent distinct positions. The links may meet at vertices but share no edges.

Discard links longer than $`L^{1/10}`$. Each path in the forest uses at most $`4b`$ edges inside $`R`$, since each added tree attaches at most once. Apart from at most two pendant edges, the remaining edges touch $`P`$. Thus each discarded link uses at least $`L^{1/10}/2`$ edges touching $`P`$ for large $`L`$. There are at most $`\Delta |P|`$ such edges in total. Losing at most two covered positions per discarded link, and at most one terminal per tree before discarding, proves (10).

### A successful batch

If $`m\le(a-1)s`$ in every batch, (9) and (10) imply

```math
\Phi(Q)-\Phi(R)\le (a-1)|Y|+\frac n{L^4}
                  +O_\Delta\left(\frac{|P|}{L^{1/10}}\right).
```

The last two terms sum over the whole process to $`O_\Delta(n/L_0^3+n/L_0^{1/10})`$ by the batch bound, the geometric scales and (8). Once $`L>n`$ the graph is a forest and its potential is nonpositive. Telescoping contradicts (7) and (8) for sufficiently large $`L_0`$. Fix a batch with

```math
m>(1/3+\delta)s,\qquad \delta=a-1-1/3=1/150.\qquad (11)
```

Every retained link joins different pieces, since adding the shorter arc on a single piece would contradict girth. Between two pieces there are at most two links. Indeed, two such links and the shorter arcs between their ends give a nonempty closed trail even if the links intersect, since the edges are distinct. This trail contains a cycle, so its length is at least $`L`$. Since neither arc exceeds $`0.55L`$, each has length at least $`L-2L^{1/10}-0.55L\ge0.43L`$. Three ends pairwise so spaced cannot fit on a piece. Finally, **each link meets at most $`O_\Delta(L^{1/10})`$ other links**, counting shared ends as meetings, by edge-disjointness and the degree bound.

## 3. Paths through distinct pieces

We will join many pieces into paths, with two arc choices on every internal piece. The first tenth of the turns will give a gap-free progression modulo four, and the later turns will make its width exceed its least term. We reserve separate pieces on which to join such paths.

All remaining estimates hold for sufficiently large $`L`$ uniformly in the number $`N`$ of pieces. We have $`NL\le s<1.1NL`$. Form the multigraph with pieces as vertices and links as edges. Its maximum degree is at most $`1.1\Delta L`$. Put

```math
\alpha=\delta/(1000\Delta),\qquad p=L^{-1/3},\qquad
q=\lfloor\alpha pL/4\rfloor,\qquad t=\lfloor L^{1/5}\rfloor.
```

### Reserving branch pieces and finding dense intervals

There is a set $`B`$ of at most $`3pN`$ branch pieces such that all but $`o(N)`$ pieces of degree at least $`\alpha L`$ have at least $`q`$ distinct neighbors in $`B`$. Sample each piece independently with probability $`p`$. A piece of degree at least $`\alpha L`$, called eligible, has at least $`\alpha L/2`$ distinct neighbors by the multiplicity bound. The variance bound for a binomial variable gives failure probability $`O_\Delta(1/(pL))`$. Markov's inequality gives the two requirements simultaneously, allowing $`N/\sqrt{pL}`$ failures. For each eligible nonexceptional piece outside $`B`$, set aside one candidate link to each of $`q`$ distinct neighbors in $`B`$.

Number positions consecutively around each piece starting at zero. Divide it into 32 consecutive intervals as equal as possible. Each size $`h`$ lies between $`L/40`$ and $`L/20`$. The interval graph has these intervals as vertices and places each link end in the interval containing its position.

We repeatedly select paths of $`10t+1`$ links on distinct pieces outside $`B`$. After each selection retire all its pieces, and forbid every link meeting any selected link, including at endpoints. The retirement applies to the search for further paths. We keep the candidate lists for attaching path ends to $`B`$ later.

For each search while fewer than $`\alpha N`$ pieces have been retired, start afresh. Remove $`B`$, the exceptions, pieces of original degree below $`\alpha L`$, and retired pieces. Drop forbidden links. In the remaining interval graph delete intervals of current degree below $`\alpha L`$ successively until none remain. The number of distinct covered positions left is greater than

```math
(1/3+\delta/2)s.\qquad (12)
```

In fact each deleted link costs at most two positions. Removing $`B`$ and the exceptions costs $`o(NL)`$ positions. The low degrees and retirements cost at most $`2\alpha LN+2.2\Delta L\alpha N`$. At most $`N`$ links have been selected altogether because their paths have disjoint piece sets. Hence forbidding meetings costs $`O_\Delta(N L^{1/10})=o(NL)`$. The interval deletions cost at most $`64\alpha LN`$. This proves (12) from (11).

Call an interval dense if more than $`(1/3+\gamma)h`$ of its positions are covered, where $`\gamma=\delta/4`$. The total number covered in all other intervals is at most $`(1/3+\gamma)s`$. Since the whole degree sum is at most $`\Delta s`$, at least a fraction $`\beta=\delta/(4\Delta)`$ of it is at dense intervals.

### A single turn

On a piece of length $`\ell`$, entering at $`x`$ and leaving at $`y`$ in the same interval allows a short arc of length $`|y-x|`$ or an added length

```math
u=\ell-2|y-x|\in[0.9L,1.1L]
```

by the other arc, provided $`x\ne y`$. In the random walk estimates we define $`u`$ by the formula even when $`x=y`$, then exclude such walks.

Fix an entrance $`x`$ in a dense interval. Choose a departing link uniformly among incident links, with exit position $`y`$. For real $`\theta`$ and $`\|z\|`$ denoting distance to the nearest integer, we have

```math
\mathbb E|\cos(\pi\theta u)|\le
\exp\{-c\min(1,L^2\|4\theta\|^2)\}\qquad (13)
```

for a constant $`c>0`$ depending only on $`\gamma,\Delta`$.

To prove it, set $`q_0=\lfloor\gamma h/20\rfloor`$ and $`\rho=(\gamma/10000)\min(1,L\|4\theta\|)`$. Suppose $`\rho>0`$. If more than $`(1/3+\gamma/2)h`$ positions in the interval satisfy $`\|\theta u\|<\rho`$, then for each $`1\le j\le q_0`$ two such positions on the same side of $`x`$ differ by $`j`$ or $`2j`$. Indeed, split at $`x`$ (including it on one side) and split each part into residue classes modulo $`j`$. In each list without such a pair at most one position per three consecutive entries is selected, giving at most $`h/3+2j`$ in total. The corresponding gains differ by $`2j`$ or $`4j`$ in absolute value. Subtract the two near-integer relations, doubling the result in the $`2j`$ case, to get $`\|4j\theta\|\le4\rho`$. From all these inequalities we get $`q_0\|4\theta\|\le4\rho`$. To see this, take the representative of $`4\theta`$ of absolute value at most $`4\rho`$. Its first $`q_0`$ multiples must stay within $`4\rho`$ of zero, since a step of size at most $`4\rho`$ cannot cross the gap to the next integer's neighborhood. This is impossible since $`q_0\ge\gamma L/1600`$ for large $`L`$.

Consequently at least $`\gamma h/2`$ distinct covered positions have $`\|\theta u\|\ge\rho`$. Each has at least one link and there are at most $`\Delta h`$ choices in total. Now $`|\cos(\pi z)|\le1-2\|z\|^2`$ proves (13), with the case $`\rho=0`$ immediate.

### Choosing a path and smoothing its lengths

Choose a uniformly random oriented link in the surviving interval graph, then take $`10t`$ further steps, each uniformly among links incident to the arrival interval. The oriented link is uniform at every step. Indeed for any proposed next oriented link, the choices entering its tail each contribute the same probability divided by the degree there.

Let $`D`$ count dense arrivals at the first $`t`$ turns. Then $`\mathbb E D\ge\beta t`$ and the event $`E=\{D\ge\beta t/2\}`$ has probability at least $`\beta/2`$. The probability of repeating an original piece or using two links that meet is

```math
O_\Delta(t^2(1+L^{1/10})/(\alpha L))=o(1).
```

For each earlier piece at most two links lead back to it, and for each earlier link at most $`O_\Delta(L^{1/10})`$ links meet it. The minimum interval degree gives the denominator. An immediate reversal is already counted as a repetition.

Write $`u_i`$ for the gain at turn $`i`$ and put

```math
F(\theta)=\prod_{i=1}^t|\cos(\pi\theta u_i)|,\qquad
w(\theta)=\min(1,L^2\|4\theta\|^2).
```

Conditional on the walk up to each arrival, density is known and (13) holds at dense turns. Multiplying by $`\exp(cw(\theta))`$ at each such turn gives a factor of conditional expectation at most one. Thus iterating,

```math
\mathbb E[F(\theta)\exp(cw(\theta)D)]\le1.
```

It follows that

```math
\mathbb E\left[\mathbf{1}_E\int_0^1\|4\theta\|F(\theta)\,d\theta\right]
\le 2\int_0^{1/2} z\exp(-c\beta t\min(1,L^2 z^2)/2)\,dz
=O_\Delta(1/(tL^2)).
```

The integral up to $`1/L`$ is bounded by integrating the Gaussian times $`z`$ to infinity, and the remaining part is exponentially small in $`t`$. Since $`E`$ excluding repeats and meetings has probability bounded below, some path on distinct pieces with mutually vertex-disjoint links has

```math
\int_0^1\|4\theta\|F(\theta)\,d\theta=O_\Delta(1/(tL^2)).\qquad (14)
```

Fix this path. Let $`f(b)`$ be the probability that a uniformly random subset of its first $`t`$ gains has sum $`b`$. The Fourier polynomial of $`f`$ is the product of the factors $`(1+e^{2\pi i\theta u_i})/2`$, hence has absolute value $`F(\theta)`$. Extracting coefficients by integration, for $`b\equiv b'\pmod4`$ we obtain

```math
|f(b)-f(b')|
\le \frac{2\pi|b-b'|}{4}\int_0^1\|4\theta\|F(\theta)\,d\theta
=O_\Delta\left(\frac{|b-b'|}{tL^2}\right).
```

The coefficient bound uses $`|1-e^{2\pi i (b-b')\theta}|\le 2\pi|(b-b')/4|\cdot\|4\theta\|`$. The standard deviation of the subset sum is at most $`L\sqrt t`$ by independence. Chebyshev's inequality puts at least $`3/4`$ of the mass within $`2L\sqrt t`$ of the mean, so some integer $`b`$ has mass at least $`c_1/(L\sqrt t)`$ for an absolute $`c_1>0`$. For all $`0\le j\le\lceil 2L\rceil`$ we have $`f(b+4j)>0`$ for large $`L`$, since the change is $`O_\Delta(1/(tL))`$. Thus the first $`t`$ gains yield a step-four progression of width at least $`8L`$, beginning at $`b\le1.1tL`$.

Among any four further gains there is a nonempty group summing to zero modulo four, by comparing five partial sums including zero. Remove such groups from the remaining $`9t`$ gains until at most three remain. Each group sum is at most $`4.4L`$, so adjoining the translate by that sum extends the progression without gaps. Its width becomes at least $`(9t-3)0.9L>7tL`$.

The path has $`10t+2`$ pieces. Once attached by two further links to distinct pieces of $`B`$, use the shorter arc on each of the two end pieces outside $`B`$. Provided all the links are vertex-disjoint, this yields a path between positions on the branch pieces whose attainable lengths contain a step-four progression with

```math
\text{least term }\le2tL,\qquad \text{width }\ge7tL.\qquad (15)
```

Indeed the short internal turns cost at most $`10tL/20`$, links cost at most $`(10t+3)L^{1/10}`$, the two end arcs cost at most $`1.1L`$, and $`b\le1.1tL`$. All arc choices are independent on distinct pieces. In particular the estimate holds for any later choice of attachments meeting the stated conditions.

## 4. Disjoint attachments and closure

Continue the searches of Section 3 until at least $`\alpha N`$ pieces are retired. We have at least $`\alpha N/(10t+2)`$ paths. Their piece sets are disjoint and avoid $`B`$, and all their chosen links are mutually vertex-disjoint.

From all candidate lists at path ends remove every link meeting any chosen link. This removes at most $`O_\Delta(N L^{1/10})`$ candidates in total, since a candidate belongs to only one list and at most $`N`$ links have been used. Discard any path left with fewer than $`q/2`$ choices at either end. This costs

```math
O_\Delta(N L^{1/10}/q)=o(N/t)
```

paths. The remaining lists still have distinct branch neighbors within each list.

Choose one attachment link independently and uniformly from each remaining list. For each fixed path the probability of any of the following failures is $`o(1)`$.

* Both ends choose the same branch piece. Conditional on the first choice this costs at most $`2/q`$.
* An attachment meets another selected attachment, including the one at the other end of its path. Given the link chosen in one list, it meets at most $`O_\Delta(L^{1/10})`$ candidates in other lists, each selected with probability at most $`2/q`$.
* Its distinct branch pieces form the same unordered pair as for another path. Given the pair, at most $`1.1\Delta L`$ other paths could use it, by counting links at even one of its pieces. Each has probability at most $`8/q^2`$ of doing so. Here $`L/q^2=o(1)`$.

By expectation some choice allows us to keep at least half these paths free of all failures. This gives a simple graph on $`B`$ with the attached paths as edges. Its average degree is at least a positive constant depending on $`\Delta`$ times $`1/(pt)`$, tending to infinity, since $`|B|\le3pN`$. Each edge has its progression (15).

Independently assign each branch piece a uniformly random residue modulo four. Keep an edge if the two positions at which it attaches have the assigned residues at their respective pieces. Some assignment retains at least $`1/16`$ of the edges by expectation. Then keep a most frequent residue modulo four of the **least terms** in (15), retaining at least a quarter of the surviving edges. The average degree still tends to infinity.

Apply Liu–Montgomery to this simple graph. Its resulting cycle has length $`k`$ a power of two, hence $`4\mid k`$ since a simple cycle has length at least three. At each branch piece on the cycle join its two attachment positions by the arc following their linear order, without wrapping through the numbering cut. Its length is a multiple of four and at most $`1.1L`$.

Every resulting closed walk is a simple cycle in $`Q`$. It consists of the paths for the edges of the auxiliary cycle and one arc on each branch piece of that cycle. The branch pieces on the auxiliary cycle are distinct. All other pieces used are distinct across and within paths and lie outside $`B`$, and arcs on different pieces are disjoint. The selected links, attachments included, have pairwise disjoint vertex sets, and their interiors avoid all pieces. So the only vertices shared by two of these parts are the prescribed endpoints, and each arc joins two distinct positions. Every vertex of the union therefore has degree two in it, and the union is connected by the cyclic order, so it is one simple cycle.

Adding the progressions independently and including the branch arcs gives every fourth integer from $`A`$ to $`A+W`$ for some

```math
4\mid A,\qquad 0\lt A\le k(2tL+1.1L),\qquad W\ge7ktL>A.
```

Indeed the least terms all have the same residue and $`4\mid k`$. The smallest power of two at least $`A`$ is divisible by four and lies below $`2A`$. It is therefore realized by a simple cycle of $`G`$, a contradiction.

All girth requirements after Section 1 depend only on the fixed $`\Delta`$ and absolute constants, including the Liu–Montgomery threshold. Taking $`L_0`$ large enough gives the asserted absolute bound. $`\square`$

## References

[LM] H. Liu and R. Montgomery, *A solution to Erdős and Hajnal's odd cycle problem*, Journal of the American Mathematical Society 36 (2023), 1191–1234, https://doi.org/10.1090/jams/1018.
