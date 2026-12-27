# Erdős–Gyárfás loop: progress log

Working directly, without erdos64 or Pastoral. Each entry is one step. Nothing here is a proof unless it says
"proved" and gives the argument.

Target: a smallest cubic counterexample has no 2-edge cut {ac, bd}. Notation: A, B are the two sides; S and T are the
sets of a–b path lengths inside A and c–d path lengths inside B. A part is a connected graph with exactly two vertices
of degree 2 (the ports), all others of degree 3, and no cycle of power-of-two length.

## Iteration 1 (24 Dec 2026)

**The planned search is uninformative.** Two parts A and B whose sums s + t + 2 all miss the powers of two glue,
across the edges ac and bd, into a cubic graph with no power-of-two cycle: a counterexample. So searching for such
pairs among small parts is the same as searching for small cubic counterexamples, which are known not to exist below
30 vertices (Markström). The sumset question has to be asked with minimality built in.

**Checked:** parts on at most 16 vertices. nauty geng lists every connected C4-free graph with degrees 2–3 and the
right edge count; filtering to exactly two degree-2 vertices leaves 1, 11, 75, 677 and 7,639 graphs on 8, 10, 12, 14
and 16 vertices. None has an inside cycle free of lengths 4, 8 and 16. This matches erdos64's F11 (at least 19
vertices with two degree-2 vertices and the rest of degree ≥ 3); the degree count forces an even order, so a part
here has at least 20 vertices.

**Revised step: replacement.** By minimality, a part B used as a side can't be swapped for a smaller part B′ whose
path-length set is a subset of T: the swapped graph would be a smaller cubic graph, and any power-of-two cycle in it
would either lie inside B′ or cross the cut with a length already in S + T + 2. So the useful question is whether
every part's path-length set contains the path-length set of some smaller part. If it does for every part, a smallest
cubic counterexample has no 2-edge cut.

**Next:** enumerate all parts on 20 and 22 vertices with a SAT solver (pysat is in erdos64's data folder, used
read-only), compute each path-length set, and check whether each 22-vertex part contains some 20-vertex part's set.
Status: open.

## Iteration 2 (25 Dec 2026)

**Checked: no part has 20 vertices.** nauty geng generated every connected C4-free graph on 20 vertices with degrees
2–3 and 29 edges (exactly two degree-2 vertices), about 1.3 million graphs, in eight slices. A C filter (scratchpad
`pf.c`) removed every graph with a cycle of length 8 or 16, which on 20 vertices are the only other powers of two.
Nothing survived. The filter agreed with the Python cycle enumeration on all 6,280 graphs of a sample (every graph with
degrees 2–3 on 12 vertices, plus a slice on 16).

**Consequence (proved, given the computation):** in a cubic counterexample, each side of a 2-edge cut with distinct
ends a ≠ b is a part, so it has at least 22 vertices, and the whole graph at least 44. That's weaker than the reported
cubic verifications, so it rules out nothing new. Its use is to locate the smallest parts for the replacement test.

**Next:** run the same enumeration on 22 vertices (about ten times as many graphs, several minutes in the background),
save the parts and their path-length sets, then run the subset test against 24-vertex parts, built as Markström's
24-vertex cubic graphs with one edge removed. Status: open.

## Iteration 3 (26 Dec 2026)

**Checked: no part has 22 vertices.** The same pipeline (geng `-c -d2 -D3 -f 22 32:32`, 64 slices, filter `pf`) ran over
roughly 21 million graphs; one slice alone produced 336,587, so the generator was running. Nothing survived. Parts
therefore have at least 24 vertices, and a cubic counterexample with a 2-edge cut has at least 48.

**Assessment (honest):** these computations only raise the smallest part's size. They can never settle the 2-edge-cut
lemma, which is a statement about parts of every order. The replacement criterion still needs a general argument, so
small parts will serve only as test cases for a candidate argument. And since the smallest part already exceeds 22
vertices, test cases will be rare and costly to find (the 24-vertex run is about 300 million graphs, about an hour on
8 cores).

**Next:** run the 24-vertex enumeration in the background. Meanwhile, work on a general replacement argument: given a
part B with path-length set T, build a smaller power-free part whose set is contained in T. Status: open.

## Iteration 4 (26 Dec 2026)

**Status of the 24-vertex run:** 38 of 256 slices done after an hour. No parts so far. That is much slower than
estimated: about 6–7 hours in total on 8 cores. Left running in the background; results land in scratchpad `eg/p24/`.

**Written attempt: a general bound from intervals (checked; it doesn't close the gap).** Put the two sides' path-length
sets S and T together. Every s + t + 2 must avoid the powers of two. If S + T contained an interval of integers of
length at least half its upper end, it would contain 2^k − 2 for some k, which is a contradiction. So the lemma would
follow from this: for a two-port part on p vertices, the path-length set contains an interval (or, in the bipartite
case, an arithmetic progression with difference 2) of length at least about p/2.

*Adversarial check:* that is a statement about long consecutive runs of cycle or path lengths in graphs of minimum
degree 3. Known results of that kind (Liu–Montgomery and others) need large average degree or large order, and no such
result gives a run of linear length in cubic graphs. Cubic graphs with long gaps in their path-length sets plausibly
exist, for example graphs made of chained small gadgets, whose path lengths cluster. So this reduction trades one open
problem for another, and it is not a proof.

**Still open:** a general replacement argument. Next: when slices of the 24-vertex run finish, check any parts found;
meanwhile try the gadget-chain idea. Build a part with a sparse path-length set by hand and see whether it can avoid
the powers of two. If it can, the interval route is dead and should be recorded as such.

## Iteration 5 (26 Dec 2026)

**24-vertex run:** 75 of 256 slices done; still no parts.

**Experiment: how dense are path-length sets in practice?** I wrote a scratchpad tool, `pl.c`. For each cubic graph it
deletes one edge ab and lists the lengths of all a–b paths. I ran it on 600 cubic graphs of girth at least 5: the
first 300 from one geng slice at 24 vertices and 300 at 26.
- On average, the longest run of consecutive lengths covers 96% (24 vertices) and 93% (26 vertices) of the range from
  the shortest to the longest path.
- In the worst case the run still covers 73% of the range: 16 consecutive lengths inside 4–25.
- The ranges reach n − 1, so the longest paths are Hamiltonian.

**Reading:** this supports the interval route, but it is not evidence about parts. These graphs have cycles of length
8 or 16 and the sample is biased, since all of it comes from one geng slice. If the interval lemma holds for parts, it
gives the 2-edge-cut lemma in one line:
- S and T each contain a run of length at least half their maximum.
- So S + T + 2 contains a run [x, y] with y ≥ 2x roughly, which contains a power of two.

**Refined open lemma (the real gap for this route):** a two-port part on p vertices whose a–b path-length set has a
run of length at least (max S)/2 + 1. That needs a dedicated argument, for example induction along an ear
decomposition. No proof yet. Next: attempt that induction on paper and check it adversarially against the sample's
worst case.

## Iteration 6 (26 Dec 2026)

**24-vertex run:** 97 of 256 slices done; still no parts.

**Ear-decomposition induction: fails as designed.** Removing an ear destroys the degree-3 condition. In general
2-connected graphs the half-run statement is false: a cycle with ports at antipodal points has only one port-to-port
length. Any induction would have to keep minimum degree 3 at every step, and ear removal does not.

**Refuted: the half-run lemma for C4-free two-port graphs.** I wrote a scratchpad tool, `pp`, that reads the two
degree-2 vertices as ports. I ran it on all C4-free two-port graphs with degrees 2–3 on 14, 16 and 18 vertices, and on
1/16 of those on 20 vertices. I counted graphs with at least two port-to-port paths whose longest run is shorter than
half the longest path. A run here means consecutive lengths, or lengths of one parity, counted at double width.
- 14 vertices: 39 of 677.
- 16 vertices: 118 of 7,639.
- 18 vertices: 506 of 101,546.
- 20 vertices: 78 of 74,427 in the slice.
- Worst case: on 18 vertices the port-to-port lengths are only four values within 3–7. The ports sit in a small region
  that the rest of the graph hangs off.

**Consequence:** the interval route needs more than minimum degree 3. It would have to use the fact that a part in a
smallest counterexample has no further small cuts. In the bad examples, the bulk of the graph hangs off a 2-cut that
the ports' paths do not cross, so a nested 2-edge cut sits inside the part.

**Revised open lemma:** if a part has no internal 2-edge cut separating the ports from the rest, its path-length set
has a half-run. This would be a 3-edge-connected-relative version. Next: re-run the search restricted to such parts
(add a filter: B plus the edge cd is 3-edge-connected) and see whether the bad cases vanish.

## Iteration 7 (26 Dec 2026)

**24-vertex run:** 111 of 256 slices done; still no parts.

**Proved: the minimal side has no inner cut.** Let G be cubic and bridgeless. Choose a 2-edge cut whose side B is
inclusion-minimal among all sides of 2-edge cuts, and let c, d be its ports. Then B + cd is 3-edge-connected.

*Proof.* Suppose B + cd has a cut of at most two edges, splitting it into X and Y.
- If cd is one of the cut edges, with c in X and d in Y, then in G the side X is bounded by the other cut edge and
  c's edge out of B. That is at most 2 edges, and X is strictly inside B, which contradicts minimality. With a single
  edge, X would be bounded by a bridge, which is excluded.
- If cd is not a cut edge, both ports lie on one side, say X. Then Y contains no port, so its boundary in G is the
  same as in B + cd: at most 2 edges, with Y strictly inside B. This also contradicts minimality.

*Adversarial check:* both cases are exhaustive, and the sides X and Y are non-empty by definition. The argument assumes
G is bridgeless, which is a separate lemma (open here unless it's in erdos64's findings).

**Experiment: does the filter remove the bad cases?** Run on all C4-free two-port graphs on 14–18 vertices and a
1/16 slice on 20, keeping those where B + cd is 3-edge-connected:
- Half-run failures drop from 39, 118 and 506 to 7, 13 and 15, and to 0 in the 20-vertex slice.
- The worst run is about 0.41–0.5 of the maximum, against 0.29 before.

**Experiment: pairs of sets.** I collected the distinct port-to-port length sets on 10–18 vertices, plus 1/8 of
20 vertices, and checked every pair for whether s + t + 2 always misses the powers of two.
- Without the filter: 493 sets, 8 pairs that miss every power.
- Both sides filtered: 359 sets, **0** pairs that miss.
- Minimal side filtered, other side arbitrary (the situation the proved lemma gives): 4 pairs miss. In every one, the
  arbitrary side has a port-to-port length of 1 (adjacent ports) or is lopsided, and the graphs are below 24 vertices,
  so neither side could be a real part.

**Status:** evidence, not proof. The sets come from graphs far smaller than real parts, which need at least 24
vertices. The open statement is now precise:
- (A) Let B be a part with B + cd 3-edge-connected and path-length set T, and let A be any part with set S. Then some
  s + t + 2 is a power of two.
- Next: handle adjacent ports in A, which also give a nested cut; then attack (A) by proving that T contains both a
  value 2^n − 1 and a run around it.

## Iteration 8 (26 Dec 2026)

**24-vertex run:** 132 of 256 slices done; still no parts.

**Adjacent ports.** If A's ports are adjacent, adding ab to A would create a double edge. So the constraint "some
s + 1 is a power of two" comes from a simple graph only when the ports are not adjacent. Pushing a and b across the cut
gives the new cut {aa′, bb′}, with S′ = (S \ {1}) − 2 and T⁺ = {1} ∪ (T + 2). The crossing sums stay the same, but B⁺
is no longer the minimal side, so the reduction gains nothing.

**Refuted: statement (A) as a set-level statement, even with bridgeless A.** I required A + ab to be bridgeless (481
sets on 10–18 vertices) and kept B minimal with B + cd 3-edge-connected (359 sets). One pair still misses every power
of two:
- B has 14 vertices, T = {6, …, 12}. A has 18 vertices, S = {1} ∪ {9, …, 17}.
- Check: with s = 1, the sums s + t + 2 run over 9–15; with 9 ≤ s ≤ 17 they run over 17–31. Neither range contains 4,
  8, 16 or 32.
- The pair also passes every constraint derived so far: 7 + 1 = 8 is in T + 1 and 15 + 1 = 16 is in S + 1.

**Consequence: the set-level route is dead.** Recording a part only by its port-to-port path-length set loses too much.
Compatible pairs (S, T) whose sums miss every power exist, and no set-level lemma about two-port graphs can close the
2-edge-cut case. Any proof must use the parts' internal power-freeness: no cycles of length 4, 8 or 16 inside A or B.
The sets in the bad pair come from graphs that have such cycles. There's no other way to bring that condition in.

**What's left of this route:** real parts only (power-free, at least 24 vertices). If the 24-vertex run finds none,
the smallest part is at least 26 vertices and the search becomes infeasible here (26 vertices is roughly 10× again).
I'll check the run's result; if it is empty, I'll stop the loop and report the route as dead at this scale.

## Iteration 9 (26 Dec 2026)

**24-vertex run:** 175 of 256 slices done; still no parts. About 2 hours remain.

**Cross-check against erdos64's findings (read-only).** I searched the findings dump for cut and bridge results.
- **Already in the project:** the 2-edge-cut join setting is formalized for arbitrary L. The finding about
  `H268.join2` / `Min248` proves in Lean that a KeyMin graph glued at two edges gives a minimal two-root side whose
  forbidden set is B = {n : some m in T with n + m + 2 in L}. That is exactly the (S, T) setting of iterations 1–8, so
  this route has reproduced the project's existing framework rather than gone past it.
- **Bridges are not excluded.** The project proves that each side of a bridge in a {C4, C8}-free graph of minimum
  degree 3 has at least 22 vertices, but not that bridges cannot occur. So the lemma of iteration 7 (the minimal side has
  no inner cut) still rests on an unproved bridgeless assumption.
- **Why the set-level failure was predictable:** the project's general-L lemmas can never be contradictory, because
  the Petersen graph is key-minimal for L′ = {4, 16, 32, …}. Iteration 8's bad pair is the 2-edge-cut instance of
  that obstruction. Anything that forgets which lengths are actually powers of two, or ignores the parts' internal
  cycles, will hit it.

**Status:** no new theorem. The route reduces to computing real parts, which needs at least 24 vertices and grows about
10× per two vertices. Plan: wait for the 24-vertex result. If it is empty, stop the loop and report the route as dead
at this compute scale.

## Iteration 10 (26 Dec 2026)

**24-vertex run:** 215 of 256 slices done; still no parts. About 1 hour remains.

**Attempt: smallest cubic counterexamples are bridgeless. Not proved.** Let uv be a bridge, U the side containing u,
and x, y the other neighbours of u in U.
- Suppression: U − u + xy is cubic and smaller (when x and y are not adjacent). Its forced power-of-two cycle must use
  xy, so U has a cycle through x-u-y of length 2^k + 1. That is not a contradiction.
- Doubling: two copies of U joined at u. This has 2|U| vertices, which may be no smaller than G, so minimality doesn't
  apply.
- With x and y adjacent, triangle xyu: the suppression makes a double edge, and the same problem arises.

*Adversarial check:* each reduction either keeps a cycle length that is off by one from a power of two, or loses
smallness. That is the same off-by-one phenomenon as in the 2-edge-cut case: suppressing a vertex shifts lengths by 1,
and powers of two are not closed under that shift. Recorded as open. Iteration 7's lemma stays conditional on it.

## Iteration 11 (26 Dec 2026): loop stopped

**Checked: no part has 24 vertices.** All 256 slices of geng `-c -d2 -D3 -f 24 35:35` went through `pf`, and nothing
survived. So in a cubic counterexample, each side of a 2-edge cut (with distinct ports) has at least 26 vertices, and
the whole graph has at least 52. As before, that is weaker than the reported verifications through 60–65 vertices.

**Verdict on this route: dead at this scale.**
1. The set-level version of the 2-edge-cut lemma is false. Iteration 8 found a pair (S, T) satisfying every derived
   constraint whose crossing sums miss every power of two.
2. The only way left is to use real parts, which have no cycle of length 4, 8 or 16 inside. None exist on 24 or fewer
   vertices, and the 26-vertex search would be about 10× the 24-vertex run (about 60–70 hours on this machine).
3. The structural lemmas found along the way hold only conditionally. The minimal side's no-inner-cut lemma needs
   bridgelessness, which is still open (iteration 10).

**Kept results:**
- No parts exist on 24 or fewer vertices (computed).
- The minimal side has no inner cut, assuming no bridges (proved).
- The set-level lemma is refuted, with an explicit pair.
- The half-run lemma is refuted for general C4-free two-port graphs.
- The obstruction is the same off-by-one phenomenon as the project's Petersen/L′ obstruction.

The conjecture remains open.

---

# Phase 2: switching directions (restarted 26 Dec 2026)

The 2-edge-cut route is dead at set level (see iteration 11). Rather than stop, the loop now switches direction
whenever one dies. Queue:
1. **Local separation** (attacks gap 1). RAILS proves a local statement: in a power-free subcubic graph, a geodesic
   whose L-neighbourhood has every edge separated at length L has length bounded in L. So in a counterexample, every
   long geodesic passes near an unseparated edge. Such an edge either lies on no cycle of length ≤ L, or has a partner
   f lying on every short cycle through it. The goal is to classify these edges and show either kind is impossible in
   bulk. That would combine RAILS with the large-girth theorem.
2. **Degree ≥ 4 vertices** (gap 2): reduce them to the cubic case under KeyMin.
3. **Exchange lemma** (section 2 of the status doc): sharpen it for the forced (2^k + 1)-cycles.

## P2 iteration 1 (26 Dec 2026): local separation, first look

**Two elementary reductions (proved; short, checked).** Let G be a cubic counterexample, fix L, and let U be the set of
edges not separated at length L.
- *Every vertex is within distance D(L) of U.* If v were farther than R from U, a geodesic from v to a vertex at
  distance ⌊R/2⌋ stays within R/2 of v. So every edge within distance L of that geodesic is separated, provided
  R/2 > L + 1. By the local RAILS theorem its length is bounded in L, so R is bounded. This needs G connected with
  diameter > R; small G is covered by the computer verifications.
- *Paired edges reduce to unshort edges.* If every cycle of length at most L through e uses f, then e lies on no cycle
  of length at most L in G − f. So U consists of edges with no short cycle, either in G or in G minus one edge.

**Data: separation in the near-counterexamples.** I wrote a scratchpad tool, `sep.c`, which lists all cycles of length
at most L and classifies each edge. I ran it on the census graphs in erdos64's `data/markstrom` (cubic {C4, C8}-free
graphs; their only power-of-two cycle is 16):
- n = 24: every edge is separated at L = 10. At L = 6–7, the 6 edges of one graph lie on no short cycle and 24 are
  paired.
- n = 28 (251 graphs): at L = 9, most graphs have every edge separated; the rest have 2–8 paired edges.

So these graphs are uniformly separated at small L. They escape RAILS only because N(L) is enormous, not
structurally. This says a counterexample, if one exists, is large and structurally unlike them (it must contain U-edges
near every vertex).

**Next (direction 1):** read the large-girth proof (scratchpad `eg/PROOF.md`) and decide whether it is local. Is a
large region in which every edge lies on no short cycle enough, or does it need global girth? If it is local, a
counterexample needs both U-edges near every vertex and no large tree-like region, which narrows the structure to
dense mixtures of paired edges.

## P2 iteration 2 (26 Dec 2026): is the large-girth proof local?

I read the structure of scratchpad `eg/PROOF.md`, the unrefereed large-girth proof.

**Finding: the proof is global, but by density, not by any rigid global property.**
- Girth is used only locally: nonbacktracking walks of bounded length are paths, and at scale L the current graph has
  no cycle shorter than L.
- The engine is a global count. The excess Φ(J) = e − 1.34·v exceeds 0.1n (equation (7)), coming from minimum degree 3
  (Φ = 0.16n when cubic) after deleting high-degree vertices. Section 1 also tracks only o(n) or εn errors.
- So the proof should survive replacing "every vertex has degree ≥ 3" with "all but βn vertices have degree ≥ 3", for a
  small absolute β. The slack in (7) is 0.16n − 0.1n.

**Candidate lemma R (robust large girth): unverified.** There are absolute β > 0 and g such that every graph with
girth at least g, maximum degree 3, and at most βn vertices of degree below 3 has a power-of-two cycle.

**Consequence if R holds (checked).** In a cubic counterexample G, let R_g be the set of vertices with no cycle of
length below g within distance g/2. Then G[R_g] has girth at least g, because any vertex on a shorter cycle is
excluded. Its vertices of degree below 3 are exactly those with a neighbour outside R_g. So R gives
|∂R_g| > β|R_g|: the tree-like part of a counterexample is all boundary, and short cycles are spread through the
whole graph at density.
- Together with RAILS (short cycles that separate everywhere are impossible) and P2.1 (every vertex is near an
  unseparated edge), a counterexample would have to be a dense mixture of short cycles that fail to separate edges,
  meaning local 2-edge cuts everywhere.

**Open:** check R line by line against PROOF.md. Every use of "minimum degree 3" and "edge-minimal" (Section 1's
degree sum ≤ 6n, the set M, equation (2)) must tolerate βn defective vertices. Next iteration.

## P2 iteration 3 (26 Dec 2026): robust large girth, checked against the proof

**Check of lemma R against PROOF.md (line by line on every degree use).**
- Section 1 (high degrees) is vacuous for maximum degree 3: no vertex has degree above Δ ≥ 4, so J = G.
- Edge-minimality is used only there.
- Sections 2–4 use only two things: the potential inequality (7), Φ(J) − (a − 1)Σu(d_J(v)) > 0.1n with a = 1.34,
  and girth. Here u(d) = 0 for d ≤ 3.
- Low-degree vertices enter only as vertices of X that are not terminals, or inside the components and tree slack in
  (9). No step needs them to be absent.
- The telescoping ends in a forest with Φ ≤ 0. Every error term is relative to n.

**Lemma R\* (conditional on PROOF.md being correct; that proof is unrefereed).** Every graph with maximum degree at
most 3, girth at least g\*, and at least 1.45·n edges has a power-of-two cycle. (Then Φ ≥ 0.11n > 0.1n.)

**Corollary (proved from R\*, checked).** In a cubic counterexample G on n vertices, write g = g\*.
1. *Short cycles cannot be destroyed cheaply.* Every vertex set X meeting all cycles of length below g has
   |X| > n/31. Otherwise H = G − X has girth at least g and 2e(H) = 3|H| − e(H, X) ≥ 3|H| − 3|X|. So e(H) ≥ 1.45|H|
   when |X| ≤ |H|/30, which holds when |X| ≤ n/31. That contradicts R\*.
2. *Many disjoint short cycles.* A maximal family of vertex-disjoint cycles of length below g covers a set meeting all
   such cycles, of size less than g·p, where p is the size of the family. So p > n/(31g): a linear number of disjoint
   cycles of bounded length.
3. *Isoperimetry.* More generally, every induced subgraph of girth at least g has edge boundary greater than 0.1·|H|.

*Adversarial check:* in item 1 the degree count uses only that G is cubic and X is removed. H may be disconnected or
have isolated vertices, and R\* allows that. Item 2 uses that every short cycle meets the union of the family, by
maximality. Nothing uses minimality of G, so the corollary holds for every cubic power-free graph, not just a smallest
one.

**Where this leaves gap 1.** A counterexample has Θ(n) disjoint cycles of length below g\*. That is exactly the
bounded-piece regime of Theorem B. The large-girth Section 3 mechanism (two arcs per piece, links to other pieces,
more than a third of positions linked, differences not all ≡ 0 mod 3) is designed for long pieces, where links do not
return to the same piece. Next: try to run Sections 3–4 with bounded pieces (length < g\*), where girth no longer
prevents a link from returning to its own piece. Identify exactly which step breaks.

## P2 iteration 4 (26 Dec 2026): what breaks with bounded pieces

The setting: a cubic counterexample has p > n/(31g\*) disjoint cycles of length below g\* (P2.3). I ran PROOF.md's
Sections 3–4 with these as pieces.

**Steps that survive with bounded pieces:**
- *Two arcs per piece.* Entering and leaving a piece of length ℓ at distance a apart gives lengths a or ℓ − a,
  a flexibility of |ℓ − 2a|. This is bounded but nonzero unless the entry and exit are antipodal.
- *The mod-4 / more-than-a-third argument* (Section 3) is local and uses only bounded data, as in RAILS. It should
  carry over, given more than a third of positions linked to other pieces.

**The step that breaks (identified exactly): the closure.**
- Section 4 needs an auxiliary graph on branch pieces with average degree → ∞, so that Liu–Montgomery applies.
- That degree comes from piece length: a piece of length about L has about αL links. With pieces of length below g\*,
  every piece has at most 3g\* links, so the auxiliary graph has bounded degree, and Liu–Montgomery is unavailable.
- Girth was also used to stop short links from returning to their own piece, or making two links between the same
  pair of pieces cross. With bounded pieces this has to be handled by hand. That's minor, since such links create
  more short cycles, which only add structure.

**The replacement it would need (precise; open).** Let Γ be the bounded-degree graph whose vertices are pieces and
whose edges are short links. A cycle of Γ through m pieces lifts to G-cycles whose lengths fill a range
[A, A + W], with W at least a fixed fraction c·A when a constant fraction of pieces on it are flexible. The
large-girth proof gets W > A; here W/A ≥ c for some small c > 0 depending on g\*. So the cycle-length set of Γ (on its
flexible part) would need no gaps of ratio above 1 + c in a long range [x₀, X]. That is a ratio-gap version of the
conjecture for Γ: weaker (one cycle in each window [x, (1 + c)x] instead of hitting 2^k exactly), but still not
known to me.

**Assessment:** this route turns gap 1 into a ratio-gap cycle spectrum statement for bounded-degree graphs. Not dead,
but it needs a new idea. Next iteration: look for existing ratio-gap cycle-spectrum results by web search, e.g. cycle
lengths in every interval [x, (1 + c)x] for graphs of minimum degree 3 (Verstraëte, Sudakov–Verstraëte, Fan,
Liu–Montgomery). If a usable result exists, plug it in. If not, switch to direction 2 (degree ≥ 4) for a while.

## P2 iteration 5 (26 Dec 2026): literature check for ratio-gap cycle spectra

Searched the web for results guaranteeing a cycle length in every window [x, (1 + c)x]. I read the statements of
arXiv:2511.03085, 2612.39949 and 2612.40843; the latter two are recent and their proofs unchecked.

**Nothing usable.**
- Bai–Grzesik–Li–Prorok (JCTB 2026): 2-connected graphs of minimum degree k ≥ 4 have k cycle lengths in arithmetic
  progression, plus residue classes mod k. The Petersen graph is the exception at k = 3. These are fixed counts with no
  window statement.
- Chen–Hao–Shan (Dec 2026): in a Hamiltonian graph of minimum degree 3, every edge lies on cycles of at least
  1 + 10⁻¹³n distinct lengths. That is a linear count, but neither window coverage nor gaps. Their example (cubic
  Hamiltonian graphs built from K_{3,3} copies) has lengths through an edge exactly {4t, …, 6t}, even, with n = 6t.
- Li–Yu–Zhou (Dec 2026): Hamiltonian graphs of minimum degree 3 have at least cn lengths. They also construct
  2-connected graphs of minimum degree 3 with |L(G)|/circumference → 0. This doesn't refute bounded ratio gaps (a
  geometric sequence has few terms), but it shows the spectrum can be very sparse.
- Sudakov–Verstraëte (2008): average degree d and girth g give Ω(d^⌊(g−1)/2⌋) consecutive lengths. This needs d large,
  so it doesn't apply to bounded-degree Γ.

**Verdict:** direction 1's remaining gap, a ratio-gap spectrum for the bounded-degree piece graph, has no known tool.
It is parked, not dead: P2.3's corollary (linear number of disjoint short cycles; isoperimetry of high-girth regions)
stands. **Switching to direction 2 (degree ≥ 4 vertices).** First step: list what erdos64 already proves about
high-degree vertices in KeyMin graphs (findings, read-only), then attack the first unproved case.

## P2 iteration 6 (26 Dec 2026): direction 2 surveyed; a flexibility budget lemma

**Direction 2 (degree ≥ 4), survey of erdos64 findings (read-only).** The project already has:
- In KeyMin graphs, no edge joins two vertices of degree ≥ 4, and every vertex has a cubic neighbour.
- Triangle-contraction rules at quartic vertices (Lean).
- A 25-vertex {C4, C8}-free graph with degree sequence 4·3²⁴, which shows non-cubic examples exist.
- Vertex splitting (degree 4 into two cubic vertices) increases the order, so minimality doesn't apply. A cycle through
  the new edge maps back with length −1: the off-by-one again.

This direction is well covered by the project, and reducing to the cubic case can't by itself prove the conjecture
while the cubic case is open. Deprioritized.

**New, proved: flexibility budget lemma (generalizes section 2 of the status doc to many switches).** Let C be a
cycle of length m in a graph with no power-of-two cycle. Take an independent family of switches on C, each changing the
length by a positive amount at most D. Suppose some set V of values with gcd 1 has each value occurring at least
M(D) = D² + 2D times. Then the total Σ of all switch values satisfies Σ < m + c(D).
- *Subset sums:* with v₀ = min V, reserve v₀ − 1 copies of each value in V and D² + D copies of v₀. Every residue mod
  v₀ is then a reserved subset sum at most D² (using at most v₀ − 1 elements, since V generates ℤ/v₀). Given a target
  T, take a prefix P of the unreserved switches with T − P in [D², D² + D] (steps are at most D). Add a reserved subset
  with sum s ≤ D² and s ≡ T − P (mod v₀), then fill T − P − s (a multiple of v₀, at most D² + D) with reserved
  copies of v₀. So every T in [D², Σ − c(D)] is a subset sum, where c(D) bounds the reserve's total.
- *Conclusion:* lengths m + T for all such T are realized by simple cycles, by independence. The power of two 2^j in
  (m, 2m] must be missed, so m + Σ − c(D) < 2^j ≤ 2m, giving Σ < m + c(D).
- *Variant:* if all values are even (gcd 2) and m is even, the same bound holds.

*Adversarial check:* independence is what makes every subset of switches simultaneously valid. The reserved copies
and the prefix are disjoint sets of switches. The bound is vacuous if 2^j − m < D², and that only helps.

**Meaning:** in a counterexample, no cycle can carry independent lengthening switches whose total exceeds its own
length (beyond a constant), unless their values share a factor. This is the W > A requirement of the large-girth proof
in a closure-free form. One cycle suffices; no Liu–Montgomery is needed. With short pieces this is now plausible to
violate: a cycle that crosses a pentagon on one edge has a switch worth 3 for 1 edge used. So the target is a cycle
whose crossings of short pieces are mostly through short arcs, with mixed switch values.

**Next (direction 4, flexibility):** decide whether the Θ(n) disjoint short cycles of P2.3 force such a cycle. Start
by measuring, on cubic graphs of small girth (random cubic graphs, census graphs), the best ratio Σ/m over cycles with
an independent switch family. Test whether it exceeds 1 in practice and what blocks it.

## P2 iteration 7 (26 Dec 2026): flexibility measured, and a two-sided form

**Two-sided form of the budget lemma (proved, same subset-sum argument).** If the independent switches on C have
both signs, and the frequent values have gcd 1, the realized lengths cover [m − Σ⁻ + c, m + Σ⁺ − c]. That interval
must sit strictly between two consecutive powers of two, so the total flexibility satisfies Σ⁺ + Σ⁻ < m + 2c. (The
one-sided case is Σ⁺ < m + c.)

**Measurement (scratchpad `flex2.py`).** For each census graph (all four at 24 vertices, the first six at 26 and the
first six at 28), I took a greedy packing of disjoint cycles of length at most 9 as pieces. Then I enumerated every
cycle C and summed |ℓ − 2a| over the pieces that C crosses in exactly one arc of length a.
- For cycles of length at least 12, the best ratio of flexibility to length is about 0.35–0.58 in 15 of 16 graphs.
  One graph reaches exactly 1.0, at length 12 with flexibility 12.
- The maximum flexibility over all cycles is only 5–12. With 5–8 pieces each giving at most ℓ − 2, flexibility is
  capped by the number of pieces crossed, while cycle length keeps growing.

**Reading:** in these near-counterexamples, long cycles carry flexibility well below their length. The budget lemma
would be violated only by cycles that cross pieces densely through short arcs, and nothing forces such cycles to
exist. The flexibility route has the same shape as the large-girth proof's W > A step, and offers no new leverage on
its own. **Parked** (lemma kept).

**Next:** queue direction 3 (forced cycles). In a minimum counterexample every edge e not on a triangle lies on a
cycle C_e of length 2^k + 1 (contract e). C_e has no single switch of value −1, no pair summing to −1, and so on.
Plan: in the census graphs, using the relaxed setting where only 4 and 8 are forbidden, check whether the analogous
forced cycles of length 5 or 9 exist through every edge. Then look at which local configurations the "no −1
switch" rule rules out, and whether those configurations are forced by P2.3's density of short cycles.

## P2 iteration 8 (26 Dec 2026): forced cycles merge into flexibility; parts as a barrier for limit arguments

**Direction 3 reduces to the flexibility lemma.** A single switch of value −1 on a (2^k + 1)-cycle produces a
2^k-cycle, so "forced cycles have no −1 switch" is just power-freeness and carries no information by itself. The only
content is in combinations of switches, which the budget lemma (P2.6–P2.7) already captures. Merged; nothing new.

**New observation (proved, elementary): parts block every local or limit argument.** Call a *part* a power-free graph
with exactly two vertices of degree 2 and all others of degree 3. (Iterations 1–3 and 11 computed that no part has 24
or fewer vertices.)
1. A cubic counterexample gives a part: delete any edge.
2. A part P gives an infinite, amenable (linear growth), cubic, power-free graph: a two-way infinite chain of copies of
   P, each port joined to the next copy's port by a bridge. Every cycle lies inside one copy.
3. Finite chains of k copies are power-free subcubic graphs with 2 defects out of kp vertices, so the defect fraction
   tends to 0.

*Consequence:* any argument that only sees bounded neighbourhoods, Benjamini–Schramm limits, hyperfiniteness
(Theorem B) or a small fraction of low-degree vertices (like lemma R\*) cannot tell "a counterexample exists" from "a
part exists". Such arguments can at best prove the two-exception statement: every graph whose vertices all have degree
at least 3, except two of degree 2, has a power-of-two cycle. That is stronger than the conjecture. Iteration 7 showed
some smallest-side parts have no inner cut; R\* rules out parts of large girth; and no part exists on 24 or fewer
vertices.

**Where that leaves the queue.** Directions 1–3 are parked or merged. A proof needs either a global argument that uses
the absence of degree-2 vertices everywhere (which local tools ignore), or the two-exception statement. Next
iteration: test the two-exception statement on smaller exception counts by computing the smallest *one-defect*
power-free graphs (one vertex of degree 2, the rest cubic; erdos64 records at least 22 vertices for the {C4, C8} case).
Check whether power-free ones exist at 26 or 28 vertices with a SAT search. If one-defect graphs don't exist up to the
range where two-defect ones also don't, look for a structural reason linking them.

## P2 iteration 9 (26 Dec 2026): searching for parts at 26–28 vertices

**SAT search abandoned.** A naive CEGAR in pysat (exact degrees, static C4 clauses, lazy clauses for each found 8- or
16-cycle) did not finish even on 18 vertices in 10 minutes, so I stopped it. Without strong symmetry breaking, geng
stays far faster.

**Checked: no part comes from a census graph.** For every cubic {C4, C8}-free graph in erdos64's `data/markstrom`
(4 on 24 vertices, 23 on 26, 251 on 28), I deleted each edge in turn: 144, 897 and 10,542 graphs. I tested each with
`pf` for 8- and 16-cycles, and all of them still contain a 16-cycle. So in every census graph, no single edge meets
all the 16-cycles. (erdos64's finding that every edge lies on a 16-cycle is weaker.)

**Consequence (proved from the computation).** Let P be a part on 26 or 28 vertices with ports c, d. If P + cd has no
4- or 8-cycle, then P + cd is a cubic {C4, C8}-free graph on that many vertices, hence one of the census graphs. P
would then be a census graph minus an edge, which the check above rules out. So **every part on at most 28 vertices
has a port-to-port path of length 3 or 7.** Combined with iterations 1–3 and 11 (no part on 24 or fewer vertices),
parts are now very constrained up to 28 vertices.

**Next:** decide whether parts with a port-to-port path of length 3 can be enumerated cheaply. Such a path c-x-y-d
means P + cd has a 4-cycle through cd. Contracting or suppressing might map these to known census objects (erdos64's
one-defect and three-defect censuses, F48/F115/F187). If parts can be excluded through 28 vertices, record it.
Otherwise, return to theory: look for a global argument that uses the absence of degree-2 vertices, since iteration 8
showed local tools cannot.

## P2 iteration 10 (26 Dec 2026): looking for a global parity invariant

**Motivation (from P2.8):** a proof must use that no vertex has degree 2, everywhere, which local tools can't see.
Smith's and Thomason's lollipop parity is the classic tool of that kind: in a cubic graph, every edge lies on an even
number of Hamiltonian cycles, and the argument breaks at degree-2 vertices.

**Experiment (scratchpad `par.c`).** For every connected cubic graph on 12, 14 and 16 vertices (85, 509 and 4,060
graphs), I counted the cycles of each length ℓ through a fixed edge, mod 2. Then I computed the GF(2) rank of the
resulting parity vectors.
- Only length ℓ = n is always even, which is Smith's theorem. Every other length is odd for many graphs (for example,
  at n = 16, ℓ = 8 is odd in 1,350 of 4,060 graphs).
- The rank is n − 3 out of n − 2 possible lengths. So **the only GF(2)-linear parity relation among the cycle counts
  through an edge is Smith's.** No combination such as Σ_k c_{2^k}(e) has fixed parity.

**Verdict:** simple parity invariants are dead for this purpose. A Thomason-style argument for fixed length ℓ < n
fails because a path of length ℓ can be extended to a new vertex, which breaks the lollipop pairing. The pairing needs
maximal paths, so it only reaches Hamiltonian length. The one consequence: a cubic counterexample on n = 2^k vertices
is non-Hamiltonian (trivial).

**Queue status:**
- Directions 1–3 are parked or merged.
- Parts direction: parts on at most 28 vertices need a port path of length 3 or 7.
- Parity: dead.

Next iteration: return to the parts direction with a cheaper restricted search. Parts of girth at least 5
(triangle-free, `geng -t`) on 26 vertices, run in slices in the background. This is the case not covered by the
census, since adding cd can only create a 4- or 8-cycle. If a part exists there, local methods are provably
insufficient. If none exists, it adds evidence for the two-exception statement.
- Launched (26 Dec, background, nice 19): geng `-c -tf -d2 -D3 26 38:38` in 512 slices through `pf`, writing to
  scratchpad `eg/p26g5/`. A 1/4096 slice took 100 s, so the estimate is about 14 hours on 8 cores. Theory iterations
  continue meanwhile.

## P2 iteration 11 (26 Dec 2026): one exceptional vertex is free; two are not

**Proved (elementary): the conjecture is equivalent to its one-exception version.** The one-exception version says:
every graph in which all vertices have degree at least 3, except possibly one of degree 2, has a power-of-two
cycle. It clearly implies the conjecture. Conversely, if H were a power-free graph with one degree-2 vertex r, two
copies of H joined by the bridge r r′ would be power-free with minimum degree 3, since every cycle stays inside one
copy. So a minimal-counterexample induction may always carry one degree-2 root for free, as Chen–Saito do for cycles
of length 0 mod 3, where one exceptional vertex is also allowed. Two exceptions (parts, P2.8) are a genuinely stronger
statement.

**Rooted reductions tried (all checked; none closes).** Let (G, r) be a minimal one-exception counterexample.
- If deg r = 2 with neighbours a, b: suppressing r gives a smaller cubic graph. Its forced power cycle uses ab, so G
  has a cycle through r of length 2^k + 1.
- Deleting r creates two exceptions, which is not allowed.
- Contracting an edge away from r gives a smaller graph with one exception, forcing a (2^k + 1)-cycle through that
  edge.
- All of these are the same off-by-one forced cycles. Rooting adds nothing until a reduction keeps exactly one
  exception *and* preserves cycle lengths exactly. Moving the root along an edge would do that, but every way of
  moving it found so far changes some lengths by one.

**Next:** read how Chen–Saito (cycles of length 0 mod 3, one exception allowed) and Gao–Huo–Liu–Ma handle this kind of
induction, and test whether their root-moving reductions preserve lengths exactly. If one does, adapt it to powers of
two.

## P2 iteration 12 (26 Dec 2026): why Chen–Saito-type inductions can't be ported

I read how the cycle-length inductions work: Gao–Huo–Liu–Ma (arXiv:1904.08126) and Bai–Grzesik–Li–Prorok
(arXiv:2511.03085). The Chen–Saito paper itself was not reachable, so this is via the papers that restate the method.
- *Inductive object:* a rooted graph (G, x, y) with G + xy 2-connected and minimum degree at least k + 1 away from the
  roots (optionally one more exceptional vertex). It yields k *admissible* x–y paths, whose lengths form an arithmetic
  progression with difference 1 or 2.
- *Reductions:* delete xy; split at cut vertices into blocks; contract N[x] or similar sets and lift paths back by
  concatenating a fixed path. All of these shift lengths by bounded additive amounts.
- *Key algebra:* if A and B are progressions with difference 1 or 2, then A + B is one too, with |A + B| ≥
  |A| + |B| − 1.
- *Residues mod k* enter only at the end: k consecutive lengths cover every residue class.

**Why it doesn't port (checked).** Every step is shift-invariant: "contains k consecutive lengths" survives adding a
constant, and that is why contraction and lifting are harmless there. "Contains a power of two" is not
shift-invariant. It needs a progression whose length is comparable to its first term (W > A in the large-girth
proof). With minimum degree 3 the method gives only k = 2 admissible paths, a bounded number, independent of path
length. Lengthening it to about the path length is exactly the open problem (cf. the flexibility lemma, P2.6). Dead
for this purpose.

**Note on the parts barrier (P2.8).** That barrier blocks arguments that use only local structure. It does not block
minimal-counterexample reductions, which use global minimality (the smaller graph is a whole graph with minimum
degree 3). erdos64's replacement rules are of that kind. Their known obstacle (status doc, section 4) is that a
replacement forces only a path of length about 2^k outside the piece, with no bound on k.

**Next:** the most concrete remaining lead is outside. The status doc records that Guillem Duran-Ballester claims a
full proof, with 135 of 180 nodes in Lean. Locate it, identify the 45 unformalized nodes, and check the crucial ones
adversarially. That is a concrete verification task with a decisive answer either way.

## P2 iteration 13 (26 Dec 2026): the Duran Ballester "structural exhaustion" proof has a broken entropy step

**Source.** Zenodo record 22019344: G. Duran Ballester, *A Structural Exhaustion Proof of the Erdős–Gyárfás
Conjecture on Power-of-Two Cycles*, v1, 20 Aug 2026. It is a working paper with 917 kB of LaTeX, a 1.9 MB PDF and 413
labelled results. **Correction to the status doc:** neither the record nor the source mentions a Lean formalization.
The "135/180 Lean nodes" claim does not belong to this paper. The paper's own dependency diagram has 150+ nodes, and
it is verified by hand plus finite enumeration.

**Architecture.**
- Take a minimal counterexample G.
- Rephrase the target as edge-rooted Mersenne returns (2^k − 1).
- Black-box the HSS P13-free theorem, so G has induced P13s.
- Take a maximal packing of P13 "windows" and a remainder R.
- Run an obstruction-rank / net-charge case split.
- Close the high-density branch by an **entropy count** (Prop. `prop:entropy-high-theta`, line ~9537 of the .tex).
- Close the rank-drop branch by routing to proper supports or "global response data" (Lemma `lem:full-rank`, line
  8976).

**The flaw (checked against the source text).** The high-θ branch ends with this argument: window, remainder and
forced-obstruction bits form "one independently target-testable coordinate family", so the number of realized
target-complete states exceeds the number of labelled skeletons, 1.5 n log₂ n + o(n log n) bits. This contradicts
Lemmas `lem:independent-target-entropy` and `lem:skeleton-dominates`.
- *What the definition says* (`def:target-rank`, line 6004): "independently target-testable" means that for every
  subset J there is *a* target-complete state of the boundaried piece in which exactly the coordinates in J obstruct.
  Those 2^k states are hypothetical variants of the piece.
- *The fixed graph G realizes exactly one of them.*
- *What the lemma's proof would need:* each of the 2^k states realized by a distinct labelled graph in G_{n,m}, with
  the same n and m and the map injective. Nothing establishes that the variants have n vertices and m edges, or that
  they exist as graphs at all.
- *If the class is allowed to vary,* |𝒢| is infinite and the bound is vacuous.

So the pigeonhole compares the size of a space of possible configurations with the number of graphs, which says
nothing about a single counterexample. Counting arguments of this shape can at most bound how many counterexamples
exist; they cannot rule one out. There is a second, independent problem. `lem:full-rank` is stated with a bare
o(W₂(R)) and proved by contradiction against "r_Ω < W₂ − o(W₂)", which is not a well-defined negation. Its global case
defers to "exact non-identifying global response data", with no quantitative content.

**Verdict:** the claimed proof is not valid as written. The load-bearing entropy step is a category error between
possible and realized states. Independent sanity check: Zenodo 25365870 (later, computer-assisted through order 60)
and other public formalizations still list the conjecture as open. Not worth further reading. Any salvage would need
a genuinely new mechanism in place of the entropy cap, and that is the original problem.

**Next direction.** The Mersenne edge-rooted reformulation suggests a concrete small experiment. For census cubic
graphs, compute the set of return lengths R_e for each oriented edge and look for a forced structure: is some return
always within a bounded factor of a Mersenne number? This tests whether the "window" viewpoint helps the ratio-gap
spectrum that P2.4 needs.

## P2 iteration 14 (26 Dec 2026): new direction, Hamiltonian cubic graphs as chord diagrams

**Setup.** A Hamiltonian cubic graph is a cycle H = 0..n−1 plus a perfect matching of chords. A *K-chord power
cycle* is a cycle with power-of-two length that uses at most K chords. Question: is there a K for which every such
graph with n not a power of two has a K-chord power cycle? A yes would prove the conjecture for all Hamiltonian cubic
graphs, which I believe is open.

**Tool.** `eg/ham/ck.c` is a backtracking search over matchings. Pruning is sound because cycles of a partial chord
set persist when chords are added: they lie on H-arcs that are only subdivided. It enumerates cycles through each new
chord in the contracted endpoint graph.
- *Checks:* with K = 99 (all cycles) it finds no graph for n = 10–22, matching the known verification. For a K = 3
  solution at n = 20, an independent Python brute force confirms the cheapest power cycle uses exactly 4 chords.

**Results** (0 = exhaustive search found none, 1 = found one):

| K | n with result 0 (exhaustive) | n with result 1 |
|---|---|---|
| 1 | none | all n tried, up to 100 |
| 2 | none | all n tried, up to 100 |
| 3 | 22, 26, 30, 34, 38 | 20, 24, 28, 36, 40, 42, 44, 46, 48 |
| 4 | **every n tried: 22, 24, 26, 28, 30, 34, 36** | none |

So every Hamiltonian cubic graph on 22–36 vertices has a power cycle using at most 4 chords. K = 4 is running for
n = 38–100.

**Heuristic.**
- *For K bounded failing at large n:* local chord patterns plus a free choice of n.
- *Against it:* each position carries about c^K local ≤K-chord cycles, and each hits a power with probability about
  1/length. Random constructions therefore hit linearly many powers. Avoiding them needs global arithmetic structure,
  and length mod 4 is not linear on the cycle space, so parity tricks don't give it.

The large-n K = 4 runs decide which way this goes.

**Update (26 Dec 2026).**
- K = 4 is exhaustive with result 0 for n = 38, 40, 42 as well, so every n from 22 to 42 that isn't a power of two has
  a ≤4-chord power cycle.
- At your request, the remaining runs moved to your Claude cloud session "AI scientist agent platform design", and the
  local copies were stopped:
  - K = 4 for n = 44–100 and K = 3 for n = 50;
  - the 26-vertex girth-5 parts search, slices 8 and 10–511. Slices 0–7 and 9 were done locally and were empty.
- Results come back by message from that session.

## P2 iteration 15 (26 Dec 2026): why K = 3 is satisfiable (parity), and the even-span subclass

- **Cloud:** K = 4 at n = 44 gives result 0 (exhaustive, 17.1M nodes). So every n from 22 to 44 has a ≤4-chord power
  cycle.
- **Annealing doesn't work** (`an.c`). It cannot even find the K = 3 solutions at n = 40 that DFS finds: its best cost
  is 9 bad chords. The solutions are rare and structured, so random local search is useless here.
- **Structure of the K = 3 solutions (observed, then proved).** Every one found (n = 24, 28, 36, 40) has *all chord
  spans even*.
  - *Lemma (trivial, checked):* if every chord has even span, then along H the position parity flips on H-edges and
    is preserved by chords. So every cycle has length ≡ (number of chords) mod 2. Cycles with 1 or 3 chords are odd,
    and power cycles must use 2 or 4 chords (or 0, which is H itself).
  - *So:* even-span diagrams reduce K = 3 to K = 2, and K = 2 is easy. That is exactly why K = 3 avoiders exist.
- **Even-span subclass, K = 4** (`cke.c`, exhaustive): result 0 for every n tried: 22, 26, 30, 34, 38, 42, 44, 46, 50,
  54, 58. Node counts grow about 3× per +4 in n.
  - Within this class the claim is only about cycles with exactly 2 or 4 chords. That is a cleaner target for a
    proof: a statement about pairs of chord pairs.
  - n = 62–74 is sent to the cloud session.
- **Note:** from now on searches run in the user's cloud session, not locally.

## P2 iteration 16 (25 Dec 2026 UTC, cloud session): all-cycle Hamiltonian check, and a vertex-rooted variant

The loop now runs in the cloud session (4 cores). The Mac scratchpad is not reachable. Tools added: `research/erdos64/tools/ham.c`
and `pv.c`.

**All-cycle Hamiltonian search (`ham.c`, independent of ck.c).** It uses no chord limit and forbids every cycle of length 4, 8, 16 or 32
through each new chord, found by exact path DFS. That covers every power of two for n < 64.
- No power-free Hamiltonian cubic graph exists for any even n from 10 to 56. This is exhaustive.
- Sanity check: with only {4, 8} forbidden it finds solutions at n = 28 (10 of them) and n = 30 (275).
- Tree sizes: 7.4k (n = 40), 96k (48), 0.44M (50), 1.18M (52), 1.50M (54), 1.67M (56). The maximum depth is 7–12 chords, growing slowly.
- This only overlaps the known order-60 census. It is no new theorem, but it cross-checks ck.c.

**Vertex-rooted strengthening (`pv.c` over geng).** Question: does every vertex lie on a power cycle?
- *All connected cubic graphs, n ≤ 20:* no. There are many exceptions, with up to 6 bad vertices. Almost all have connectivity 1 or 2.
- *3-connected cubic graphs, n ≤ 20:* exactly one exception, at n = 14 (`M?AAD?WoQcE_J?Ag?`). It has three triangles and one bad
  vertex. None for n = 16, 18 or 20. The triangle-free check at n = 22 is running.
- *Edge version:* false even in 3-connected triangle-free graphs (one example at n = 16).
- *Status:* candidate statement V is "every 3-connected cubic graph other than that one has a power cycle through every vertex".
  I see no way to use it. Contracting a side of a 3-edge cut shifts lengths through the contracted vertex, which is the same obstruction
  as P2.11 and P2.12. Parked.

**Searches handed over (cloud):**
- A, K = 4: n = 44 gives result 0 (17.1M nodes). n = 46–100 and the n = 50 K = 3 run were restarted after a worker restart.
- C, even span, K = 4: n = 62, 66, 70, 74 are running.
- B, 26-vertex girth-5 parts: queued behind A and C. That is about 400 core-hours, so it will not finish soon on 4 cores.

**Next:** a written proof attempt for the even-span K = 4 statement (cycles with 2 or 4 chords only).

## P2 iteration 17 (25 Dec 2026 UTC): two exact facts about chord diagrams, and why windows cannot work

**Gap lemma (proved; checked on 99,115 random cases with `gap.py`, 0 failures).** Take consecutive vertices i, i+1 whose chords are
not each other. Let g be the length of the H-arc between p(i) and p(i+1) that avoids i and i+1. Then i, i+1, p(i+1), that arc, p(i)
is a 2-chord cycle of length g + 3. This holds whether the two chords cross or nest. So a power-free diagram needs
g ∉ {1, 5, 13, 29, 61, …} = {2^k − 3} for every consecutive pair. In the even-span class g is always odd, so the condition is a real
restriction.

**Alternating 2-factors (proved).** H has two perfect matchings H₁ and H₂ (n is even). M ∪ H₁ and M ∪ H₂ are 2-factors made of
alternating cycles, and a cycle with k chords there has length 2k. The K = 4 condition therefore forces every cycle of both
2-factors to have length 6 or at least 10, never 4 or 8. Unit-step zigzags are words in σ± = p∘(±1), and power cycles among them are
words of length 2, 4, 8, … closing up. This is satisfiable on its own: take M ∪ H₁ to be all 6-cycles.

**Why a bounded-window proof is impossible here (argument).** Every cycle that uses only the chords at a window of w consecutive
vertices has length a + Σ±x, a linear form in the free image positions x and in n. Powers of two have density 0. Choosing the images
far apart, with gaps that avoid the finitely many affine conditions, satisfies all window constraints, and choosing n generically
handles the cycles that wrap around. So any proof of the even-span K = 4 statement must use the involution globally: the images'
own chords, p(p(i)) = i. This agrees with the growth of the search tree (about 3× per +4 in n) and with the 3-chord finding.

**Searches:** A (K = 4, n = 46–100) and C (even span, n = 62–74) are still running. No new results.

**Next:** find which structured subfamily of 2- and 4-chord cycles already forces a power cycle at moderate n. Candidates are
(a) consecutive-gap cycles only, (b) plus alternating cycles, (c) plus cycles with at most one long H-segment. Do this by restricting
`cke.c`'s cycle test. If a small family works for n ≤ 50, that family is the proof target.

## P2 iteration 18 (25 Dec 2026 UTC): the even-span results at n ≡ 2 (mod 4) were vacuous, and K = 4 fails at n = 56

**Correction to P2.15 (proved, trivial).** An even-span chord joins two vertices of the same parity. A perfect matching of even-span
chords therefore pairs up the n/2 even vertices among themselves, which needs n/2 to be even. **For n ≡ 2 (mod 4), no even-span
diagram exists.** Every even-span result 0 at n = 22, 26, 30, 34, 38, 42, 46, 50, 54, 58 (P2.15) is vacuous, and so are the cloud's
Search C results at n = 62 (34.4M nodes) and n = 66 (20.8M nodes). The pruning never detects the parity obstruction, so it only
burns nodes. In P2.15's list, n = 44 is the only informative value. Search C was restarted on n = 48, 52, 56, 60.

**Search C, even span, K = 4 (cke.c, exhaustive):**

| n | result | nodes |
|---|---|---|
| 48 | 0 | 0.50M |
| 52 | 0 | 1.72M |
| 56 | **1** | 1.30M |
| 60 | 0 | 21.7M |

**Counterexample to "≤4 chords suffice" (verified twice).** Periodic even-span diagrams p(i) = i + t[i mod 8]:
- n = 56: t = (2, 4, 54, 4, 50, 52, 6, 52).
- n = 88, 96, …, 160 (every n ≡ 0 mod 8 from 88 to 160 searched): t = (2, 4, n−2, 4, n−6, n−4, 6, n−4).
- They have **no power-of-two cycle using at most 5 chords**. This was found by `circ4.c` (ck.c's cycle test) and confirmed
  independently by `kverify.py`, which enumerates every cycle of H + S for every set S of up to 5 chords (n = 56).
- They do have a 16-cycle (`fullcyc.c`), so they are not counterexamples to the conjecture.
- **So the K = 4 Hamiltonian statement is false**, and the "current lead" in its K = 4 form is dead. It held for n ≤ 52 only because
  the small cases are too cramped.

**2-chord cycles alone (`two.c`, `two2.c`; cycle-length formula checked against brute force, 4,000 cases).** In the even-span class
they never suffice: periodic diagrams with no power-of-two 2-chord cycle exist for every n ≡ 0 (mod 4) from 24 to 160 (`circ.c`,
period 4 or 8; checked with `vcheck.py`). The two exhaustive searches agreeing on result 0 for n = 22–42 were again the vacuous
n ≡ 2 (mod 4) cases.

**K = 6:** no periodic even-span diagram with period ≤ 10 and n ≤ 200 avoids power cycles with at most 6 chords (`circ4.c`, K = 6).
The all-span search at K = 4 (period ≤ 8, n ≤ 160) finds only the family above.

**Other searches:**
- Search B: slice 8 is done and empty (0 lines).
- Search A (K = 4, n = 46, 48, 50) is still running. It should now be expected to find solutions at some n.

**What this means for the direction.** The bounded-K Hamiltonian approach survives only if some fixed K (6? 8?) works for all n.
Each step up in K so far has been beaten by a construction at larger n: K = 2 at small n, K = 3 at n = 20, K = 4 at n = 56. The
honest expectation is that every fixed K fails eventually, by the window argument of P2.17 applied to longer windows.
**Next:** a non-periodic and larger-period search for K = 6 avoiders (period 12–16, n up to 300). If they exist, record the bounded-K
direction as dead and move to the next gap in the status doc.

## P2 iteration 19 (26 Dec 2026 UTC): bounded-span Hamiltonian cubic graphs, a computer-assisted theorem

**Corrections to P2.18.**
- The period-8 family does *not* work for every n ≡ 0 (mod 8) from 88 to 160. It fails at n = 136 and 144 (and n = 128 was not
  usefully tested). It works at n = 56, 88, 96, 104, 112, 120, 152, 160. Reason: spans are at most 6, so a wrapping cycle with at most 4
  chords has length in [n − 20, n], and the family fails when that range contains a power of two. Local cycles do not depend on n,
  so the family still works for infinitely many n, and "at most 4 chords suffice" fails infinitely often.
- The independent check with at most 5 chords was run at n = 56 only. For larger n, "at most 5" follows from "at most 4" by parity
  (even spans make cycles with an odd number of chords odd).
- "Every fixed K fails eventually" and P2.17's window barrier are heuristics, not proofs.
- `ham.c` had 64-entry arrays, so it was invalid for n > 64. No logged result used n > 56. Fixed.

**Setup.** H = Hamiltonian cycle 0..n−1 and one chord per vertex. The span of a chord is the shorter distance along H.

**Theorem 19 (computer-assisted).** Every Hamiltonian cubic graph that has a Hamiltonian cycle with all chord spans at most 12 has a
cycle of length 4, 8, 16, 32 or 64. For n ≥ 71 it has one of length 4, 8 or 16.

*Method.*
1. *Line search* (`line.c`). Take arbitrary, not necessarily periodic, chords of span at most T on the infinite line. Branch on an
   unmatched vertex near 0, and discard a chord when it closes a cycle of length 4, 8 or 16. Cycles persist when chords are added, so
   pruning is sound. The tree closes with no survivor, using only matched positions in [−reach, reach].
2. *Transfer to rings.* A rejected chord may end up to T beyond the reach, so all cycles used lie in a stretch shorter than
   2·reach + T + 1. For larger n this embeds in the ring, and the same tree applies. For T = 12 the reach is 29, giving n ≥ 71.
3. *Small rings* (`ring.c`): exhaustive for every even n ≤ 74 at span at most 12; no survivor.

| T | lengths forbidden | result | nodes | reach |
|---|---|---|---|---|
| 8 | 4, 8, 16 | closed | 388 | 18 |
| 10 | 4, 8, 16 | closed | 4,252 | 25 |
| 12 | 4, 8, 16 | closed | 20,852 | 29 |
| 14 | 4, 8, 16 | closed | 110,612 | 35 |
| 15 | 4, 8, 16, 32 | closed | 101,569 | 35 |
| 17 | 4, 8, 16, 32 | closed | 535,263 | 45 |

*Verification status.* `line_verify.py` is an independent program (other language, other branching order, no distance pruning). It
closes for T = 6, 8, 9, 10, 11. **T = 12 is still being verified; T = 13–17 rest on `line.c` alone.** Control: with only {4, 8}
forbidden both programs find survivors.

**Periodic strips** (`strip.c`, span at most 30): none with period 4–12 avoids {4, 8, 16}. At period 14 and 16 there are 196 and 736
that do, and none of those avoids 32 as well. So the power needed grows with the span, and no single finite set of lengths can be
expected to work for all T.

**What this does and does not give.** It settles "Hamiltonian with span at most T" for each small T, one T at a time, with cost growing
about 2–2.5× per step in T. It is not a uniform proof, and it says nothing about non-Hamiltonian or high-span graphs. I have not
checked the literature for it.

**Searches.** Search C finished (n = 48, 52, 60 give 0; n = 56 gives 1). Search A was stopped: it tested the K = 4 claim, now known to be
false. The period-12, K = 6 search was stopped with no output. The n = 22 vertex check died unfinished.

**Next:** a uniform argument for bounded span. In a long strip some local pattern repeats, so cycles through m repeated cells have
lengths b + mℓ for all m. Such a progression contains a power of two exactly when 2^j ≡ b (mod ℓ) for some large j. Two disjoint rails give
one ℓ, and 3-connectivity gives several. Question: can every achievable (b, ℓ) avoid powers at once?

## P2 iteration 20 (26 Dec 2026 UTC): Theorem 19 confirmed; all spans at once, up to pinches (conditional on RAILS)

**Theorem 19 verified.** `line_verify.c` (a C port of the independent checker; same node counts as the Python at T = 10, 11) closes at
T = 12 (3.2M nodes, extent [−25, 25]) and T = 13 (12.4M nodes, extent [−26, 27]). So the line step no longer rests on one program for
T ≤ 13. The small rings (n ≤ 74, T = 12) still rest on `ring.c` alone, though n ≤ 60 is also covered by the outside census.

**Lemma 20a (proved; checked on 400 random rings with `sep.py`).** Take a ring with all spans at most T < n/2. The *chord cycle* of a chord
is the chord plus the H-arc it spans, of length at most T + 1. Suppose no even subgraph in the span of the chord cycles contains e and
misses f. Then one of these holds:
1. e is an H-edge crossed by no chord;
2. {e, f} is an H-edge and the only chord crossing it;
3. e and f are H-edges crossed by exactly the same nonempty set of chords.

*Proof.* Unless e lies in no chord cycle (case 1), non-separation means that e and f lie in exactly the same chord cycles: a chord cycle
through e alone separates them, and one through f alone separates them after adding one through e. Two different chords are told apart by
their own cycles. If e is a chord, its own cycle is the only one containing it, so f is crossed by e alone (case 2), and symmetrically
when f is the chord. Otherwise both are H-edges with the same crossing set (case 3). ∎

In case 3, the interval J between e and f is closed under the chords, since a chord leaving J would cross exactly one of e, f. So J is a
power-free piece with two degree-2 vertices, a *part*. Every common crossing chord jumps over J, so |J| ≤ T − 1. No part has 24 or fewer
vertices (earlier exhaustive search, not re-run here), so case 3 needs T ≥ 27.

**Proposition 20 (conditional on RAILS.md, which is unrefereed).** For every T there are M(T) and N(T) such that, in every power-free
ring with spans at most T and n ≥ N(T), each stretch of M(T) consecutive vertices contains or lies near an H-edge crossed by at most one
chord, or a part of at most T − 1 vertices.

*Proof.* Separation in Lemma 20a uses an even subgraph with at most 2(T + 1) edges, which contains a cycle through e missing f of at most
that length. So where none of the three cases occurs, every edge is separated at length L = 2(T + 1). For n large compared with T·M, a
geodesic across the stretch stays in it and has at least about M/T edges. The local form of RAILS bounds the length of such a geodesic in
a power-free graph by a function of L. ∎

I re-read RAILS Sections 1–4 for this and found no gap, but that is a reading, not a formal check.

**Consequence.** For every fixed T at once, a large ring with no part, in which every H-edge is crossed by at least 2 chords, has a
power-of-two cycle. Unlike Theorem 19 this is uniform in T, but N(T) is not computed.

**What remains for bounded span:** *pinches* (H-edges crossed by at most one chord), and parts when T ≥ 27. At a pinch only two disjoint
paths get through, so the RAILS trick of changing which of three rails is omitted is unavailable, and the lengths through a block could
all agree modulo some q ≥ 3. This is the parts barrier (P2.8) again, now in a concrete one-dimensional form.

**Next:** classify the blocks between consecutive pinches. For each small block, compute the set of total lengths of two disjoint paths
through it and the gcd of the differences. If every power-free block has gcd 1 or 2, the RAILS closing argument goes through and bounded
span is finished apart from parts.

**Scheduling.** `send_later` cannot wake this session (it is limited to the owner's trusted devices), so the loop uses an in-container
timer, which a container restart destroys.

## P2 iteration 21 (26 Dec 2026 UTC): pinches reduce to one clean statement about cycles through two edges

**Setup.** Assume the ring is 3-edge-connected. Then no proper interval is closed under the chords, and at most one H-edge is crossed by no
chord. A *block* is the interval between two consecutive pinches (H-edges crossed by exactly one chord). Joining its two left terminals by
an edge L and its two right terminals by an edge R gives a cubic multigraph G′. Two disjoint paths through the block are exactly a cycle of
G′ through both L and R. A cap is a cycle through just one of them.

**G′ is 3-edge-connected (proved).** H restricted to the block is a Hamiltonian path, so any edge cut contains a path edge. A 2-edge cut
is then either a path edge with one chord (a pinch inside the block, excluded) or two path edges with the same crossings (a closed
interval, excluded).

**Statement G (open; verified for n ≤ 14).** *Let G be a simple 3-connected cubic graph and L ≠ R edges. Unless G = K₄ and L, R are
opposite, the lengths of the cycles through both L and R are not all equal, and the gcd of their differences is 1 or 2.*
- `lemW.py`: true for all 3-connected cubic graphs on 4–14 vertices (419 graphs, 82,152 pairs). The only exceptions are the 3 opposite
  pairs of K₄.
- Blocks directly (`block.cpp`): every power-free block with 4–18 vertices has gcd exactly 1 (440 blocks). The data for k ≤ 14 were
  confirmed by an independent networkx check. Without the power-free condition (`blockall.cpp`, k ≤ 12) the only exceptions are blocks
  containing a closed interval, and the K₄ block, which has a 4-cycle.

**Proposition 21 (conditional on RAILS.md and on Statement G).** For every T there is N(T) such that every 3-edge-connected cubic graph on
n ≥ N(T) vertices having a Hamiltonian cycle with all chord spans at most T has a power-of-two cycle.

*Proof.* Suppose such a graph is power-free. By Proposition 20 every stretch of M(T) vertices has a pinch nearby, since closed intervals are
excluded. So away from the at most one uncrossed edge there is an arbitrarily long run of consecutive blocks of bounded size. Consecutive
blocks are joined by two edges, one H-edge and one chord.
- *Rungs.* A 2-vertex block is a single edge with one routing. Two consecutive rungs form a 4-cycle, so at least every second block is
  not a rung.
- *Other blocks.* The K₄ block contains a 4-cycle, so it does not occur. By Statement G every other block has routing lengths whose
  differences have gcd 1 or 2. (G′ is simple for k ≥ 4, because a 3-edge-connected cubic multigraph with a double edge has 2 vertices.)
- *Closing.* For u < v, a right cap in block u, routings through the blocks between, and a left cap in block v form one simple cycle.
  Its length is c_u + c_v + Σ(a_i + 2) + 2 with all terms bounded. This is the situation of RAILS Section 4: a positive proportion of
  steps share an increment set containing 0 with gcd 1 or 2, so all large even increments up to a fixed fraction of the length occur,
  and one of three suitably spaced caps gives a power of two. ∎

*Adversarial check.* RAILS Section 4 uses the caps at each index in either role. Here a block has separate left and right caps, so the
parity choice has to be redone. With b_j the minimum total up to block j, the length parity is r_u + l_v + b_v − b_u. If r and l differ in
parity, "two of three caps agree" does not follow directly. **Repair:** inside a run, some block type (a finite list) recurs with positive
density. Using only blocks of that type as caps makes r + l a fixed parity ε, and one needs b_v − b_u ≡ ε. If a gcd-1 block lies between
them, the routing parity can be flipped and there is no constraint. All blocks found so far have gcd 1, but Statement G also allows gcd 2.
**So the closing step is proved when gcd-1 blocks recur, and has an open parity case when all blocks in the run have gcd 2.**

**Refuted: two weighted forms.** To handle closed intervals one would like the same with arbitrary edge weights mod q. (1) "Weightings
constant on cycles through L and R come only from the ends of L and R": false, since 3-edge cuts separating L from R are also invisible.
(2) "They come only from 3-edge cuts": also false, already on 6 and 8 vertices. So closed intervals (parts) are not handled.

**Open, in order:** (a) prove Statement G; (b) the all-gcd-2 parity case; (c) parts, i.e. 2-edge cuts; (d) unbounded spans and
non-Hamiltonian graphs, which is where the full conjecture still lives.

## P2 iteration 22 (26 Dec 2026 UTC): Statement G, odd moduli eliminated when a good disjoint cycle exists

**Stronger form (verified, n ≤ 12).** For every 3-connected cubic graph and every pair L ≠ R except opposite edges of K₄, two cycles
through both edges have lengths differing by exactly 1 or 2 (`oneD.py`, 10,539 of the 10,542 pairs).

**Rerouting (proved).** Suppose all cycles through L and R have the same length mod q, q ≥ 3. Let D be a cycle avoiding L and R, and let a
cycle C through L and R meet D in exactly one path, of s ≥ 1 edges. Going the other way round D gives another such cycle, so 2s ≡ |D| (mod q).

**Setting.** *Good configuration:* D = v₀…v_{m−1} is an induced cycle and B = G − V(D) is 2-connected and contains L and R. Then each v_i
has one neighbour w_i in B, and the w_i are distinct: a vertex with two neighbours on D would have degree 1 in B. Call {i, j} *feasible* if
B has a w_i–w_j path through L and R. By rerouting, a feasible pair i < j satisfies 2(j − i) ≡ m (mod q).

**Lemma 22a (structure).** The infeasible pairs form disjoint groups, each a complete bipartite graph K(P, Q) or a clique. If there is
just one group, it is not a clique.

*Proof (written argument, not formalized).* {i, j} is feasible iff B + w_iw_j has a cycle through L, R and the new edge e. Split along
2-edge cuts into 3-connected cubic pieces and cycles (necklaces), with virtual edges. In a 3-connected cubic graph three edges lie on a
common cycle unless they form a 3-edge cut (Lovász for independent edges; if two of them meet at v, delete the third edge at v and use
2-connectivity). Follow the pieces of B between L and R.
- In a necklace piece where L and R lie in different places, w_i and w_j on opposite sides are infeasible and on the same side feasible.
  This gives K(P, Q).
- In a 3-connected or 3-parallel-edge piece whose virtual edges towards L and R form a 3-edge cut with a third virtual edge e*, all w's
  behind e* are pairwise infeasible. There is at most one such e* per piece, because two would give a 2-edge cut. This gives a clique.
- A w that belongs to the group of one piece lies towards L or towards R as seen from any other piece, so different groups are mutually feasible.
- If all w's formed one clique, they would all lie behind one 2-edge cut of B, and G itself would have a 2-edge cut. ∎

*Check:* `structv.py` finds no violation in all 28,571 good configurations with n ≤ 12, or n = 14 without 4-cycles. My first version left out the
clique groups and was refuted by `colour.py`.

**Proposition 22 (proved, given Lemma 22a).** If G has a good configuration with m ≠ 4, no odd q ≥ 3 divides all length differences.

*Proof.* Let q be odd. If j and j′ are both feasible with i, then j ≡ j′ up to the relation 2(j − j′) ≡ 0, so j ≡ j′ (mod q).
- *At least three groups:* any two indices have a common feasible partner or a chain of them, so all positions agree mod q. This contradicts
  positions 0 and 1.
- *Two groups:* each group lies in one residue class, but positions 0, 1, 2 have three different residues.
- *One group K(P, Q):* pairs inside P, and inside Q, are feasible. Three indices i < j < k on one side give m ≡ 2(k − i) ≡ 2m, so q | m and
  the side lies in one residue class. If m ≥ 5, some side has at least 3 elements, so q | m, and the other side covers all q − 1 ≥ 2 other
  residues with at least 2m/3 > 2 elements. It then also lies in one class, a contradiction. If m = 3, two indices on one side give
  2 ≡ 3 or 4 ≡ 3 (mod q), a contradiction. ∎

*Check:* `structv.py` also enumerates every grouping for m = 3, 5–10 and q = 3, 4, 5, 7, 9, 11, 13. No odd q survives.

**q = 4.** The same enumeration leaves only the alternating patterns: m ≡ 0 (mod 4) with P = even and Q = odd positions, and
m ≡ 2 (mod 4) with two cliques, even and odd. The first needs m ≥ 12 in a power-free graph.

**What is still missing for Statement G:**
1. *Existence.* Some pairs have no cycle through L and R disjoint from another cycle at all: 253 of 7,560 pairs at n = 14 without
   4-cycles (66 of 315 at n = 10, 119 of 1,224 at n = 12). Taking a largest 2-connected B with a cycle outside need not
   leave just a cycle: the rest can be three paths with common ends, each attached to B once.
2. *The alternating patterns at q = 4.*

So Statement G, and with it Proposition 21, is **not proved**.

**Next:** run the same counting with the leftover piece from item 1 in place of D, then treat graphs with no disjoint pair directly.

## P2 iteration 23 (26 Dec 2026 UTC): when a good configuration exists, and the pairs where none can

**Leftover-piece lemma (computer-checked for pieces of up to 11 vertices; general proof open).** Let B be a maximal 2-connected subgraph
of G whose complement K = G − V(B) still contains a cycle. If K had a path P between two attachment vertices (vertices with a neighbour in B)
such that K − P still contains a cycle, then B + P would be a larger such subgraph. So K is *stuck*.
- `left1.py` enumerates every connected K of maximum degree ≤ 3 with K + (one vertex joined by 3 − deg edges) 3-edge-connected.
- The stuck K that contain a cycle are exactly: a cycle, K₂,₃, and K₂,₃ with a pendant edge at each of its three middle vertices (8 vertices).
- Its other stuck outputs are trees, irrelevant because the setup requires a cycle. My first run gave degree-1 vertices too little weight;
  this was fixed.
- Both K₂,₃ cases contain a 4-cycle. **So in a power-free G the leftover piece is an induced cycle D, and B = G − V(D) is 2-connected.**
  That is exactly a good configuration.
- *Gaps:* (i) the ear B + P needs the B-neighbours of P's ends to be distinct; the enumeration ignores the coinciding case. (ii) The
  enumeration stops at |K| = 11; a proof for all sizes is needed.

**Where this applies.** If some cycle through L and R is disjoint from another cycle, start B as that cycle and grow it. With gaps (i) and
(ii) closed, a good configuration with L, R ∈ B follows, and Proposition 22 kills every odd q.

**Where it cannot apply.** If no cycle through L and R is disjoint from another cycle, every 2-connected B containing L and R contains such a
cycle (Menger), so its complement is a forest. Then no good configuration exists. This happens for 66, 119, 253 pairs at n = 10, 12, 14
(without 4-cycles).

**Peripheral cycles (`periph.py`).** A peripheral cycle is induced with connected complement. Tutte: every edge of a 3-connected graph lies
on two of them. Rerouting through a peripheral D works whenever a cycle through L and R meets D in a single path, even if D touches L or R.
- *Without 4-cycles,* every pair L, R for n = 10, 12, 14 (9,099 pairs) has a peripheral D giving gcd 1 or 2. That kills every q ≥ 3 at once,
  including q = 4, and includes the pairs above that have no good configuration.
- *With 4-cycles allowed,* a few pairs fail (n = 6, 8, 10: 6, 10, 3 pairs). Those graphs contain 4-cycles, so they are irrelevant for
  power-free blocks.
- So the right target is **Statement G′:** *in a 3-connected cubic graph without 4-cycles, for every pair L ≠ R some peripheral cycle D
  gives gcd(2s − |D|) ∈ {1, 2}.* This is verified for n ≤ 14 and not proved.
- Individual peripheral cycles fail often (for example 4,764 fail at n = 14 when D touches both L and R), so a proof must choose D carefully.

**Status of Statement G:** odd q is done for pairs with a disjoint cycle, modulo gaps (i) and (ii). Pairs without one, and q = 4, are open. G′
is verified for n ≤ 14 but unproved.

**Next:** for the pairs with no disjoint cycle, describe the structure. Every cycle through L and R meets every other cycle, which is a strong
"Erdős–Pósa"-type restriction near L and R. Find out which peripheral D works there and why.

## P2 iteration 24 (26 Dec 2026 UTC): the hard pairs are not small or local

*Hard pair:* L, R such that every cycle through both meets every other cycle. Data from `hard.py` (3-connected cubic, no 4-cycles):

| n | hard pairs | of which L, R adjacent |
|---|---|---|
| 10 | 66 | 3 |
| 12 | 119 | 1 |
| 14 | 253 | 0 |

- *Distance between L and R:* 1–4 at n = 14. G − (ends of L, R) is a forest only at n = 10 (42 pairs), never at n = 12 or 14.
- **So hardness is not explained by L and R being close, or by the rest of the graph being a forest.** It looks like a global
  "no two disjoint cycles relative to L, R" condition, but it is weaker than Lovász's classification (G itself does have disjoint cycles).
- *Which D works:* in almost every hard pair, a peripheral cycle **missing all four ends of L and R** already gives gcd 1 or 2. Rerouting
  only needs some cycle through L and R to meet D in a single path, not to avoid it.
- *A natural rule:* "a shortest peripheral cycle through an end of L or R that avoids L and R themselves" works for every hard pair at
  n = 10 and 14, and for all but 1 of 119 at n = 12. So it is not a general rule, and I have no proof that some D always works.

**Possible use of the literature (to check).** Gao–Huo–Liu–Ma (arXiv:1904.08126), case k = 2: if G + xy is 2-connected and every vertex
other than x, y has degree ≥ 3, there are two x–y paths whose lengths differ by 1 or 2. Applied with x, y the ends of R in G − R, this gives
two cycles through R with lengths differing by 1 or 2. Statement G also needs the cycles to pass through L. I found no reduction that forces
L: subdividing L, or merging its ends, breaks the degree hypothesis. **Open:** a two-edge version of Gao–Huo–Liu–Ma, or a reduction to it.

**Status:** no progress on proving Statement G or G′ this iteration. The hard pairs have been described, and the cheap explanations are ruled
out.

**Next:** try to get the two-edge statement from the GHLM machinery directly. Their inductive object is a rooted graph (G, x, y). Add a
second root edge L that the paths must use, and check whether their reductions (deleting edges, splitting at cut vertices, contracting N[x])
can keep L, or exactly where they fail.

## P2 iteration 25 (26 Dec 2026 UTC): Statement G holds on random large graphs; the GHLM and insertion inductions do not carry it

**Random test (`bigG.c`).** Random cubic graphs of girth ≥ 5 from the pairing model, with random edge pairs L, R. Only cycles through both
edges up to a length cutoff are enumerated. A success is therefore a genuine verification for that pair; a failure is only inconclusive.

| n | pairs | length cutoff | gcd 1 or 2 |
|---|---|---|---|
| 20 | 1,000 | 16 | 1,000 |
| 30 | 1,000 | 16 | 1,000 |
| 40 | 1,000 | 16 | 1,000 |
| 60 | 1,000 | 20 | 1,000 |
| 100 | 500 | 22 | 500 |

- In every case two of the lengths differ by exactly 1 or 2.
- At cutoff 16, n = 60 and n = 100 left 2 and 35 pairs inconclusive. All were resolved at the longer cutoffs.
- 3-connectivity was not checked; random cubic graphs are 3-connected with high probability.

**Why the inductions do not carry over (argument, not a theorem).**
- *Gao–Huo–Liu–Ma, k = 2:* forcing the paths through a second edge L breaks either the root structure or the degree hypothesis. This holds
  whether L is subdivided, its ends are merged, or both edges are replaced by degree-2 vertices.
- *Edge insertion:* every 3-connected cubic graph except K₄ comes from a smaller one by joining the midpoints of two distinct edges f₁, f₂.
  A smaller-graph cycle lifts with length |C₀| + [uses f₁] + [uses f₂]. So the hypothesis becomes a statement with weights 2 on f₁ and f₂, and
  after repeated insertions, arbitrary positive weights. Weighted forms are false in general (P2.21). An induction would have to keep weights
  that come from an actual subdivision, which is circular as stated.

**Status:** Statement G is strongly supported (exhaustive for n ≤ 14, random for n ≤ 100) and unproved, and both standard inductions fail.

**Assessment.** The bounded-span Hamiltonian family now has a clean conditional route, and every piece of that route is supported by
computation. It is still a special family, and it rests on RAILS (unrefereed). The last several iterations have gone into one lemma whose
payoff is limited to that family. The full conjecture's real gaps (status doc §4) are untouched: (1) mixtures of bounded pieces, where
the parts barrier lives; (2) degree ≥ 4; (3) the middle range.

**Next:** park Statement G as a clean open lemma and go back to the main gap (1). The concrete question is whether the bounded-span machinery
(Theorem 19's line search, the block decomposition of P2.21) extends from Hamiltonian rings to *strips*: graphs with a long geodesic of
bounded tube width, which is exactly what RAILS's local form leaves at pinches in general cubic graphs.

## P2 iteration 26 (26 Dec 2026 UTC): from Hamiltonian bounded span to bounded bandwidth; first data, mostly inconclusive

**Reframing.** In a general cubic graph, the r-tube around a geodesic automatically has bounded level sizes, so "bounded tube width" is not a
real restriction. What RAILS leaves are the edges near the geodesic that are not separated at length L:
- edges on no short cycle (locally tree-like);
- pairs of edges sharing all their short cycles (local 2-cuts).
The Hamiltonian bounded-span family had no tree-like part, because every chord makes a short cycle. The natural non-Hamiltonian
generalization is **bounded bandwidth**: an ordering of the vertices with every edge of span at most T. Linear growth then forces many
cycles, but not necessarily short power-of-two ones.

**Search (`band.c`).** This is the analogue of `line.c` on Z. Every vertex gets exactly 3 neighbours within distance T; an edge is pruned if
it closes a cycle of length 4, 8 or 16 (or 32); branching is on the most constrained deficient vertex. Control: with only {4, 8} forbidden,
survivors are found at T = 4, 6, 8.

| T | lengths forbidden | window | result |
|---|---|---|---|
| 2 | 4, 8, 16 | ±30 | closed (201 nodes) |
| 3–6 | 4, 8, 16 | ±30 | timed out after 120 s each |
| 7 | 4, 8, 16 | ±30 | **survivor** (181k nodes, depth 98) |
| 7 | 4, 8, 16 | ±80 | timed out (250 s) |
| 7, 8 | 4, 8, 16, 32 | ±40 | timed out (280 s each) |

So with bandwidth 7, a window of 61 consecutive vertices can avoid every 4-, 8- and 16-cycle among its edges. Without the Hamiltonian cycle,
{4, 8, 16} is not forced locally at T = 7, unlike the Hamiltonian case (closed up to T = 14). Whether 32 is forced at T = 7, and whether
the survivor extends to an infinite strip, is unknown. These are expected properties of a search this size, not results.

**Status:** inconclusive. Nothing is proved this iteration.

**Next:** search *periodic* bounded-bandwidth strips (the analogue of `strip.c` without the Hamiltonian cycle), testing all of 4, 8, 16, 32,
64. This is much cheaper than the line search. If a periodic strip avoided every power up to well beyond its period, wrapping it into a ring
would give candidate graphs whose only power cycles wind around, which is a natural place to hunt for counterexamples. If none exists at
small period, that is evidence that the line search closes.

## P2 iteration 27 (26 Dec 2026 UTC): periodic bounded-bandwidth strips, no survivors at small period

**Search (`pstrip.c`).** Periodic cubic strips on Z: period s, with edge orbits i ~ i + d for every i ≡ r (mod s), where 1 ≤ d ≤ T and every
residue class has degree 3. A strip is pruned when an orbit closes a cycle of a forbidden length. Odd s is impossible, since the degree sum
over one period is 3s.
- *Control:* with only {4, 8} forbidden and T = 8, there are survivors at s = 2 (132) and s = 4 (22,088). The search finds strips when
  they exist.

| T | forbidden | periods with no survivor (exhaustive) |
|---|---|---|
| 4 | 4–32 | s = 2, 4, 6 |
| 6 | 4–32 | s = 2, 4, 6 |
| 8 | 4–32 | s = 2, 4 |
| 10 | 4–32 | s = 2, 4 |
| 8 | 4, 8, 16 | s = 2, 4 |

Larger periods timed out, and the run forbidding lengths up to 64 is too slow beyond s = 3.

**Reading.** At small period, bounded-bandwidth strips cannot even avoid {4, 8, 16}. That matches the Hamiltonian case and suggests the
non-periodic line search (P2.26) would close given more compute. The bandwidth-7 survivor there (61 vertices avoiding {4, 8, 16}) is then
presumably a finite window that does not extend. **Nothing is proved:** the periodic search covers only small periods, and the line search
is still open.

**Next:** make the line search feasible.
1. Use the transfer-matrix view: a bandwidth-T strip is a walk in a finite automaton whose states are the last T vertices' adjacency
   patterns plus enough short-path data. Avoiding power cycles up to 2^k is a finite-state condition (cycles of length ≤ 2^k lie within a
   window of 2^(k−1)·T).
2. "No infinite strip" is equivalent to the automaton having no infinite path (no reachable cycle) on the pruned state space.
3. A cycle in the automaton gives a periodic strip, possibly of large period. An acyclic automaton gives the finite line-search closure,
   the analogue of Theorem 19.

So the periodic search is complete exactly when it covers all periods up to the number of states. That count is too large to enumerate
naively, so the next step is to compute the pruned automaton directly with canonical states, at T = 3 and 4 first.

## P2 iteration 28 (26 Dec 2026 UTC): transfer automaton; cyclic bandwidth 3 settled

**Automaton (`auto.cpp`).** Vertices are processed left to right. The state is the set of edges inside a sliding window of the last
H = (Lmax/2)·T positions (enough to contain any cycle of length ≤ Lmax through the newest vertex), plus a phase counter. Each step adds the
forward edges of the next vertex. An edge is pruned if it closes a cycle of length in {4, 8, …, Lmax}. For the first T vertices, edges
reaching further left are dropped and their degree may stay below 3. That is a relaxation, and it is exactly what a stretch cut out of a
ring looks like. If the reachable state graph is acyclic with longest path N, then **no stretch of more than N consecutive vertices** of a
cubic graph with (cyclic) bandwidth ≤ T avoids the forbidden lengths.
- *Controls:* forbidding only {4} at T = 3, or only {4, 8} at T = 4, gives a cycle in the automaton, as it should.

**Results.**

| T | forbidden | states | result |
|---|---|---|---|
| 2 | 4, 8, 16 | 58 | acyclic, longest 8 |
| 3 | 4, 8, 16 | 269,792 | **acyclic, longest 29** |
| 4 | 4, 8, 16 | — | still running |

- *Witness:* the 29-vertex sequence was extracted (`autow.cpp`), and an independent networkx enumeration confirms it has no cycle of length
  4, 8 or 16.
- *Independent check of the bound:* `bandv.c` is a plain exhaustive search with no window truncation and no state merging. It also finds a
  longest prefix of exactly 29, with 305,312 nodes. Its first version had an undo bug, which gave the nonsense value 206; this was found
  and fixed.

**Theorem 28 (computer-assisted).** Let G be a cubic graph with **cyclic bandwidth** ≤ 3, meaning its vertices can be placed on a cycle Z_n
so that every edge joins vertices at most 3 apart. If n ≥ 60, then G has a cycle of length 4, 8 or 16.

*Why n ≥ 60 suffices:* any 33 consecutive vertices form a relaxed automaton path. The windows used lie within 24 + 3 positions behind and 3
ahead, so for n ≥ 60 they never wrap.

*Below 60* this relies on the outside census (no power-free graph of minimum degree 3 on fewer than 60 vertices). That census is
unrefereed, and I have not re-checked it here.

**Linear bandwidth is trivial.** With a genuine first vertex, every cubic graph of bandwidth ≤ 3 has a 4-cycle among its first 6
vertices: vertex 0 must be adjacent to 1, 2 and 3. The strict tree has 5 nodes (`bandtree.c`) and I checked each branch by hand. So the
meaningful notion is cyclic bandwidth. That contains Hamiltonian graphs with chord spans ≤ T and much more, for example graphs with no
Hamiltonian cycle along the ring order.

**Scope.** This covers cyclic bandwidth 3 only, a small class. It extends Theorem 19 beyond Hamiltonian graphs, but only at T = 3. Whether
it scales depends on the T = 4 run: the state count grew from 58 to 270,000 between T = 2 and T = 3. Its value is as a template: the
automaton turns "bounded cyclic bandwidth" into a finite computation for each T.

**Next:** finish T = 4. If the state space is too large, reduce the window: by Theorem 19-style reasoning, only cycles of length 4 and 8
might be needed for an infinite strip to die. Then the window can be (8/2)·T = 16 instead of 32 for T = 4.

## P2 iteration 29 (26 Dec 2026 UTC): compact automaton; bandwidth 4 is large

- *`auto2.cpp` / `auto3.cpp`:* a rewrite of the automaton. Each state is a 4-bit forward-edge mask per window position, packed into
  3×64 bits; one hash map; iterative DFS. It reproduces `auto.cpp` exactly at T = 2 (58 states, 59 transitions) and T = 3
  (269,792 states, 271,409 transitions, longest 29), about 1,000× faster.
- *T = 4, forbidding {4, 8, 16}:* more than 47 million states after 9 minutes, with no cycle found yet and no end in sight. A run with no
  time limit is going in the background (it does not survive a container restart).
- *No periodic strip exists* at T = 4 avoiding {4, 8, 16} for period s ≤ 8 (`pstrip.c`; 10.6M nodes at s = 8). That is consistent
  with acyclicity, but does not prove it, since the automaton could still have a cycle of large period.
- *Growth:* states go from 58 (T = 2) to 2.7·10⁵ (T = 3) to more than 4.7·10⁷ (T = 4). The direct automaton will not reach T = 5 or 6.
  Scaling needs a reduced state: only the path-length data between frontier vertices matters, but vertex-disjointness must be kept, so
  plain length sets are not a sound reduction.

## P2 iteration 30 (26 Dec 2026 UTC): bandwidth 4 is out of reach by brute force

- *Restarts:* the container keeps restarting (every 30–40 minutes), and each restart killed the T = 4 automaton (lost at 20M states).
- *Chunked search (`bandc.c`):* a plain DFS split into resumable chunks. It reproduces T = 3 (longest prefix 29).
- *Size estimate (`knuth.c`, Knuth's estimator, 200,000 random probes):*

| T | estimated nodes | true nodes | mean leaf depth | max depth seen |
|---|---|---|---|---|
| 3 | 3.3·10⁵ | 3.05·10⁵ | — | — |
| 4 | **2.8·10¹¹** | — | 13.2 | 34 |

  At roughly 10⁵–10⁶ nodes per second per core, T = 4 is days of compute on 4 cores, and memoized it needs too much memory. The runs
  were stopped.
- *Conclusion:* the bounded-cyclic-bandwidth programme stops at T = 3 (Theorem 28) without a state reduction. A sound reduction must keep
  vertex-disjointness. One candidate is to suppress degree-2 past vertices into weighted edges, keeping the frontier plus branch vertices,
  but branch vertices accumulate, and I see no bound. The programme is parked.

**Overall status of the bounded-width line of attack (P2.19–30):**
- *Proved (computer-assisted, double-checked):*
  - Theorem 19: Hamiltonian with chord span ≤ 13; T = 14–17 rest on one program.
  - Theorem 28: cyclic bandwidth ≤ 3.
- *Conditional (RAILS plus Statement G, which is verified for n ≤ 14 and random n ≤ 100):* Hamiltonian with any bounded span, outside parts
  and the all-gcd-2 parity case.
- *Open:* larger bandwidth, non-Hamiltonian bounded width, and everything outside bounded width, which includes the main gaps.

**Next:** switch to gap (2), vertices of degree ≥ 4. In an edge-minimal counterexample, every edge has an end of degree 3: deleting an edge
between two vertices of degree ≥ 4 keeps minimum degree 3. So the vertices of degree ≥ 4 form an independent set. Step 1: check what else
minimality forces, and whether a degree-4 vertex can be split into two degree-3 vertices joined by a new edge while controlling cycle
lengths, using exact small searches for comparison.

## P2 iteration 31 (26 Dec 2026 UTC): gap (2) not re-entered; strong Statement G exhaustive to n = 16

**Gap (2) (degree ≥ 4) is not reopened.** P2.6 already surveyed it: the project has independence of high-degree vertices, triangle
rules, a {C4, C8}-free example with degree sequence 4·3²⁴, and the off-by-one obstacle to splitting a vertex. Reducing to the cubic case
cannot prove the conjecture while the cubic case is open. Nothing new to add.

**Literature check failed.** This container's network blocks arxiv.org, scholar.google.com and duckduckgo.com, so I could not check whether
Statement G (or the strong form below) is already known. **Action for a human:** search for "two cycles through two given edges with
lengths differing by 1 or 2" (Fan 2002 JCTB; Gao–Huo–Liu–Ma; rooted Bondy–Vince).

**Strong Statement G, exhaustive (`g12.py`).** Claim: in a 3-connected cubic graph without 4-cycles, any two edges lie on two cycles whose
lengths differ by exactly 1 or 2. This implies Statement G (gcd 1 or 2) for those graphs.

| n | graphs (3-connected, no 4-cycles) | edge pairs | exceptions |
|---|---|---|---|
| 10 | 3 | 315 | 0 |
| 12 | 8 | 1,224 | 0 |
| 14 | 36 | 7,560 | 0 |
| 16 | 268 | 73,968 | 0 |

Random graphs with n ≤ 100 (P2.25) also show no exception. Still unproved.

**Next:** a proof attempt for the strong form. Reduce it to the vertex-rooted Gao–Huo–Liu–Ma statement by contracting: for L = ab,
contracting the whole cycle side... (the earlier subdivide and merge gadgets fail on degrees). Alternatively, adapt the Bondy–Vince proof:
take a longest path, analyse the neighbours of its end, and force the endpoint structure to pass through L and R using 3-connectivity
(Lovász: three independent edges lie on a common cycle).

## P2 iteration 32 (26 Dec 2026 UTC): rooted reduction of strong Statement G; adjacent case reduced to a 3-root path lemma

**Wider exhaustive check (`g12c4.py`).** Strong Statement G with 4-cycles allowed: every 3-connected cubic graph, every pair of edges,
two cycles through both with lengths differing by 1 or 2. Exceptions for n ≤ 14: only the three opposite-edge pairs of K₄.
Counts: n = 6, 8, 10, 12, 14 give 2, 4, 14, 57, 341 graphs and 72, 264, 1,470, 8,721, 71,610 pairs, with 0 exceptions. So the
no-C4 hypothesis of P2.31 seems unnecessary beyond K₄.

**Rooted path lemma R3 (conjecture, `r3.py`).** Let G be 2-connected, x ≠ y, and z a vertex; suppose every vertex other than x, y, z
has degree ≥ 3. Then G has two x–y paths whose lengths differ by 1 or 2.
- With z absent this is the k = 2 case of the Gao–Huo–Liu–Ma admissible-path theorem (outside result, unverified here). `r3.py` mode 2
  finds no exception for n ≤ 8, as expected.
- Mode 3 (one extra low-degree vertex): 0 exceptions over all 2-connected graphs with n ≤ 9 (194,066 graphs at n = 9).
- Mode 4 (two extra low-degree vertices) is **false**: e.g. graph6 `ECxo` with roots 0, 3 has x–y path lengths {1, 4} only; more
  exceptions at n = 7, 8.

**Proved reduction: R3 implies the adjacent case of strong Statement G.** If L = va and R = vb share v, with third neighbour c, cycles
through L and R are exactly a–b paths in G − v plus 2. G − v is 2-connected because G is 3-connected, and only a, b, c have degree < 3.
So R3 with x = a, y = b, z = c gives two such cycles with lengths differing by 1 or 2. (No 4-cycle condition is needed; K₄ is fine
because its exceptional pairs are disjoint edges.)

**Why the direct reduction to GHLM fails for R3.** Suppressing z (degree 2) gives a graph meeting the GHLM hypothesis. But if exactly
one of the two GHLM paths uses the new edge z₁z₂, lifting changes the difference by 1, giving 0 or 3: the off-by-one obstacle again.
Proof sketch, not checked: in a minimal counterexample to R3, every 2-separation {u, w} has a side avoiding x, y that is just {z}.
Otherwise the rooted side (u, w) is a smaller instance. It is good by minimality, and in a 2-connected graph some x–y path uses any
given u–w segment, so G would be good. What remains is the 3-connected case (after suppressing z) plus 2-cuts separating x from y.
That is essentially re-running the GHLM proof with one extra exceptional vertex. Not done.

**Disjoint case (L, R with no common vertex) does not reduce the same way.** Cycles through ab and cd are 2-linkages, not single
paths. Fixing the connecting edge bc leaves a–d paths in G − {b, c} with four low-degree vertices. The four-root statement is false in
general (mode 4 above), so any proof of the disjoint case must use cubic structure or 3-connectivity globally. This is the part
Proposition 21 needs: block-boundary edges are far apart.

**Status.** Strong G is still unproved. Adjacent case ⇐ R3 (proved implication; R3 is a conjecture verified to n = 9). Disjoint case:
open, no reduction found.

**Next:** test a "2-linkage" form that a proof by induction could carry. For a 3-connected cubic G and disjoint edges L, R, try
contracting R to a degree-4 vertex r. Then ask which statement about cycles through L and r crossing r (c-side to d-side) holds for all
graphs with min degree 3 except r. Find the right inductive statement by small exhaustive search before attempting a proof.

## P2 iteration 33 (26 Dec 2026 UTC): an inductive form of strong Statement G (G2), and a cut-reduction plan

**Contracting R gives no new leverage (`link.py`).** Contract R = cd to a degree-4 vertex r with the 2+2 split of its neighbours.
The statement "two cycles through L and r crossing the split, lengths differing by 1 or 2" is just strong G for the graph before
contraction. Checked with others cubic for n = 7, 9, 11, 13 (4, 25, 195, 1,853 graphs): 0 exceptions. Relaxing it fails:
- Arbitrary splits fail (a 3+1 split at n = 7).
- Other vertices of degree ≥ 4 fail: `D^{` (K₅ minus an edge) and `F?~vo` (K₃,₄ plus an edge), each with a single cycle length.
So this is not an inductive statement.

**G2: an inductive statement that holds in all data (`g2c.py`).** Let G be a 2-connected cubic graph and L ≠ R edges. If the cycles
through L and R have at least two distinct lengths, then two of them differ by 1 or 2.

| n | 2-connected cubic graphs | pairs failing strong G | failing pairs with ≥ 2 distinct lengths | 2-edge-cut pairs (all satisfy strong G) |
|---|---|---|---|---|
| 8 | 5 | 1 | 0 | 1 |
| 10 | 18 | 3 | 0 | 5 |
| 12 | 81 | 10 | 0 | 33 |
| 14 | 480 | 38 | 0 | 194 |
| 16 | 3,874 | 190 | 0 | 1,453 |

Strong G itself fails for 2-connected graphs, but only with a single cycle length. Every failure seen comes from a rigid piece hanging
on a 2-edge cut. The typical case is L as the middle edge of a diamond (K₄ minus an edge) entered through its two degree-2 vertices;
both ways through have length 3. Example `GCXmd_`: two diamonds joined by a 2-edge cut, L and R their middle edges, only 8-cycles.
This is the K₄ opposite-edge exception "blown up". For 3-connected graphs, G2 plus "two distinct lengths exist" is strong G (except K₄).

**Reduction plan, sketch only, not checked in full:**
1. *2-edge cut {u₁u₂, v₁v₂}, sides X ∋ u₁, v₁ and Y.*
   - **Both L and R in X:** let G_X = X + edge u₁v₁ (= g). Suppose some cycle through L and R in G_X uses g. The single-edge version
     of G2 in G_Y, i.e. cycles through one edge, gives two u₂–v₂ paths in Y with lengths differing by 1 or 2, and we are done.
     Otherwise the length sets of G and G_X agree, and induction applies.
   - **L ∈ X, R ∈ Y:** every cycle crosses the cut, with length |path through L in X| + |path through R in Y| + 2. Induction on
     (L, g) in G_X and (R, g′) in G_Y gives a difference of 1 or 2 on one side, or both sides rigid. If both are rigid, there is a
     single length, which G2 allows.
   - Gaps: digons when u₁v₁ ∈ E (choose a different cut); the single-edge version of G2 is not yet stated or checked.
2. *Cyclic 3-edge cut, sides X and Y; shrink Y to a vertex y.* The ways through Y between two of the three terminals t_i, t_j, with
   the third terminal t_k of degree 2, are exactly the setting of **R3** (P2.32). Y is 2-connected because Y + y is 3-connected.
   So if some cycle through L and R in G_X uses y, R3 gives the difference. Otherwise induct.
   - Open: the split case (L ∈ X, R ∈ Y), where the cut edges used on each side must match.
3. *Base case:* cyclically 4-edge-connected cubic graphs. Untouched; this is where the real difficulty sits.

**Status.** G2 is a conjecture, exhaustive for n ≤ 16. Cut reductions sketched, with R3 as the 3-cut gadget lemma. Nothing new is
proved, and the base case is open.

**Next:** check the single-edge version of G2 and the split case of the 3-cut reduction by computer (state exactly what has to
match). Then count how much of the n ≤ 16 data is cyclically 4-edge-connected, where the base case lives.

## P2 iteration 34 (26 Dec 2026 UTC): single-edge G2, the 3-cut split case, and how big the base case is (`cut3.py`)

| n | 2-connected cubic | single-edge failures | 3-connected | cyclically 4-edge-connected | split cases | not settled by C1 |
|---|---|---|---|---|---|---|
| 6 | 2 | 0 | 2 | 1 | 9 | 9 |
| 8 | 5 | 0 | 4 | 2 | 54 | 0 |
| 10 | 18 | 0 | 14 | 5 | 522 | 0 |
| 12 | 81 | 0 | 57 | 18 | 3,690 | 0 |
| 14 | 480 | 0 | 341 | 84 | 34,929 | 0 |

**Single-edge G2.** In every 2-connected cubic graph with n ≤ 14, the cycles through any single edge have two lengths differing by 1 or
2; no single-length case occurs. Proof route: cycles through e = xy correspond to x–y paths in G − e. If G − e is 2-connected, this is
GHLM with k = 2 (outside, unverified). Otherwise e lies in a 2-edge cut, and induction along the chain of 2-edge cuts should work (not
written out). This closes gap 1 of the P2.33 plan, modulo GHLM.

**Split case of the cyclic 3-edge-cut reduction.** Take L ∈ X and R ∈ Y. Let A_ij be the lengths of paths inside X between terminals
t_i and t_j that use L, and B_ij likewise in Y with R. Cycle lengths are A_ij + B_ij + 2. Simple sufficient condition **C1**: some pair
{i, j} has A_ij containing a difference of 1 or 2 with B_ij nonempty, or the same with A and B swapped.
- C1 settles every split case for n = 8–14.
- It fails only for the prism (n = 6), where both sides are triangles. There strong G still holds through the sum A + B, e.g.
  {2} + {1} and {1} + {2} with {2} + {2}.
- So the split case looks reducible to a rooted lemma on one side, plus a triangle exception. That rooted lemma: X 2-connected, three
  terminals of degree 2, L ∈ E(X), X not a triangle ⇒ some pair has two terminal paths through L differing by 1 or 2, and the matching
  pair on the other side is usable.

**Base case is a large share.** Cyclically 4-edge-connected graphs are 1, 2, 5, 18, 84 of the 3-connected cubic graphs (about 25% at
n = 14). The cut reductions don't touch them.

**Status.** The reduction of strong G to the cyclically 4-edge-connected case now has every step backed by data and a plausible proof
route. It rests on GHLM (outside), R3 (conjecture, checked to n = 9) and a rooted through-edge lemma (not yet stated precisely or
tested on its own). None of it is proved. **The base case has no approach.**

**Next:** test the rooted through-edge lemma by itself on 2-connected graphs with three degree-2 terminals (which pairs, which
exceptions). Then decide whether the base case can be attacked through a different reduction, e.g. removing an edge and suppressing
its ends, as in cyclically 4-edge-connected induction.

## P2 iteration 35 (26 Dec 2026 UTC): rooted through-edge lemma tested; a distance-1 reduction; why edge-removal induction stalls

**Rooted through-edge lemma (`rte.py`).** Let G be a 3-connected cubic graph (playing the role of G_X with y the shrunk side), y a
vertex, and L an edge not at y. Take each pair {f, g} of edges at y and look at the cycles through L, f and g.

| n | (y, L) cases | strong form fails (pair has cycles, no difference 1 or 2) | weak form fails (no pair has a difference 1 or 2) |
|---|---|---|---|
| 4 (K₄) | 12 | 36 | 12 |
| 6 | 72 | 72 | 0 |
| 8 | 288 | 78 | 0 |
| 10 | 1,680 | 113 | 0 |
| 12 | 10,260 | 281 | 0 |
| 14 | 85,932 | 1,461 | 0 |

- **Strong form (every usable pair works): false.** Typical failure: y and L form a triangle with f, g, giving only a 3-cycle.
- **Weak form (some pair works): holds for 6 ≤ n ≤ 14.** But C1 in the split case also needs the *same* pair to be usable on the
  other side, which the weak form doesn't give. The P2.34 data shows C1 always succeeds for n ≥ 8, so a joint statement is needed:
  the good pairs on one side meet the usable pairs on the other. Not yet formulated as a one-sided lemma.

**Distance-1 reduction (proved).** Let L = ab and R = cd be disjoint edges joined by the edge bc, with N(b) = {a, c, b′} and
N(c) = {b, d, c′}. Every cycle through L and R either:
- (i) contains bc, and then contains the path a-b-c-d; or
- (ii) avoids bc, and then contains b′-b-a and d-c-c′.

Let G′ = G − bc with b and c suppressed (new edges ab′ and c′d). Type-(ii) cycles correspond exactly to cycles of G′ through ab′ and
c′d, with length 2 more. So if G′ is a simple 3-connected cubic graph and (ab′, c′d) is not an opposite pair of K₄, strong G for G′
gives strong G for (L, R) in G. Here the suppression is harmless because both suppressed vertices are forced onto every type-(ii) cycle.

**Why this doesn't extend to general edge removal.** Removing e = uv and suppressing u, v shifts a cycle's length by how many of the
two new edges it uses. That is the off-by-one obstacle again, unless both suppressed vertices are forced, as above. Forcing them by
adding the new edges to the required set S needs "strong G for sets S of edges". That grows by 2 each step and is false for large S:
a large S can force a unique cycle. Keeping u and v as degree-2 vertices instead accumulates degree-2 vertices, and R3-type statements
with ≥ 2 extra degree-2 vertices are false (P2.32, mode 4). So the edge-removal induction for the base case is **dead in this form**.
Distance-1 pairs are the only case where it works directly.

**Status.** Strong G reduction chain:
- 2-cuts: plan.
- Cyclic 3-cuts: needs R3 and a joint one-sided lemma.
- Base case: cyclically 4-edge-connected; distance-1 pairs reduce to a smaller graph, all other pairs open.

None of it is a proof. The bounded-chord application (P2.21) needs pairs at arbitrary distance.

**Next:** a fresh look at which open piece is most worth the effort. Candidates: (a) prove R3 by itself (a self-contained rooted path
lemma, k = 2 analogue with one extra vertex); (b) step back to the main programme gaps (parts barrier, all-gcd-2 parity case) in
`docs/erdos64-proof-status.md`, since strong G only serves Proposition 21.

## P2 iteration 36 (26 Dec 2026 UTC): choice (a), a proof attempt for R3; one case closed, gadget reductions ruled out

**Choice.** (b), the main programme gaps in `erdos64-proof-status.md` §4, are three large open problems: mixtures of bounded pieces,
degree ≥ 4, and the middle range. Nothing in P2.31–35 bears on them. (a) R3 is concrete and self-contained, so I chose (a).

**Setting.** (G, x, y, z): G 2-connected, every vertex other than x, y, z of degree ≥ 3. If deg z ≥ 3 this is GHLM with k = 2 (outside
result). So deg z = 2, with N(z) = {z₁, z₂}.

**Lemma 36.1 (proved): if z₁z₂ ∈ E, R3 holds.**
- In a 2-connected graph, for any vertices x ≠ y and any edge uv, some x–y path contains uv. Subdivide uv with w; 2-connectivity
  gives two paths from w to {x, y} meeting only at w (fan lemma).
- Apply this to the edge z₁z₂. The path cannot contain z: z's only edges go to z₁ and z₂, so it would close a triangle.
- Replacing z₁z₂ by z₁-z-z₂ gives a second x–y path, one longer. Difference 1.

**Reformulation (exact).** If z₁z₂ ∉ E, suppress z to get H (simple, 2-connected, every vertex except x, y of degree ≥ 3), with the new
edge e = z₁z₂ weighted 2. R3 is equivalent to: *H has two x–y paths whose weighted lengths differ by 1 or 2.* So R3 = GHLM (k = 2) with
one edge of weight 2. Two weight-2 edges fail; that is mode 4 of P2.32.

**Where GHLM alone fails.** Let GHLM give P, Q in H with |Q| − |P| = d ∈ {1, 2}. Lifting to G is bad in exactly two cases:
- P avoids e, Q uses e, d = 2: lifted difference 3.
- P uses e, Q avoids e, d = 1: lifted difference 0.

All other cases lift to a difference of 1 or 2.

**Gadget reductions are impossible in principle (proved).** Suppose we replace z by a 2-connected gadget D between z₁ and z₂ whose
internal vertices have degree ≥ 3, so GHLM applies to the new graph. Then (D, z₁, z₂) is itself a GHLM instance, so D has two z₁–z₂
traversals whose lengths differ by 1 or 2. Every x–y path through D then comes in two lengths differing by 1 or 2, and GHLM's
conclusion in the new graph holds automatically: it says nothing about G. Examples: the diamond gadget gives traversals {2, 3}; a
bipartite gadget gives {2, 4, …}. So R3 cannot be derived from GHLM by local replacement. It needs a proof that reworks GHLM's
induction with one weight-2 edge.

**Status.** R3: case z₁z₂ ∈ E proved; the remaining case is exactly weighted GHLM with one weight-2 edge; checked to n = 9; open.

**Next:** a minimal-counterexample analysis of weighted GHLM with one weight-2 edge e = z₁z₂, done directly rather than through
GHLM: 2-separations (reduce sides that avoid e, x and y), then the 3-connected case using an ear decomposition through e. Test
each structural claim against `r3.py`-style exhaustive data before relying on it.

## P2 iteration 37 (26 Dec 2026 UTC): weighted GHLM (WG): reduction to the case where H + xy is 3-connected

**WG.** H is 2-connected, x ≠ y, every vertex other than x and y has degree ≥ 3, and one edge e = z₁z₂ has weight 2 (all others weight 1).
Claim: H has two x–y paths whose weighted lengths differ by 1 or 2. Equivalent to R3 when z₁z₂ ∉ E(G) (P2.36). Take (H, x, y, e) to be a
counterexample with |V| + |E| minimal. GHLM (k = 2) is used as an outside black box.

**Tools (standard).**
- (F) In a 2-connected graph, for any x ≠ y and any edge f, some x–y path contains f (fan lemma after subdividing f).
- (K) If {u, w} is a 2-separation of H and D is the union of some components of H − {u, w}, then K = H − D + uw is 2-connected.

**Lemma 37.1 (proved): in a minimal counterexample, every 2-separation separates x from y.** That is, no 2-separation {u, w} has a
side D with x, y ∉ D. So H + xy is 3-connected, or H is tiny.
- *Proof.* Suppose such a D exists, and among all such sides take one that is minimal by inclusion. Let H_D = H[D ∪ {u, w}], with the
  edge uw (if present) assigned to K.
- *Step 1: H_D contains a 2-connected block B with ≥ 3 vertices.* If H_D is not 2-connected, it is a chain of blocks from u to w. Not all
  blocks are edges: otherwise D would be a path whose internal vertices have degree 2, contradicting degree ≥ 3 in D. So some block B has
  ≥ 3 vertices and is 2-connected, with attachment vertices a, b. Every vertex of B other than a and b has all its neighbours in B, so
  degree ≥ 3 there. If H_D is itself 2-connected, take B = H_D, a = u, b = w.
- *Step 2: B gives two a–b paths differing by 1 or 2.* If e ∉ E(B), GHLM applied to (B, a, b) gives them. If e ∈ E(B), (B, a, b, e) is a
  smaller WG instance, because K contains a vertex outside D ∪ {u, w} or a second component. Minimality gives them.
- *Step 3: transfer to H.*
  - By (K) and (F), some x–y path in K uses the virtual edge uw.
  - Replace uw by a u–w path through D that runs through B from a to b; the rest of the chain is fixed.
  - Swapping between the two a–b paths changes the weighted length by 1 or 2, so H is not a counterexample.
  - If e lies in a bridge block of the chain, every such path carries it, so it shifts both lengths equally and does no harm.

**Lemma 37.2 (proved): deletable edges.** Suppose f ≠ e is an edge whose endpoints are each a root (x or y) or of degree ≥ 4. Then H − f
is not 2-connected. Otherwise (H − f, x, y, e) is a smaller instance. The same holds for f = e: if H − e is 2-connected and each endpoint of
e is a root or has degree ≥ 4, GHLM on H − e gives two x–y paths avoiding e, which are real paths. So **at least one endpoint of e is a
non-root vertex of degree exactly 3**, or H − e is not 2-connected.

**Lemma 37.3 (proved): the edge xy.** If xy ∈ E and xy ≠ e, then either H − xy is not 2-connected or minimality applies. If H − xy has a
cut vertex c, then {c, x} is a 2-separation of H. By 37.1 its side containing neither x nor y must be empty, so N(x) = {y, c}.

**Checks.** These are proofs, not data claims. (F) and (K) are standard. No minimal counterexample exists in the n ≤ 9 data, so there is
nothing to test them against. Re-check the 37.1 step "K has a vertex outside D ∪ {u, w}" when {u, w} = {x, y}: then H − {x, y} has ≥ 2
components, D is one of them, and the other component witnesses smallness. OK.

**What is left: the core case.** H + xy is 3-connected; every edge between two vertices that are roots or have degree ≥ 4 is essential;
and e has a degree-3 endpoint. This is the same core that GHLM's own proof must handle, now with the weight. The natural next move
(contract e or a degree-3 neighbourhood of z₁) runs into the off-by-one problem. A real proof here means reconstructing GHLM's argument
for k = 2, which I cannot read from this container (arXiv is blocked).

**Next:** attempt the core case directly. Write z₁ (degree 3) with neighbours z₂, p, q. Paths through z₁ use two of its three edges.
Consider the graph H₁ = H − z₁ + edges? or contract z₁p … For each candidate operation, test by computer on all n ≤ 9 instances
whether the operation's lifted GHLM pairs always contain a good pair. That finds an operation that works before any proof is written.

## P2 iteration 38 (26 Dec 2026 UTC): the weight-2 boundary; one more reduction in the WG core

**One heavy edge of weight w (`wg.py`).** H is 2-connected, every vertex except x and y has degree ≥ 3, and one edge f has weight w;
f may touch x or y. Question: are there two x–y paths whose weighted lengths differ by 1 or 2? Exhaustive over all 2-connected graphs
with n ≤ 8:

| w | n = 4 | 5 | 6 | 7 | 8 |
|---|---|---|---|---|---|
| 2 | 0 | 0 | 0 | 0 | 0 |
| 3 | 1 | 0 | 1 | 1 | 1 |
| 4 | 1 | 0 | 1 | 1 | 1 |

(entries = failing (graph, x, y, f) triples)

- At n = 4 the failure is the diamond: x and y are its two degree-2 vertices and f is the middle edge. The paths x-a-y and x-b-y have
  length 2, and x-a-b-y has length w + 2.
- At n = 6–8 there is one failing configuration per n (`EUZO`, `FCY^_`, `GCXed_`), with lengths such as {2, 6, 9} for w = 3.

So **w = 2 is exactly the boundary**: the diamond gives lengths 2 and w + 2, which differ by ≤ 2 only when w ≤ 2. Consequences:
- Any induction that raises the weight is dead. For example, deleting z₁p and suppressing z₁ turns e into an edge of weight 3.
- Any proof of R3/WG must use w = 2 in an essential way, the way the diamond case does.

**Lemma 38.1 (proved; reduction in the core).** Run the induction on R3 instances (G, x, y, z), with H = G with z suppressed and
e = z₁z₂ of weight 2. Suppose z₂ is a root or has degree ≥ 4, and G − z = H − e is 2-connected. Then (G − z, x, y, z₁) is a smaller R3
instance:
- z₁ drops to degree 2;
- z₂ stays ≥ 3, or is a root;
- every other vertex is unchanged.

Its two x–y paths avoid z, so they are paths of G. Symmetric in z₁ and z₂. Together with Lemma 37.2: **in a minimal counterexample
both z₁ and z₂ are non-roots of degree exactly 3, or G − z is not 2-connected.** The second case means a 2-separation {c, z} of G, to
be handled by the 2-separation lemma 37.1 transported to G. Not yet written out.

**Status of R3.** Reduced to the core:
- G + xy is 3-connected (after 37.1);
- z has two degree-3 neighbours z₁, z₂, so locally the graph is p, q – z₁ – z – z₂ – r, s;
- the weight-2 phenomenon must be used.

Still open. GHLM itself is used as an unverified outside result throughout.

**Next:** in the core, test by computer which local configurations around p, q – z₁ – z – z₂ – r, s occur in tight instances, i.e.
where R3's conclusion is achieved only narrowly (exactly one pair of path lengths differing by 1 or 2). Those configurations are where
a proof must work hardest; look for a swap argument there.

## P2 iteration 39 (26 Dec 2026 UTC): in the R3 core, the paths avoiding z already suffice (`core.py`)

**Correction first.** The P2.38 core description "G + xy 3-connected" is impossible: z has degree 2, so {z₁, z₂} separates it.
Lemma 37.1 applies to H (z suppressed). The correct core is:
- (H + xy) is 3-connected;
- z₁ and z₂ are non-roots of degree 3;
- z₁z₂ ∉ E.

My first `core.py` run used the wrong condition and found 0 instances. The corrected run follows.

**Classification of core instances** (all 2-connected G with n ≤ 9). Classes: A = two x–y paths *avoiding z* differ by 1 or 2;
T = two paths through z do; X = only a mixed pair does.

| n | core instances | A | T only | X only | none |
|---|---|---|---|---|---|
| 6 | 6 | 6 | 0 | 0 | 0 |
| 7 | 82 | 82 | 0 | 0 | 0 |
| 8 | 902 | 902 | 0 | 0 | 0 |
| 9 | 19,296 | 19,296 | 0 | 0 | 0 |

**Every core instance is class A.** In the core, the weight-2 edge is never needed: G − z = H − e already has two x–y paths
differing by 1 or 2. The weight only matters in the reducible cases, which Lemmas 36.1, 37.1–37.3 and 38.1 dispose of.

**New target R4c (conjecture, equivalent to R3's core).** G′ is 2-connected; x, y are roots; a, b are non-adjacent non-roots of
degree 2; every other non-root has degree ≥ 3; and G′ + ab + xy is 3-connected. Then G′ has two x–y paths whose lengths differ by
1 or 2.
- This is unweighted, but has four low-degree vertices.
- The general four-low-vertex statement is false (P2.32 mode 4, e.g. `ECxo`), so the 3-connectivity of G′ + ab + xy is doing the work.
- Verified for n ≤ 9 through the core data above.

**Why this helps (heuristic, not proof).** In R4c the obstacle is no longer off-by-one weights; it is two degree-2 vertices whose
"missing" edge ab would make the graph 3-connected after adding xy. A proof could take a GHLM pair P, Q in H = G′ + ab. If neither
uses ab, done. If exactly one does, reroute that path's ab-segment through the 3-connected structure, using a fan from a to the
other path. This is a concrete swap argument to attempt.

**Status.** R3 = (reducible cases, proved modulo GHLM) + R4c (open, checked to n = 9).

**Next:** (1) test R4c on a larger family without the R3 provenance: all G′ meeting the hypotheses for n ≤ 10, generated directly,
e.g. from H with ab removed, H ranging over 2-connected graphs with min degree ≥ 3 except x, y. (2) Attempt the swap argument when
exactly one GHLM path in H uses ab.

## P2 iteration 40 (26 Dec 2026 UTC): R4c holds on a directly generated family (`r4c.py`); the swap argument is not found

**Direct test of R4c.** Generated directly, not from R3: H 2-connected, x and y roots, every other vertex of degree ≥ 3, H + xy
3-connected. ab is an edge with a, b non-roots of degree 3 in H, and G′ = H − ab is 2-connected. Check: G′ has two x–y paths whose
lengths differ by 1 or 2.

| n (= |V(H)|) | R4c instances | failures |
|---|---|---|
| 5 | 16 | 0 |
| 6 | 213 | 0 |
| 7 | 1,282 | 0 |
| 8 | 23,174 | 0 |
| 9 | 650,876 | 0 |

So R4c is well supported up to n = 9, a larger family than the R3 core of P2.39.

**Swap argument: attempted, not found.** Three auxiliary graphs, each failing:
- *GHLM on H.* It gives P and Q, but if one or both use ab the pair is not in G′. Rerouting the segment a–b of Q needs an a–b path
  avoiding the rest of Q whose length is 1 or 2 more or less than expected. 3-connectivity of H + xy gives such paths but no control of
  their lengths: the same off-by-one issue.
- *Contracting ab to a degree-4 vertex w.* GHLM applies, since w has degree 4. A path through w via a_i, a_j lifts with the same length
  (a_i-a-a_j). A path that *crosses* (via a_i, b_j) has no counterpart in G′. GHLM can return crossing pairs, so it says nothing.
- *Suppressing a and b.* GHLM applies, but each lifted path gains +1 for each suppressed vertex it uses, giving up to two off-by-ones.

All three fail for the reason recorded in P2.36: GHLM's conclusion is existential, and every local operation either creates fake paths
or shifts lengths unevenly.

**Status.** R3 ⇐ reducible cases (proved modulo GHLM) + R4c (open; 0 failures over 675,561 instances, n ≤ 9). No proof idea for R4c
beyond reproving GHLM's induction with the extra structure.

**Assessment of the strong-G line (P2.31–40).** Ten iterations have produced:
- **Data:** strong G, G2, R3, R4c and the split-case condition C1, all well supported.
- **Proved reductions:** 36.1, 37.1–37.3, 38.1, distance-1, adjacent case ⇐ R3.
- **A clear picture of the obstruction:** existential GHLM conclusions, the weight-2 boundary, off-by-one shifts.

No step has closed a gap in the main programme, and the strong-G line serves only Proposition 21 (the bounded-span family). The next
iteration should switch back to the main gaps (`erdos64-proof-status.md` §4), item 1 (mixtures of bounded pieces), and find one concrete
computable sub-question there.

## Literature check (27 Dec 2026 UTC): web search, plus arXiv after the user allowed arxiv.org

**GHLM, now read at the source** (Gao, Huo, Liu, Ma, "A unified proof of conjectures on cycle lengths in graphs", arXiv 1904.08126,
IMRN 2022).
- Their Theorem 2.1 is exactly the k = 2 rooted statement this log has used: G 2-connected, x ≠ y, every other vertex of degree ≥ 3
  ⇒ two x–y paths whose lengths are ℓ, ℓ+1 or ℓ, ℓ+2 (they also require ℓ ≥ 2). They derive it from Fan, "Distribution of cycle lengths
  in graphs", JCTB 84 (2002), Theorem 2.5.
- Their Theorem 3.1, the general k version, needs only G + xy to be 2-connected.
- So "GHLM k = 2" in P2.32–40 is a refereed result (Fan 2002 / GHLM 2022), no longer an unverified outside claim. I have not checked
  their proof.

**Two-edge statement (strong G), R3, R4c: no match found.** Searches for cycles through two prescribed edges with lengths differing by
1 or 2, and for rooted paths with an extra degree-2 vertex, turned up only:
- Bondy–Vince 1998;
- Fan 2002;
- a remark in arXiv 1508.07912: in 2-connected bipartite graphs with min degree ≥ k + 1, every edge lies on k admissible cycles.

The single-edge version for bipartite graphs is known; the two-edge version appears to be new.

**Erdős–Gyárfás itself: recent preprints** (unrefereed, abstracts read only):
- Carr, arXiv 2605.22844: minimal counterexamples are "predominantly cubic". Degree ≥ 4 vertices form an independent set (Markström),
  every vertex is adjacent to a degree-3 vertex, and ≥ 4/7 of vertices have degree 3.
- arXiv 2609.28594: in a minimal counterexample, more than 2/3 of vertices have degree 3. It is biconnected or a 1-clique-sum of two
  biconnected graphs. The conjecture is verified for all graphs up to 40 vertices, bipartite graphs up to 66, and cubic graphs up to 48.
- arXiv 2609.04686: any counterexample has ≥ 24 vertices, and it corrects an Exoo construction.
- arXiv 2610.26403: projective-plane cubic graphs of large edge-width (3-connected cubic planar graphs were already known).

These bear on gap 2 (degree ≥ 4) and gap 3 (middle range), but none closes them. The project's figure "every graph on at most 65
vertices" (status §3) should be re-checked against these: 2609.28594 states 40 for general graphs.

## P2 iteration 41 (27 Dec 2026 UTC): back to gap 1, profile reducibility of 3-edge-cut pieces (`red3.py`)

**Lemma 41.1 (profile replacement; proved).**
- *Setup.* Let G be a minimal counterexample (min degree ≥ 3, no power-of-two cycle, |V| + |E| minimal). Let {e₁, e₂, e₃} be an edge
  cut with independent edges, splitting G into X and a piece Y. The edge e_i lands on t_i ∈ Y. Define the **profile** of Y as
  S_ij = {lengths of t_i–t_j paths inside Y}, with S_ij = {0} if t_i = t_j.
- *Claim.* Suppose there is a piece Y′ with fewer vertices (or fewer edges) and attachment points t′₁, t′₂, t′₃ (repeats allowed) such
  that: Y′ has no power-of-two cycle; every vertex of Y′ has degree ≥ 3 once attachments are counted; and S′_ij ⊆ S_ij for all pairs
  (after some matching of the cut edges). Then G is not minimal.
- *Proof.* G′ = X ∪ Y′ (plus the cut edges) has min degree ≥ 3 and is smaller. A cycle of G′ lies in X (a cycle of G), lies in Y′
  (not a power of two), or crosses the cut using exactly two cut edges, e_i and e_j. A crossing cycle has length
  |X-path| + s′ + 2 with s′ ∈ S′_ij ⊆ S_ij, which is the length of a crossing cycle of G. So G′ has no power-of-two cycle either. ∎
- The same works for 2-edge cuts with one pair. This is the general form of the project's "replacement rules".

**Small pieces barely exist.** Cubic 3-terminal pieces are exactly Y = H − y for H a 3-connected cubic graph. Over all H with n ≤ 14,
the pieces Y with no internal power-of-two cycle number:
- 4 with 7 vertices (from two graphs at n = 8), with profiles like {2, …, 6} for every pair;
- none from n = 6, 10, 12, 14.

**The reducer library is empty below about 10 vertices.** Reducers must avoid 4-cycles yet have degree ≥ 3 apart from at most three
attachment slots. With n ≤ 6 that forces ≥ (3n − 3)/2 edges, more than a C4-free graph on n vertices can have; e.g. n = 6 needs 8 edges,
but the maximum is 7. The only library pieces up to 6 vertices are the single vertex (profile {0}) and the triangle ({1, 2}). Neither
reduces any real piece, so all 4 pieces above are irreducible against this library. As with a Moore bound, useful reducers need roughly
≥ 10 vertices.

**What this means for gap 1.** Lemma 41.1 makes the question computable: a 3-edge-cut piece of bounded size in a minimal counterexample
must be profile-irreducible. But both pieces and reducers live among C4-free, C8-free graphs with ≥ ~10–20 vertices, so a meaningful
test needs a faster tool:
- C code;
- pieces Y = H − y from girth-≥ 5 cubic H with n up to ~20–22, keeping those with no internal 8- or 16-cycles;
- a reducer library from C4-free graphs with ≤ |Y| − 1 vertices and the degree condition.

The question is whether irreducible pieces are rare or structured, which would bound the pieces Theorem B (status §3) can produce.

**Status.** One proved, general replacement lemma (41.1). The computation is set up but only reaches trivial sizes in Python.

**Next:** write `red3.c` (path-length profiles as bitmasks, cycle check for {4, 8, 16}). Generate H with `geng -ctf -d3 -D3` (girth ≥ 5)
for n = 16–20. Keep pieces Y = H − y without internal 8-cycles, and test profile domination among those pieces themselves (a smaller
piece Y′ = H′ − y′ dominating Y), before building a general reducer library.

## P2 iteration 42 (27 Dec 2026 UTC): cubic 3-terminal pieces without power-of-two cycles are very rare (`red3.c`)

**Tool.** `red3.c` reads cubic graphs H (graph6), and for every vertex y tests whether Y = H − y has an internal cycle of length 4, 8
or 16. For survivors it prints the profile (bitmasks of t_i–t_j path lengths inside Y; terminals t_i = N(y)). H ranges over *all*
connected cubic graphs (`geng -c -d3 -D3`); Y may contain triangles, and H may contain 4-cycles through y. A first run restricted H to
girth ≥ 5 and found nothing, wrongly excluding pieces whose 4-cycles all pass through y.

| n(H) | 8 | 10 | 12 | 14 | 16 | 18 | 20 | 22 |
|---|---|---|---|---|---|---|---|---|
| pieces with no internal 4-, 8- or 16-cycle | 4 | 0 | 0 | 0 | 1 | 0 | 0 | running |

- n = 8: two graphs, `GCZJd_` and `GCY^B_`; profiles {3..6, 2..6, 2..6} and {2..6, 2..6, 2..6}. This matches `red3.py` (P2.41).
- n = 16: one piece with 15 vertices, profile {5..14, 3..14, 3..14}. Every pair's lengths form a full interval.

**Domination (Lemma 41.1).** The 7-vertex pieces do not dominate the 15-vertex piece: each 7-vertex profile has two pairs containing
length 2, while the 15-vertex piece has minimum length 3 on every pair. Otherwise one of them would dominate. No reduction among the
pieces found so far.

**Observation (proved, elementary): what an interval profile forbids outside.** Suppose a piece's pair {i, j} has profile containing
the full interval [a, b]. Then G cannot have an X-path between the X-ends of e_i and e_j of length L with L + 2 + a ≤ 2ᵏ ≤ L + 2 + b
for any k. For the 15-vertex piece, b − a = 11 or 9. So every X-path between exits avoids windows of length about 10 below each power
of two. This is exactly the obstacle noted in `erdos64-proof-status.md` §4: the piece forces outside paths to avoid windows near 2ᵏ,
but nothing bounds k.

**Status.** Pieces of 3-edge cuts in cubic counterexamples are extremely sparse at small size: 5 pieces from all cubic H with
n ≤ 20. Profiles are long intervals, so the profile replacement lemma reduces a piece only if a smaller power-of-two-free piece has
profiles inside those intervals. Among cubic pieces none exists so far. Non-cubic reducers, with degree ≥ 4 vertices, might help.

**Next:** record the n = 22 count when the run finishes (7.5 million cubic graphs). Then test whether non-cubic reducers exist:
small C4- and C8-free graphs with degree ≥ 3 counting attachments, whose profiles fit inside {5..14, 3..14, 3..14} or the n = 22
profiles. Such a reducer would show the 15-vertex piece cannot occur in a minimal counterexample.
