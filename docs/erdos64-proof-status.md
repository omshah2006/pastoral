# Erdős–Gyárfás (Erdős #64): how far erdos64 is from a proof

24 December 2026. **The conjecture is not proved here.** This note records why the project's findings do not
combine into a proof, one small lemma, and what would have to be shown.

## 1. The findings for arbitrary L cannot finish the proof

Many findings are proved for an arbitrary set L of forbidden cycle lengths, assuming G is key-minimal
(`GapMap.KeyMin`: least order, then least size, then greatest sum of squared degrees).

**Proposition.** Let L' = {4, 16, 32, 64, ...}, the powers of two without 8. The Petersen graph has minimum degree 3,
has no cycle with length in L', and is key-minimal for L'.

*Proof.* Its cycle lengths are 5, 6, 8 and 9. A graph on n ≤ 9 vertices with minimum degree 3 has at least 3n/2 edges.
The most edges a C4-free graph can have on 4, ..., 9 vertices is 4, 6, 7, 9, 11, 13, always fewer than 3n/2. So every
smaller graph of minimum degree 3 has a 4-cycle, and 4 is in L'. On 10 vertices minimum degree 3 needs at least 15
edges. The Petersen graph has exactly 15, and every graph attaining that is cubic, so the last tie-break is equal. ∎

So the Petersen graph satisfies every finding proved for arbitrary L, including those that also assume 4 ∈ L or that
all elements of L are even. Those findings can never contradict each other. A proof must use 8 being forbidden.

The same happens at 16. Markström's four cubic graphs on 24 vertices contain no power-of-two cycle except 16.
García's result (no {4,8}-free graph of minimum degree 3 below 24 vertices) makes them key-minimal for the powers of
two without 16. More generally, for each K there are cubic graphs of girth above 2^K, so there is a key-minimal
graph for {4, ..., 2^K}. An argument for arbitrary L that only ever uses lengths up to a fixed bound fails.

This does not cover findings stated only for L = all powers of two. Those are consistent as far as anyone knows, but
I have no proof that they must be.

Checked: spectra by exhaustive cycle enumeration; C4-free edge maxima by separate backtracking for n ≤ 7; no C4-free
graph of minimum degree 3 for n ≤ 9 by nauty geng. The values 11 and 13 for n = 8, 9 are the known ones.

## 2. An exchange lemma for the forced cycles

In a minimum-order counterexample, every edge e in no triangle lies on a cycle C of length 2^k + 1, k ≥ 2 (contract e;
this is already in the project).

A *switch* on C replaces a segment by another path with the same ends and otherwise off C, changing the length by d ≠ 0.
Call a family of switches independent if any subset can be made at once and leaves a simple cycle.

**Lemma.** For each D there is M(D) such that the following is impossible: C has an independent family of switches with
|d| ≤ D in which the values of d occurring at least M(D) times include both signs and have gcd 1.

*Proof.* A finite set of integers with both signs and gcd 1 generates all of ℤ using nonnegative combinations, so −1 is
such a combination. There are finitely many such sets in [−D, D]; let M(D) be the largest number of copies needed.
Making those switches turns C into a cycle of length 2^k. ∎

So each forced cycle is one-sided almost everywhere it can be rerouted locally: nearly all its local switches lengthen
it, or nearly all shorten it, or they share a common factor. This is weak, because it says nothing where there are no
short cycles to switch on. I have not found the lemma in the project's findings and have not searched for it elsewhere.

## 3. What outside work adds

All unrefereed. I read the statements and most of the arguments for the second and third, but did not verify them.

- Girth above a fixed constant forces a power-of-two cycle. Archive Prixkuri/Erdos-64 reports a Lean proof;
  tunaovul/erdos64-large-girth has a written one.
- Large bridgeless cubic graphs with edge expansion at least n^(-1/20) have one (tunaovul, EXPANDERS.md, Theorem A).
  Bridgeless cubic counterexamples therefore split into bounded pieces after few edge deletions (Theorem B).
- Large connected cubic graphs where short cycles separate every edge from every other have one (RAILS.md, Theorem C).
- Every graph on at most 65 vertices has one (computer-assisted, as recorded in the project; v1.0 covers 60).

## 4. What is still missing

1. Large cubic graphs that mix the extremes: bounded pieces joined by few edges, with some edges that short cycles do
   not separate.
2. Counterexamples with vertices of degree 4 or more. The project has not reduced these to the cubic case.
3. The middle range. The asymptotic theorems hold beyond constants that are not computed, and the searches stop at 65.
   Even a solution to 1 and 2 leaves a finite but unreachable range unless the constants become explicit.

Item 1 is where minimality could help most: Theorem B supplies pieces with small boundary, and the project's
replacement rules (F83, F96, F111, F147) act on such pieces. The obstacle I hit is that a replacement only forces a path outside the
piece of length about 2^k, with no bound on k in terms of the piece, so rerouting inside the piece cannot reach 2^(k+1).
