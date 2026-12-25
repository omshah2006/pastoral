# Expanders and small cuts: where a counterexample has to live

This note goes beyond [PROOF.md](PROOF.md), which handles graphs of large girth. It allows short cycles to overlap in any way and shows that a counterexample would have to be poorly connected at every scale. The problem itself stays open.

## 1. Results

Graphs are finite and simple. Call a graph *power-free* if it has no simple cycle of power-of-two length. Put

```math
d(G)=\sum_v |3-\deg_G v|.
```

For a subcubic graph this counts the missing degrees. Delete all bridges and contract each remaining component to one vertex, retaining the original bridges between these vertices. Let $`\ell(G)`$ count the vertices of degree **one** in this forest. In particular $`\ell(G)=0`$ for bridgeless graphs. Write $`\partial S`$ for the set of edges leaving $`S`$. Edge expansion at least $`h`$ means $`|\partial S|\ge h|S|`$ for every set of at most half the order.

**Theorem A.** Every sufficiently large bridgeless cubic graph on $`n`$ vertices with edge expansion at least $`n^{-1/20}`$ has a power-of-two cycle, with no restriction on how short cycles intersect. More generally there is an absolute $`C'`$ such that a power-free graph on $`n\ge2`$ vertices has edge expansion at most

```math
C'\left(n^{-1/19}+\frac{d(G)+\ell(G)}{n}\right).\qquad (1)
```

Thus the conclusion at expansion $`n^{-1/20}`$ still holds when $`d(G)+\ell(G)\le\delta n^{19/20}`$ for some absolute $`\delta>0`$, even allowing degrees above three.

**Earlier work.** Nostos proved earlier that large 2-connected graphs with degrees between 3 and a fixed bound and with constant edge expansion, or a logarithmic or power-law expansion profile of dimension above four, have a power-of-two cycle ([doi:10.5281/zenodo.25206144](https://doi.org/10.5281/zenodo.25206144), 15 December 2026, with Lean proofs). The archive [Prixkuri/Erdos-64](https://github.com/Prixkuri/Erdos-64) (14 December 2026, note N404) also gives a written proof for vertex expansion down to $`n^{-1/100}`$ at bounded degree. It uses reservoirs, pruning and three adjustable chains, much as Section 3 does here. For nearly cubic graphs Theorem A lowers the expansion threshold to $`n^{-1/20}`$. It says nothing about graphs with many vertices of degree above three.

**Theorem B.** There is an absolute $`C`$ such that for every positive integer $`k`$, from any power-free graph on $`n`$ vertices one can remove at most

```math
C\big(n/k^{1/19}+d(G)+\ell(G)\big)\qquad (2)
```

edges leaving components of order at most $`k`$. In particular power-free bridgeless cubic graphs form a hyperfinite family with a polynomial bound on component size. Bridges in series can be numerous without increasing the leaf count.

**Earlier work.** For bounded-degree 2-connected counterexamples Nostos earlier proved partial versions: linearly many disjoint bounded sets with boundary at most $`\varepsilon|S|^{3/4}(\log 2|S|)^b`$, and a positive proportion of vertices in bounded parts of a recursive sparse-cut decomposition ([Prixkuri/Erdos-64](https://github.com/Prixkuri/Erdos-64), notes N043 and N127, 14 December 2026). Section 5 uses the same charging scheme. We have not found an earlier statement that the whole graph can be cut into bounded pieces.

The local fact behind the proof is that, after dealing with small cuts, a short cycle can be replaced by a cycle whose exits fall into at least three classes. Traversals between different classes collectively give length differences of gcd at most two. We connect many disjoint regions, using different choices of exits on different copies. The proof must control the exits lost when previous paths occupy vertices, and count regions hidden by small cuts even when these overlap. We prove Theorem B first.

## 2. Two preliminary facts

**Large girth input.** There is an absolute integer $`F\ge 4`$ such that any power-free subcubic graph $`J`$ with no cycle of length at most $`F`$ satisfies

```math
|V(J)|\le 10d(J).\qquad (3)
```

I use the path and closing argument of [PROOF.md](PROOF.md), Sections 3–4, including its Liu–Montgomery input. The large-girth theorem itself was stated earlier by Nostos ([doi:10.5281/zenodo.24635956](https://doi.org/10.5281/zenodo.24635956)) and in the [Neverbornex/erdos64-cycle-lengths](https://github.com/Neverbornex/erdos64-cycle-lengths/releases) prereleases; see the [README](README.md). Here is a check of the reduction to exactly the configuration used there. It also gives a direct way of handling missing degrees.

Suppose $`N=|V(J)|>10d(J)`$. Then $`e(J)-N=N/2-d(J)/2>0.45N`$. Starting at $`L=F`$, increase $`L`$ geometrically by a factor of $`1.1`$. At each scale the remaining girth is at least $`L`$. Take a maximal family of vertex-disjoint cycles of lengths in $`[L,1.1L)`$, with union of vertices $`S`$, $`s=|S|`$. Delete $`S`$ and every component outside $`S`$ of order less than $`L`$, which is a tree. This raises the girth as required.

Before deletion, link the cycle positions by all extra edges within $`S`$ and by pairing all but at most one of the edges into each outside component along a spanning tree of that component. In detail, represent those edges by pendant edges to distinct leaves, omitting one if necessary to make the number even. Keep the tree edges with odd numbers of designated leaves on either side. The resulting degrees away from the designated leaves are even, so the paths pair the leaves, and are disjoint by subcubicity. Each cycle position has only one possible extra edge.

Discard links longer than $`L^{1/10}`$, and let $`m`$ count remaining linked positions. The loss in edges minus vertices at this scale is at most

```math
m+O(N/L+N/L^{1/10}).
```

The selected cycle edges cancel their vertices. An extra edge within $`S`$ costs one and covers two positions. A deleted tree with $`b`$ edges to $`S`$ costs $`b-1`$, at most the number of paired ends. Larger components cost $`b`$ each, leaving at most one unpaired end apiece. Long links cost $`O(N/L^{1/10})`$ ends by edge-disjointness.

The errors sum to less than $`0.1N`$ for sufficiently large $`F`$. Since $`\sum s\le N`$ and eventually the remaining graph is empty, some scale has $`m>0.34s`$. Each retained link goes between different cycles, since a link and a shorter arc of the same cycle would have total length below $`L`$. Two links between a pair of cycles, together with the shorter arcs at both ends, make a cycle. Both arcs must therefore have length at least $`L-2L^{1/10}-0.55L>0.4L`$, ruling out three links between that pair. This supplies (11) of the cited proof with its exact $`\delta=1/150`$, link length bound and multiplicity bound, and even vertex-disjoint links. Its Sections 3–4 use only this configuration with the degree bound (take $`\Delta=4`$). For clarity, the walk uses only the auxiliary graph of these cycles and links. There are $`\Omega(L)`$ links per cycle on average, the upper bound on incidence at a position is one, and link conflicts outside the cycles are absent. The interval walk yields the step-four progressions there and the branch cycle closes them to a power-of-two cycle, giving (3). No assumption about the minimum degree of $`J`$ enters that step.

**Two ports.** In a simple 2-connected graph with just two degree-two vertices $`a,b`$ and all other degrees three, the gcd of differences of simple $`a,b`$ path lengths is one or two. Here is a proof.

Order the vertices with $`a`$ first and $`b`$ last, each other vertex having an earlier and a later neighbor. Start with an $`a,b`$ path, repeatedly inserting a path through a missing component between two of its distinct neighbors already ordered. Orient forward. Take the last vertex $`u`$ with two outgoing edges, and let $`v`$ be its earlier outneighbor. Both outneighbors have indegree two, including the sink if present. There is no other directed $`u,v`$ path. Take a directed prefix from $`a`$ to $`v`$ using its other incoming edge and a directed suffix from $`u`$ to $`b`$ using its other outgoing edge. They miss $`u`$ and $`v`$ respectively and are disjoint, since a meeting gives another directed $`u,v`$ path. Thus we can go backwards from $`v`$ to $`u`$ between them.

If all lengths agree modulo $`m\ge 3`$, directed distances from $`a`$ are well defined modulo $`m`$ by appending a common directed suffix. The backwards route has length two more modulo $`m`$ than a directed route. This contradiction also excludes constant length.

## 3. Routing many local choices

Let $`Y`$ be a subcubic graph of sufficiently large order $`n`$, and put

```math
r=n^{1/19},\qquad h=1/r .
```

Assume edge expansion at least $`h`$. All implicit constants in this section may depend on the absolute $`F`$ of (3). Auxiliary graphs may have parallel edges, counted separately.

A **region** $`A`$ here is a connected vertex set of order at most $`Fr`$ with at most $`F`$ edges leaving it. A **choice** in it consists of a nonempty connected set $`D\subseteq A`$, two edges from distinct vertices of $`D`$ to the outside of $`D`$, and two simple paths in $`D`$ between those vertices whose lengths differ by $`u>0`$. To test the exits, replace $`D`$ by a single source $`s`$ keeping only the two specified edges to the outside. Require that

```math
|\partial W|\ge 2\quad\text{whenever }s\in W,\quad |W|\le n/3\qquad (4)
```

in this test graph. Call the region usable if the set of positive differences from its choices passing (4) is nonempty with gcd one or two.

**Routing lemma.** If $`Y`$ is power-free, every family of pairwise disjoint usable regions has size $`O_F(r^{18})`$.

### 3.1. How small cuts affect choices

We will work in induced subgraphs $`H`$ of expansion at least $`h/4`$ obtained by temporarily deleting vertices. We first record a bound for an arbitrary graph $`H`$ with this expansion and order at least $`n/2`$.

For a fixed positive integer $`j`$ and a fixed vertex $`x`$ of $`H`$, the union of all connected sets containing $`x`$, of order at most half of $`H`$, with at most $`j`$ edges leaving them in $`H`$, has order $`O_j(r)`$.

To prove the bound call sets satisfying the size and boundary conditions small for this paragraph. Each has order at most $`4jr`$. Start with a required connected set $`Q=\{x\}`$. If no small connected set contains $`Q`$, stop this branch. Otherwise let $`a`$ be the minimum boundary among small connected sets containing $`Q`$, and take an inclusion-maximal minimizer $`B`$. For any small connected $`S`$ containing $`Q`$, its intersection with $`B`$ has boundary at least $`a`$. Indeed the component of the intersection containing $`Q`$ is connected with boundary at most that of the intersection, and any smaller boundary than $`a`$ would contradict minimality. Hence by boundary submodularity

```math
|\partial(B\cup S)|\le |\partial S|.
```

The union is connected and of order at most $`8jr`$, less than half of $`H`$. Thus it too is small. If $`S`$ extends outside $`B`$, then $`B\cup S`$ contains an outside neighbor $`y`$ of $`B`$. Branch on each of the at most $`j`$ such neighbors, now requiring $`Q'=B\cup\{y\}`$. The minimum strictly increases by maximality of $`B`$. Recording $`B`$ at each node therefore covers the desired union in a tree of size bounded solely by $`j`$, proving the bound.

Now let $`H`$ be induced in $`Y`$ as above, with $`w\le n/4`$ deleted vertices. In any disjoint family of usable regions, all but $`O_F(wr)`$ regions lie wholly in $`H`$ and retain **all** their tested choices with the two specified edges and with (4) for sets of size at most $`n/4`$ in the new test graph.

Indeed at most $`w`$ regions meet deleted vertices. Discard also regions touching a neighbor of a deleted vertex, costing at most $`3w`$. For a remaining region $`A`$, suppose a choice fails in $`H`$. Take a witnessing set containing $`s`$ of size at most $`n/4`$ and boundary at most one, keeping only the component containing $`s`$. In the original test graph its boundary was at least two, so the set touches a missing edge to a deleted vertex. Expand $`s`$ back to $`D`$ and adjoin the whole of $`A`$. The resulting set in $`H`$ is connected, has order at most $`n/4+Fr`$ and boundary at most $`1+F`$. Indeed any outgoing edge not counted by the witness cut must leave $`A`$. It contains a neighbor of a deleted vertex. Since $`|H|\ge 3n/4`$, the new set is of order below half of $`H`$. Apply the bound on connected sets with $`j=F+1`$ at each of the at most $`3w`$ neighbors. Their unions have total order $`O_F(wr)`$, giving the claimed loss since regions are disjoint.

### 3.2. A large remaining graph and sets for making connections

Suppose a graph of order comparable to $`n`$ has maximum degree three and edge expansion at least $`h_0`$, where $`h/2\le h_0\le h`$. After forbidding a set $`W`$ with $`|W|/h_0^2=o(n)`$, one can keep an induced subgraph of expansion at least $`h_0/2`$ missing $`O(|W|/h_0)`$ vertices in total.

Indeed, after deleting $`W`$, while possible remove a nonempty set of at most half the remaining order with boundary less than $`h_0/2`$ times its order there. For their union $`U`$, the original boundary is at most $`3|W|+h_0|U|/2`$. As long as $`|U|`$ is at most half the original order this gives $`|U|\le 6|W|/h_0`$. At a first crossing of half the order, the last removed set itself has at most half the original order and hence size at most $`6(|W|+|U_{\rm old}|)/h_0=o(n)`$, a contradiction. Graphs retained this way have diameter $`O(r\log n)`$ by growing balls to more than half their order, with growth factor at least $`1+h/12`$.

Choose $`\lceil r^6\rceil`$ disjoint connected vertex sets of equal order $`m=\lceil r^9\rceil`$, with spanning trees of diameter $`O(r\log n)`$, and pairwise distance at least two. To choose each one forbid earlier sets and their neighbors in $`Y`$, use the preceding paragraph and take the first $`m`$ vertices of a breadth-first tree in the remaining graph. Call these sets reservoirs. Forbid their union $`W_0`$ and fix the resulting graph $`H_0`$ with expansion at least $`h/2`$. These applications have $`|W|=O(r^{15})`$. For $`Z=V(Y)\setminus V(H_0)`$ we have $`|Z|=O(r^{16})`$ and

```math
e(W_0,H_0)\ge h|Z|-(h/2)|Z\setminus W_0|\ge h|W_0|.
```

Indeed vertices pruned after forbidding $`W_0`$ send at most $`(h/2)|Z\setminus W_0|`$ edges to $`H_0`$. Thus at least an $`h/6`$ fraction of reservoirs have at least $`hm/2`$ edges to $`H_0`$, using the upper bound $`3m`$ per reservoir. Keep these reservoirs, of which there are $`\Omega(r^5)`$.

We will perform $`O_F(r^{9/2})`$ operations, each using $`O_F(r^2)`$ vertices of $`H_0`$. For each new operation forbid the previously used vertices of $`H_0`$ and apply the pruning argument **in $`H_0`$**, getting an induced $`H`$ of expansion at least $`h/4`$ missing $`O_F(r^{15/2})`$ vertices of $`H_0`$. This uses $`|W|=O_F(r^{13/2})`$. At every step each selected reservoir still has at least $`hm/3`$ edges to $`H`$, since $`hm\ge r^8`$. The total number missing from $`Y`$ is $`O_F(r^{16})`$. Thus in any disjoint family at most $`O_F(r^{17})`$ regions are lost by Section 3.1, including any used earlier.

An ordinary connection between any two selected reservoirs is available with interior in $`H`$ and length $`O(r\log n)`$ by its diameter. We can ensure distinct contacts at reservoirs used several times by excluding the bounded number of previous contact vertices there.

### 3.3. Inserting one choice between two fresh reservoirs

Use a surviving choice with test source $`s`$ in $`H`$ in place of $`D`$. For two distinct fresh selected reservoirs introduce vertices $`b_1,b_2`$ with all their respective contact edges to $`H-D`$ (one per original contact edge). Give each $`b_i`$ one edge to a new sink $`t`$. We claim there are two edge-disjoint $`s,t`$ paths of total length $`O_F(r^2)`$ using only ordinary vertices of $`H-D`$ between $`s`$ and the final reservoir on each path.

Use unit capacities on undirected edges. Find a first path, then a residual augmenting path, with unused edges usable either way and used edges usable backwards. The first search targets $`b_1`$ and the second targets $`b_2`$. In both searches grow forward from $`s`$ using only ordinary vertices after $`s`$, and backwards from $`t`$ via the target reservoir and then only through ordinary vertices. The target's contacts are all unused, reaching at least $`(hm/3-3Fr)/3`$ ordinary vertices in two backwards steps.

On the forward search, for a reached set $`W`$ containing $`s`$ take its cut in the graph restricted to $`s`$ and ordinary vertices. At least $`(|\partial W|-1)/2`$ edges of this cut are usable outwards. Indeed the first path, if present, restricts here to a single path starting at $`s`$, so the excess of used outgoing over used incoming edges is at most one. With $`k`$ ordinary vertices reached and $`k+1\le n/4`$, the boundary is at least two by the surviving test. Thus the search gains at least one vertex per step up to $`k\ge \lceil 32(F+1)r^2\rceil`$.

The backwards search already exceeds this threshold. For either direction from the threshold up to half of $`H-D`$, the reached ordinary vertices have edge boundary in $`H-D`$ at least $`hk/4-3Fr\ge hk/8`$. On those edges the first path restricts to at most one path, so at least half this last bound minus one is usable in the search direction. Maximum ordinary degree three gives growth factor $`1+\Omega(h)`$. After a further $`O(r\log n)`$ steps both searches reach more than half of $`H-D`$ and meet. Splicing at a meeting and deleting loops finds the required path in each search.

Cancel reversals and discard cycles to decompose the flow into two paths of total length bounded by the sum of the two search lengths. Only one contact per reservoir is in the combined support, so no path can transit the other reservoir. This point would not follow from edge-disjointness alone. The paths are internally disjoint on ordinary vertices. Two passages would need degree four, and ordinary degrees are at most three since source and contact edges each represent a distinct original edge. Remove the sink, realize the contacts and restore the paths through $`D`$. We have a simple path between the reservoirs with two lengths differing by $`u`$, its shorter length $`O_F(r^2)`$. Forbid the ordinary vertices used and all of $`D`$ in subsequent operations, preserving both realizations.

### 3.4. Enough copies and exact length

Suppose we have a disjoint family of more than $`C_2 r^{18}`$ usable regions. Call a difference frequent if it occurs in more than $`C_3 r^{17}`$ of them, with $`C_3`$ larger than the uniform loss constant in Section 3.2. Take $`C_2>FC_3`$. Since $`u\le Fr`$, some region has only frequent differences. Hence the frequent differences have gcd one or two. We may take a list of $`O_F(\log r)`$ of them with the same gcd, starting with any one and adjoining differences that decrease the running gcd, at least halving it each time.

Let $`P`$ be the least power of two at least $`r^{9/2}`$. Reserve two selected reservoirs as common end sets. Build three routes between them, using successive fresh pairs of reservoirs for insertions. For each route cycle through the list of differences repeatedly. Each requested difference is available by the loss bound. Connect the first pair to the first end set, consecutive pairs to one another, and finally the last pair to the second end set by ordinary connections. Inside each intermediate reservoir use its fixed tree between the two contacts. Perform each insertion first, then make its preceding connection with the used vertices already forbidden. Every insertion and its preceding connection increase the running short length by at least one and at most $`O_F(r^2)`$, including the tree paths determined so far.

Stop inserting on the route as soon as its short length reaches $`P/2-r^{9/4}`$, then make the last connection. This uses at most $`O(r^{9/2})`$ operations altogether. For instance, each route has at most $`P`$ insertions and at most $`P+1`$ ordinary connections. This fixes the operation bound independently of $`C_2,C_3`$. The $`\Omega(r^5)`$ reservoirs suffice. Choose the three contacts in each common end set distinct and join them in its fixed tree, taking the median of the three contacts as the common endpoint. The three tree paths from it are disjoint except for the median and one may be trivial. All other reservoirs are used just once along one route. All operations have disjoint interiors outside the reservoirs, with both alternatives protected on every insertion.

We have three internally disjoint paths with the same two endpoints. The short length of each is

```math
P/2-r^{9/4}+O_F(r^2).
```

Each listed difference is available independently $`\Omega_F(r^{5/2}/\log r)`$ times on **each** route, by the upper bound on length per insertion with its connection.

Two short lengths have the same parity. Their union is an even cycle with required increment to $`P`$ equal to $`2r^{9/4}+O_F(r^2)`$. This even integer is attainable. Divide it and the list by the gcd. Modulo any one resulting list entry $`a`$, the residues generated by nonnegative sums are the entire finite group. Each residue needs at most $`a-1`$ summands, since a shortest representation cannot repeat a partial-sum residue. Such a representative has value at most $`(Fr)^2`$. This is below the target after division, so add copies of $`a`$ to reach it. The total number of summands is $`O_F(r^{9/4})`$, fewer than the available copies of each entry. Using the corresponding increments gives a simple cycle of length $`P`$. This proves the routing lemma.

## 4. Small cuts and cycles in a bridgeless piece

Assume now that $`Y`$ is bridgeless, power-free and has expansion at least $`h=1/r`$ as in Section 3. A set with boundary at most a fixed $`j`$ has smaller side of order at most $`jr`$. We call the smaller side small. After deleting $`a`$ vertices with $`1\le a\le Fr`$, there is one component larger than $`n/2`$, called the giant here. Otherwise summing the expansion inequality over remaining components would give $`h(n-a)\le3a`$, impossible for large $`n`$.

### 4.1. Cuts of size two

Take the inclusion-maximal small sides of cuts of size two. They are connected, since every nontrivial cut has size at least two. They are also disjoint. Two intersecting sides have union of order at most $`4r`$, and submodularity of edge boundary together with the lower bound two for the intersection gives boundary at most two for their union.

Every such side $`D`$ containing a vertex of degree below three can be charged to one unit of $`d(Y)`$. Every other such side is a usable region with $`A=D`$. To see this, the two boundary edges have distinct ends in $`D`$, since otherwise one internal edge would be a bridge or the side would be a deficient singleton. In $`Y[D]`$ only those two ends have degree two and all other vertices have degree three. Any internal bridge separates the two ends, since otherwise it is a bridge of $`Y`$. Deleting internal bridges thus leaves a chain of bridgeless components with the two external edges at opposite ends of the chain. Each component has exactly two incident edges to its exterior in $`Y`$, so none is a singleton and each has two distinct ports, by the same bridge argument. A connected bridgeless subcubic graph on at least three vertices is 2-connected, since a cut vertex would require degree at least four.

Choose fixed crossings through all but one chain component and use the two-port fact in the remaining one. The gcd of differences is one or two. Condition (4) holds by uncontracting $`s`$ to $`D`$, since both boundary edges are kept and $`Y`$ is bridgeless. By the routing lemma the number of maximal sides is at most

```math
d(Y)+O_F(r^{18}).\qquad (5)
```

### 4.2. A cycle with all exits available

For a cycle $`C`$ of length at most the absolute $`F`$ of (3), let $`A(C)`$ be its vertex set together with all the nongiant components of $`Y-V(C)`$. This set is connected. Its boundary has size at most $`F`$, since only the cycle vertices can send edges to the giant, with at most one each. Its complement is connected and of order greater than $`n/2`$, so $`|A(C)|\le Fr`$.

Suppose $`A(C)`$ contains no deficient vertex and meets no maximal side of Section 4.1. Inside $`A(C)`$ choose a cycle $`C'`$ minimizing $`|A(C')|`$, defining $`A`$ by the same giant rule for all cycles inside $`A(C)`$. This is well defined, since the connected exterior of $`A(C)`$ stays in the giant, so $`A(C')\subseteq A(C)`$.

We claim $`C'`$ has no chord and every vertex has its third edge going to the giant of $`Y-V(C')`$. There is at least one edge from $`C'`$ to that giant, say at $`z`$. A chord, or a nongiant component with its attachments, would give a path with distinct ends on $`C'`$ and interior outside $`C'`$ and the giant. For a component there are at least two attachment edges by bridgelessness and their ends on the cycle are distinct by subcubicity. Neither endpoint is $`z`$. Use the arc avoiding $`z`$ to close the path. The old giant stays connected and now also reaches $`z`$. The new cycle lies inside $`A(C')`$ and its corresponding set is strictly smaller, a contradiction. Since every vertex here has degree three, the claim follows.

Write $`D=V(C')`$ and $`R=Y-D`$, which is connected. In $`R`$ add one separate leaf for each edge from $`D`$, representing its old end on $`C'`$. In this graph any side of a bridge of order at most half the graph has order $`O_F(r^2)`$. Indeed the graph with leaves has exactly $`n`$ vertices. The corresponding ordinary vertices in $`R`$ have boundary at most $`1+|D|`$ in $`Y`$, hence number at most $`(1+Fr)r`$, and there are at most $`Fr`$ leaves. Take the maximal such small bridge sides. They are disjoint by boundary submodularity as before, now with minimum cut one. They cover every leaf. Partition the exits by which of these sides contains their leaf.

There must be at least three classes. Otherwise take $`D`$ and all the ordinary vertices of the at most two sides containing leaves. Their union in $`Y`$ has order $`O_F(r^2)`$ and boundary at most two, since replacing leaves by the cycle creates no further edges out. This contradicts the exclusion of maximal small two-edge sides.

Any pair of exits of different classes satisfies (4). Indeed a set violating it would consist of $`s`$ and a nonempty proper subset $`U`$ of $`R`$ with at most one edge leaving $`U`$ in $`R`$. By connectedness there is exactly one and both chosen edges must go into $`U`$. Add to $`U`$ all leaves attached there. This gives a small bridge side containing both leaves, a contradiction.

Use both cycle arcs between every such pair of exits. Put $`\ell=|D|`$. If all differences, including zeros, were divisible by some $`m\ge 3`$, then

```math
2a\equiv \ell\pmod m
```

for every directed cyclic distance $`a`$ between vertices of different classes. Take three representatives of different classes in cyclic order and add the congruences for their three intervening distances. This gives $`2\ell\equiv3\ell`$, hence $`\ell\equiv0\pmod m`$. There is an adjacent pair in different classes, so $`2\equiv0\pmod m`$, impossible. Thus the positive differences form a nonempty set of gcd one or two. This proves that the whole region $`A(C)`$ is usable, with the choices taking place on $`D`$ inside it. The small boundary required in Section 3.1 is that of $`A(C)`$, even if the replacement cycle is much longer than $`F`$.

### 4.3. Counting overlaps

We maintain disjoint connected vertex sets, each of order at most $`Fr`$ and with at most $`F`$ edges leaving it in $`Y`$. Start with the maximal sides in (5), together with singleton sets for all deficient vertices not yet covered. While a cycle $`C`$ of length at most $`F`$ avoids the current sets, add $`A(C)`$, dropping the old sets that it meets. This preserves disjointness. Indeed an old set meeting $`A(C)`$ is connected and avoids $`V(C)`$, so it lies entirely in one of the nongiant components used for $`A(C)`$. In particular no covered vertex is ever lost.

A step that meets any old set cannot increase the count. At every other step $`A(C)`$ avoids all initial sets and is usable by Section 4.2. These latter regions over the whole process are pairwise disjoint because coverage is permanent. Thus by (5) and the routing lemma, at termination the count $`p`$ satisfies

```math
p\le 2d(Y)+O_F(r^{18}).\qquad (6)
```

The induced graph $`J`$ on the uncovered vertices has no cycle of length at most $`F`$, and $`d(J)\le d(Y)+Fp`$. By (3),

```math
|V(J)|\le 10(d(Y)+Fp),\qquad
n\le Frp+10(d(Y)+Fp).\qquad (7)
```

The count of sets is useful even when the term $`Frp`$ can be as large as $`n`$. Separating the final sets and isolating all uncovered vertices uses at most

```math
Fp+3|V(J)|\le (62F+30)d(Y)+O_F(r^{18})\qquad (8)
```

edge deletions. All final sets have boundary at most $`F`$ in $`Y`$ and order at most half of $`Y`$. This will bound their orders more sharply when expansion is better on small sets.

## 5. From expanding pieces to general graphs

First let $`G`$ be any power-free subcubic graph of order $`N`$ and put $`\alpha=1/19`$. It suffices to prove (2) for all sufficiently large $`k`$ since for bounded $`k`$ one may delete all edges and increase $`C`$.

Split components recursively. Stop at any piece of order at most $`k`$. In a larger piece cut off a nonempty set of at most half its order if the boundary is less than

```math
g(s)=s/\max(k,s)^\alpha
```

where $`s`$ is the size of the set. Stop if no such cut exists. The total number $`q`$ of edges cut is $`O(N/k^\alpha)`$. Indeed charge each cut to its smaller side at most $`1/\max(k,s)^\alpha`$ per vertex. Successive charged sizes at a vertex decrease at least by half, and there is at most one charge with $`s\le k`$. Summing a geometric series gives the bound. Over final pieces $`X`$ we have

```math
\sum_X d(X)=d(G)+2q .\qquad (9)
```

A final $`X`$ larger than $`k`$ is connected and may have bridges created by the splitting. Contract the components left after deleting its bridges to get a tree weighted by their orders. Choose a vertex of this tree with all branches of weight at most $`|X|/2`$, moving into a heavier branch while there is one. Let $`Y`$ be the corresponding bridgeless component. Each branch has weight at most $`k`$, by the one edge leaving it in $`X`$ and $`g(s)>1`$ for $`s>k`$. Each branch either contains a deficient vertex of $`X`$ or has only that same edge leaving it in the original graph $`G`$. In the latter case the edge is a bridge of $`G`$ and the branch contains a whole leaf component of the original bridge forest. Indeed either side of an edge of a finite tree contains a leaf of that tree. The branches in question are disjoint even across different $`X`$. Thus writing $`b_X`$ for the number of branches (zero for pieces of order at most $`k`$), we have

```math
\sum_X b_X\le \sum_X d(X)+\ell(G).
```

Cut them off with one edge each and keep them as bounded pieces. We have $`d(Y)\le d(X)+b_X`$.

The graph $`Y`$ still has boundary at least $`g(s)`$ on the smaller side of each cut. Put every branch back on the side of its attachment. The boundary is unchanged and the smaller order cannot decrease, so the claim follows by monotonicity of $`g`$.

Keep $`Y`$ whole if $`|Y|\le k`$. Otherwise put $`n=|Y|`$. Its expansion is at least $`n^{-\alpha}`$, so (8) applies. All resulting sets have order at most $`k`$ since $`g(s)>F`$ for $`s>k`$ and $`k`$ sufficiently large. The additive error $`O_F(n^{18/19})`$ in (8) is $`O_F(n/k^\alpha)`$. Summing this and the deficiency costs over all pieces, including the bridge cuts and the initial $`q`$ cuts, gives $`O_F(d(G)+\ell(G)+N/k^\alpha)`$ by (9). As $`F`$ is absolute, this proves (2) for subcubic graphs.

For general $`G`$, while some degree exceeds three delete an incident edge at such a vertex. At most $`d(G)`$ edges are deleted, since the sum of excesses over three drops at least once per step. The absolute deviation $`d`$ cannot increase, since an increase at the opposite endpoint is at most one. In the resulting spanning subcubic graph $`G'`$ we have

```math
\ell(G')\le\ell(G)+2d(G).
```

Indeed its leaf components meeting a deleted edge can be charged to distinct deleted edge ends. Each other leaf component has exactly one edge leaving it also in $`G`$, so contains an original leaf component as above. Apply the subcubic result to $`G'`$ and include the deleted edges, proving Theorem B after adjusting $`C`$.

Take $`k=\lfloor n/2\rfloor`$ in (2). The sum of the original boundaries of the resulting components is at most twice the number of deletions. At least one component therefore has boundary divided by order at most $`2C(k^{-1/19}+(d(G)+\ell(G))/n)`$. This proves (1). The assertion at expansion $`n^{-1/20}`$ follows by taking $`\delta<1/(2C')`$ and then $`n`$ sufficiently large.

## 6. Bridges and the remaining case

In particular, the bounded-component conclusion for bridgeless cubic graphs implies a balanced cut with $`O(n^{18/19})`$ edges. Group the components for $`k=\lfloor n/2\rfloor`$ until their total order first reaches $`n/4`$, leaving at least $`n/4`$ on the other side.

For each fixed $`h>0`$, a sufficiently large cubic counterexample of expansion at least $`h`$ would have $`\Omega_h(n)`$ disjoint leaf components by (1). At most one of them has order above $`n/2`$, and all the others have order at most $`1/h`$ by their single edge out. Each is a simple 2-connected power-free graph with just one degree-two vertex and all other degrees three. Indeed no leaf component of a cubic graph can be a singleton, and each is bridgeless and subcubic. This pins down a separate obstruction in the presence of bridges.

Conversely, suppose **one** such graph $`T`$ with one degree-two vertex exists. From any connected cubic graph $`B`$ one could construct a cubic counterexample. Replace each edge by a path of length three and attach a separate copy of $`T`$ by one edge from each new vertex to the degree-two vertex of its copy. Every cycle lies in a copy or has length a multiple of three. Moreover a uniform positive expansion bound on the input graphs gives one on the outputs for fixed $`T`$. Partition the output into connected sets, one per original vertex, taking with it its three neighboring new vertices and their copies. Each set has the same size $`b=4+3|T|`$, and the edges between sets represent $`B`$. If a cut has $`q`$ edges then at most $`q`$ sets are split. Let $`I`$ index the whole sets on the smaller side, so $`|I|\le |B|/2`$. The boundary of $`I`$ in $`B`$ is at most $`q+3q`$, allowing three edges per split set. If $`B`$ has expansion at least $`h_0>0`$, the smaller side in the output has size at most $`b(4q/h_0+q)`$. This construction is conditional and supplies no example of $`T`$.

**Earlier work.** The first statement of this section was proved earlier for bounded degree by Nostos (note N125 in [Prixkuri/Erdos-64](https://github.com/Prixkuri/Erdos-64), 14 December 2026), and the construction above is a cubic variant of the reduction in note N303 of the same archive.

The bounded sets in (2) can themselves have extremely few edges to the outside. There is no lower bound here on the surplus of a quotient after contracting them. A cycle of two-port regions illustrates that issue. The gcd argument controls the step size of a progression from repeated crossings, but it does not ensure that the progression reaches twice its starting length. The routing lemma uses expansion precisely to choose how many crossings to use and control the closing cost.

**Open.** The original question for all cubic graphs, including those with these small cuts, and for arbitrary minimum degree at least three, remains open. No counterexample is known.
