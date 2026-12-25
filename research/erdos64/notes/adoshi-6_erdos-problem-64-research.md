# Erdos Problem #64 (Erdos-Gyarfas Conjecture) Research Repository

This repository consolidates the unified manuscript, Lean 4 formalizations, companion research notes (Notes 1-7), public problem statements, and computational verification scripts for **Erdos Problem #64 (Erdos-Gyarfas Conjecture, 1995)**:

> Every finite simple graph $G$ with minimum degree $\delta(G) \ge 3$ contains a simple cycle of length $2^k$ for some integer $k \ge 2$.

## Repository Layout

```text
erdos-problem-64-research/
├── README.md                              # Overview, proved theorems, and verification commands
├── RESEARCH_STATUS.md                     # Exact open gaps and complete log of falsified approaches
├── paper/
│   ├── erdos_gyarfas_master_paper.tex     # Unified 22-page amsart manuscript (Theorems 1-4, Propositions 1-11)
│   └── erdos_gyarfas_master_paper.pdf     # Compiled PDF (0 LaTeX errors)
├── lean/
│   ├── ErdosGyarfasReductions.lean        # 32 kernel-verified theorems (Lean 4.37.0-rc2, 0 sorry, 0 warnings)
│   ├── BacktrackBridge.lean               # Meet-in-the-middle backward bridge B1-B5 (0 sorry, 0 warnings)
│   └── CyclicSylow2.lean                  # Metabelian cyclic Sylow-2 Cayley core (Prop 11, 0 sorry, 0 warnings)
├── docs/
│   ├── CLAIM_LEDGER.md                    # Complete novelty classification and literature cross-check
│   ├── TRANSFER_TEST.md                   # 4-question transfer audit of Propositions 5, 6, and 11
│   └── MATHOVERFLOW_PUBLIC_QUESTIONS.md   # Ready-to-post MathOverflow / Erdos Problems forum questions
├── notes/                                 # Standalone companion notes (papers, scripts, JSON data, LRAT logs)
│   ├── note1-3core-critical-girth/        # Note 1: Cubic density and 3-core critical girth
│   ├── note2-2degenerate-density/         # Note 2: 2-degenerate power-of-2 density & LRAT audits
│   ├── note3-dyadic-delay-gadgets/        # Note 3: Dyadic delay & 2-/3-attachment cubic gadgets
│   ├── note4-cubic-expanders-pow2/        # Note 4: Cubic expanders and power-of-2 cycles
│   ├── note5-cubic-expanders-even/        # Note 5: Cubic expanders and even cycles
│   ├── note6-high-girth-cubic/            # Note 6: High-girth r-regular graphs (Theorem 1 constants)
│   └── note7-cut-obstructions/            # Note 7: Cut certificates, traps, and n <= 15 classification
└── scripts/                               # Computational experiments and proofs, grouped by track
    ├── treewidth/                         # tw <= 3 closure proofs, tw = 4 tubes, rung/series closure
    ├── cayley/                            # Normal-Sylow-2, metabelian, dihedral, Frobenius, honeycomb
    ├── spectral_and_barriers/             # IC3 shift impossibility, Hashimoto-Ihara, Gap 1 barrier, Z3/SAT
    ├── backdoors_and_atlas/               # Backdoors 1-3, M1 xor M2, LP ear test, transversals, atlas
    ├── bottlenecks_and_reconfig/          # C4/C8-free bottleneck proof, path reconfig, top-2 solidity
    ├── overnight_tracks/                  # Tracks 1-6, B4', Posa rotations, 2-factors, Candidate 1-5 audits
    └── gpu_search/                        # GPU voltage-lift daemons and mixed-degree hunts
```

## Summary of Unconditionally Proved Results

All theorems below are proved in [paper/erdos_gyarfas_master_paper.pdf](paper/erdos_gyarfas_master_paper.pdf), with their algebraic and combinatorial cores formally verified in [lean/ErdosGyarfasReductions.lean](lean/ErdosGyarfasReductions.lean) and [lean/BacktrackBridge.lean](lean/BacktrackBridge.lean):

| Result | Scope | Key Statement |
| :--- | :--- | :--- |
| **Theorem 1** | High-girth $r$-regular ($r \ge 3$) | For $n \ge n_0 > 2^{10^{17}}$ and $\operatorname{girth}(G) > C_0(\log_2\log_2 n)^3$, $G$ contains $\Omega(\operatorname{girth}(G))$ power-of-2 cycles. |
| **Proposition 1** | $3$-connected cubic | Three-escape theorem from any $C_3, C_5, C_6, C_7$ to any target set $Y$ ($|Y| \ge 3$). |
| **Proposition 2** | High-girth $r$-regular (non-asymptotic) | Zero-constant Hashimoto-Ihara trace forces $C_{2^k}$ whenever $\operatorname{girth}(G) > 2^{k-1}$ and $n \le \frac{1}{2}(r-1)^{2^{k-1}} + 1$. |
| **Theorem 2** | Small cuts & parity | Unconditional $2$-edge-cut certificates, bipartite parity exclusion, ring implication, odd-left-endpoint exclusion, and $\operatorname{tw}(G) \ge 4$ for $3$-connected girth-$\ge 5$ cubic graphs. |
| **Theorem 3 & Prop 3** | Mixed-degree $\delta \ge 3$ | Hub-overload bound, elimination of $C_3, K_{1,3}$, paw components of $G[L]$, $K_2$-triangle $2$-degenerate quotient, and $C_5$-skeleton acyclic Type-2 structure. |
| **Proposition 4** | Even-order cubic Cayley & toroidal | All Abelian-by-$C_2$ cubic Cayley graphs, all-hexagonal toroidal cubic graphs, and all Type-II metabelian cubic Cayley graphs contain $C_4, C_8,$ or $C_{16}$. Includes the Relativization Barrier for $P_{\ge 8}$ and $P_{\ge 16}$. |
| **Proposition 5** | Treewidth $\le 3$ cubic | Every $2$-connected cubic graph with $\operatorname{tw}(G) \le 3$ contains $C_4, C_8, C_{16},$ or $C_{32}$ (Lean Theorems 20-23). |
| **Proposition 6** | Normal-Sylow-2 cubic Cayley | Every connected cubic Cayley graph on any finite group with $P_2 \trianglelefteq \Gamma$ contains $C_{2^k}$ ($k \ge 2$, Lean Theorem 26). |
| **Proposition 7** | Bipartite $4$-attachment & bottlenecks | $2+2$ terminal split (Lean Theorem 25), $|N_3(x)| \ge 8, |B_3(x)| \ge 18$, and $\operatorname{diam}(B) \le \frac{9}{46}n + 9$ for girth $\ge 10$ (Lean Theorem 27). |
| **Proposition 8** | Generalized dihedral Cayley | Every connected cubic Cayley graph on $\operatorname{Dih}(A) = A \rtimes \mathbb{Z}_2$ contains $C_4, C_8,$ or $C_{16}$ via word $W_{16}$ (Lean Theorem 29). |
| **Proposition 9** | Type-II Frobenius $O \rtimes P_2$ & pocket quotients | Type-II Frobenius cubic Cayley graphs contain $C_4$ (Lean Theorem 30) or $C_{\operatorname{ord}(b)}$; pocket-quotient doubling lifts to $C_{2^k}$ (Lean Theorem 28). |
| **Proposition 10** | $K_5$-minor-free, $\{C_4,C_8\}$-free bottleneck, rung-$\operatorname{tw} 4$ | (1) Every $3$-connected $K_5$-minor-free cubic graph contains $C_{2^m}$ ($2 \le m \le 7$); (2) no $5$ consecutive BFS layers of size $4$ exist in any $\{C_4,C_8\}$-free bipartite cubic graph; (3) gluing two rung-generated $4$-attachment cubic gadgets forces $C_4, C_8, C_{16},$ or $C_{32}$. |
| **Proposition 11** | Metabelian cyclic-Sylow-2 Cayley | Every connected cubic Cayley graph on any finite group $\Gamma = O \rtimes C_{2^m}$ ($O$ finite abelian of odd order, $m \ge 1$) contains $C_4, C_8, C_{16}, C_{2^m},$ or $C_{2^{m+1}}$ (zero girth condition, kernel-verified in `lean/CyclicSylow2.lean`). |
| **Lean Theorem 31** | Spectral-predicate barrier | `shift_closed_cannot_imply_mersenne`: no nonempty predicate closed under arbitrary $+0/+1$ shifts implies a Mersenne hit. |
| **Theorem 4** | Master Reduction | Reduces any minimal counterexample to three explicit non-bipartite open regimes ($\operatorname{tw} \ge 4$ for cubic). |

## Open Gaps

All three general regimes remain open in full generality ($\operatorname{tw}(G) \ge 4$ and short girth $3 \le g \le C_0(\log_2\log_2 n)^3$). See [RESEARCH_STATUS.md](RESEARCH_STATUS.md) for the exact open statements and the full record of falsified conjectures.

## Verification Commands

### Lean 4 (zero external dependencies, tested on Lean 4.37.0-rc2)
```bash
lean lean/ErdosGyarfasReductions.lean
lean lean/BacktrackBridge.lean
lean lean/CyclicSylow2.lean
```

### Master Paper PDF
```bash
cd paper
pdflatex -interaction=nonstopmode erdos_gyarfas_master_paper.tex
pdflatex -interaction=nonstopmode erdos_gyarfas_master_paper.tex
```

### Key C++ / Python Proofs
```bash
# Proposition 10(2): {C_4, C_8}-free bipartite cubic 5-layer width-4 impossibility
g++ -O3 scripts/bottlenecks_and_reconfig/prove_c4c8_bottleneck_cpp.cpp -o prove_bottleneck && ./prove_bottleneck

# Proposition 10(3): Rung-generated 4-attachment cubic gadget closure
python3 scripts/treewidth/test_tw4_series_closure.py

# IC3 spectral-predicate search & shift-closure impossibility witness
python3 scripts/spectral_and_barriers/ic3_spectral_predicate_search.py
```
