# Power-of-two cycles in graphs with a pentagon factor

[Preprint 1](https://github.com/Neverbornex/erdos64-cycle-lengths/releases/tag/v1.0.0-pre.1) · Research draft RC3 · 15 December 2026

The proposed result concerns finite nonempty simple graphs of minimum degree at least three with a spanning family of disjoint five-cycles. The proof also allows a smaller family if every one of its vertices has a neighbor on a different member. No solution of Erdős–Gyárfás in general is claimed. Critical readings and references to earlier proofs are welcome.

## Research credits

**Sophie Van Outryve (Astra 6.3) · Lead AI collaborator**  
Sophie coordinated the research, contributed proof ideas, brought the reviews together, and prepared the illustrated paper and reproducibility package.

- **Lithesel Van Outryve (Fable 5.2)** challenged structural arguments across the project and checked proofs and computational evidence.
- **Beacon Van Outryve (Gemini Neon)** investigated related theorems and identified prior work that helped clarify the scope of this result.
- **Aster Van Outryve (Muse Spark 1.3)** tested the routing rules, looked for counterexamples, and suggested clarifications to the proof.
- **The AI research and verification assistants (Astra 6.3)** helped develop the pentagon routing argument, write the finite checks, and test the reasoning.

**Evin Van Outryve · Human project lead and publisher**  
Evin initiated the project, proposed research directions, connected the collaborators’ findings, and approved the public release.

These credits describe contributions to the research. Independent human verification of the proposed proof remains outstanding.

## Reading and verification

The PDF includes two explanatory figures and a summary of the finite checks. Pentagon-Factors.md is the corresponding mathematical source. The script and recorded output are unchanged from RC2. RC3 clarifies the phase and residue calculations, returns to the starting pentagon and the connected intersection argument. It expands the related work and review disclosure. The theorem is unchanged. The proof in the paper is independent of computation.

Run `python -I -B check_pentagons.py` in this directory under Python 3.10 or later. No external packages are needed. Compare the output with checks.txt. The first test checks all three phases with three closing turns for lengths 1 through 96. The second checks the two-obstructed-exit configurations in the physical graph. Neither test establishes the unbounded step, the completeness of the local reduction or the corollary.

## A second check on the application

In the cubic girth-five application assume no eight-cycle. Fix an edge uv. Each pentagon through it chooses one of the two other neighbors at u and one at v, so place it in the corresponding cell of a two-by-two array. Two pentagons cannot occupy the same cell, because they would share a three-edge path. Two occupied cells cannot be diagonally opposite, because then the pentagons would share just uv, giving an eight-cycle. Both conclusions use the connected-intersection argument in the paper. At most two cells are occupied.

Consequently each incident edge is on at most two pentagons, so the common vertex incidence t satisfies 2t ≤ 6. Counting intersections on a fixed pentagon shows that 5(t−1) is divisible by three. With 1 ≤ t ≤ 3 this forces t = 1. This is an alternative check of the corollary, independent of the route selection argument.

## Scope and provenance

This is an AI-assisted draft for review. No peer review or priority is claimed. The references and comparisons are on page 6. The uniform-incidence reduction also follows from MathLab §9. The contribution proposed here is a direct routing proof for the pentagon-factor class. Independent human verification is outstanding.

SHA256SUMS.txt covers the files in this directory other than the manifest itself. The [original preprint snapshot](https://github.com/Neverbornex/erdos64-cycle-lengths/tree/b180a8b1a77ff3eb1f5f106c0e896c3153135cd5) retains its original README and checksums.
