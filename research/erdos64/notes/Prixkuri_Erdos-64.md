# Erdős-64

**Research archive · 研究归档** · [Erdős Problem 64](https://www.erdosproblems.com/64) · [English contents](docs/index.en.md) · [中文目录](docs/index.zh.md)

Does every nonempty finite simple graph of minimum degree at least three contain a **simple cycle of length $2^k$** for some integer $k\ge2$? This archive collects partial results on the Erdős–Gyárfás conjecture. **The general question is not settled by this work.** The research project has ended.

每个最小度至少三的非空有限简单图，是否都有一条长度恰为 $2^k$、$k\ge2$ 的**简单圈**？这里归档 Erdős–Gyárfás 猜想的阶段成果。**本项目未解决一般猜想，也未构造反例。** 项目研究已结束。

| What to read · 阅读入口 | English | 中文 |
| --- | --- | --- |
| Selected results and proofs · 早期成果概览 | [Overview](docs/results.en.md) | [阶段成果与证明](docs/results.zh.md) |
| §§1–6.94 · 14 chapters and supplements · 14 章主文与补充结果 | [Chapter guide](docs/index.en.md) | [分节目录](docs/index.zh.md) |
| 469 technical notes · 469 份专题材料 | [Catalogue and 148 English translations](docs/library.en.md) | [469 篇中文全文与证明状态](docs/library.zh.md) |
| Theorem 4 · 定理 4 | [Detailed proof](docs/theorem-4.en.md) | [完整证明](docs/theorem-4.zh.md) |
| Edge avoidance, switches and planar completions · 避边、换路与平面补全 | [Structural results](docs/structural-results.en.md) | [结构结果与证明](docs/structural-results.zh.md) |
| What is proved in Lean · 形式化范围 | [Hypotheses and limits](docs/lean.en.md) | [命题与边界](docs/lean.zh.md) |
| Correspondence with the text · 正文与 Lean 的忠实性核对 | [Statements, assumptions and gaps](docs/fidelity.en.md) | [逐项核对与 Lean 实际类型](docs/fidelity.zh.md) |
| 79 selected declarations · 79 条代表性声明 | [Source lines and axioms](docs/declarations.en.md) | [源码与公理依赖](docs/declarations.zh.md) |
| Constructions and finite searches · 构造与有限搜索 | [Reproduction guide](docs/computations.en.md) | [计算复核指南](docs/computations.zh.md) |

The main chapters and verification guides are bilingual. The [catalogue](docs/library.en.md#lean-notes) distinguishes verified statements, corollaries and partial formalizations. N149–N469 link to the Chinese originals.

主文和复核指南均有中英文版。N001–N148 有完整英译，N149–N469 保留中文全文。[按证明状态查找](docs/library.zh.md#lean-notes)可区分已证主命题、直接推论与部分形式化。

## Main results and their evidence · 主要结果与核验状态

A counterexample would have minimum degree at least three and no power-of-two cycle. Unless a class is specified, minimum order refers to **all** such graphs. Each proof status applies only to the statement indicated. The [full scope table](docs/lean.en.md) gives the quantifiers and separates additional written conclusions.

下表中的反例指最小度至少三且没有幂长简单圈的图。除非明确限定图类，最小阶均在**全部**此类反例中取。证明状态只适用于对应命题，具体假设及未形式化的加强见[完整对照表](docs/lean.zh.md)。

| Section | English | 中文 |
| --- | --- | --- |
| [§§1–3](docs/chapters/short-cycles.en.md) | **Partial Lean.** Half-girth path coverage, pentagon covers, and cubic graphs with every edge on a hexagon. Several local steps and finite classifications are checked. | **部分 Lean。** [半围长路覆盖、五圈覆盖、三正则图每条边都在六圈上](docs/chapters/short-cycles.zh.md)的全图结论还用到书面论证。 |
| [Theorem 4](lean/Erdos64/TheoremFour.lean) | **Lean.** For $n\ge2^{2^{400}}$, even girth above $10^6\log_2\log_2 n$ suffices, without a degree cap. | **Lean 已证。** [定理 4](docs/theorem-4.zh.md)允许短奇圈，最大度不限，阶数及偶围长门槛如左。 |
| [§4.5](lean/checks/section45/Paper45.lean) | **Lean.** A fixed ordinary-girth threshold suffices. Every counterexample has linearly many vertex-disjoint cycles of bounded length. | **Lean 已证。** [固定普通围长门槛与反例中线性多个点不交短圈](docs/chapters/girth.zh.md)。辅助的指定长度构造另有额外前提。 |
| [§§4.6–4.8](docs/chapters/girth.en.md) | **Partial Lean.** An absolute even-girth threshold, linear packing of small thetas and deletion to treewidth two still use written or finite arguments. | **部分 Lean。** [固定偶围长、线性打包小 theta、删点到树宽二](docs/chapters/girth.zh.md)的完整结论还需书面或计算步骤。 |
| [§5](docs/chapters/constructions.en.md) | **Computation and partial Lean.** Cubic constructions give $f(5)\le370$, $f(6)\le8862$. Lean checks cubicity and a 64-cycle for the 370-vertex graph. | **计算与部分 Lean。** [三张构造](docs/chapters/constructions.zh.md)的禁长范围由程序和书面证明核查。370 点的最优性限于指定底图和部件库。 |
| [§§6.8–6.12](docs/chapters/separators.en.md) | **Lean for specified statements.** Bipartite reduction, strict neighborhood expansion, prescribed path lengths and small shores. Other variants are partial. | **指定命题已有 Lean 证明。** [二部降阶与严格邻域界](docs/chapters/reductions.zh.md)、[指定端点路长与小岸](docs/chapters/separators.zh.md)。其余推广逐项列出。 |
| [§6.13](lean/Erdos64/CycleDeletion.lean) | **Lean.** In a connected graph of minimum degree at least three, edge-disjoint simple cycles can avoid a prescribed edge and have power-of-two **total** length. | **Lean 已证。** [避开指定边的边不交圈族](docs/chapters/separators.zh.md)的**总长**可取二次幂，圈族可以含多个圈。 |
| [§§6.14–6.16](docs/chapters/factors.en.md) | **Lean for specified bounds.** If every odd cycle of a minimum counterexample goes through $x$ and all other vertices are cubic, $d(x)\ge12$. The support at equality is a 10-cycle and an isolated edge. | **指定界已有 Lean 证明。** [奇圈横截点度数和取等结构](docs/chapters/factors.zh.md)。另有一个高度点时 Lean 证明下界 11，书面结果提高到 13。 |
| [§§6.17–6.18](docs/chapters/factors.en.md) | **Lean for main results.** Induced odd-cycle packings from the 2-factor deficit, and a power cycle for matched thetas of order at most seven. | **主命题已有 Lean 证明。** [生成二因子、诱导奇圈打包、小 theta 混接](docs/chapters/factors.zh.md)。混合类型的对数阶长度上界另用书面论证。 |
| [§6.19](docs/lean.en.md) | **Lean for four exact intervals.** With short-cycle density and specified expansion, every even length in the corresponding window occurs. The critical four-dimensional case is partial. | **四类精确区间已用 Lean 证明。** [扩张条件、度数矩与区间端点](docs/lean.zh.md)。四维临界情形只完成部分估计。 |
| [§6.20 onwards](docs/index.en.md) | **Written or computer-assisted.** Some planar ingredients are in Lean. Further topics include symmetry, matchings, separators, degree bounds and two-terminal networks. | **书面或计算机辅助。** [平面图的部分引理已用 Lean 证明](docs/chapters/expansion.zh.md)。[对称性、匹配、小割、度数、两端网络及补充结果](docs/index.zh.md)未声明整项形式化。 |

## Reproducing the checks · 复核方法

The [Lean package](lean) pins Lean 4.24.0 and its dependencies. From the repository root, with Git and a Lean toolchain manager installed, run the following commands. The first build needs access to the pinned dependencies. For the separate computations use the [reproduction guide](docs/computations.en.md).

[Lean 工程](lean)使用 Lean 4.24.0 和锁定的依赖版本。从仓库根目录运行下列命令，首次构建需要取得对应依赖。计算程序另按[复核指南](docs/computations.zh.md)运行。

~~~sh
cd lean
lake exe cache get
lake build Erdos64
lake env lean checks/section45/Paper45.lean
lake env lean checks/Archive.lean
lake env lean checks/Statements.lean
~~~

The [archive check](lean/checks/Archive.lean) traversed 14,531 theorem constants across 357 project modules and 30 Jordan modules, including private and generated constants. Among the 79 detailed entries, 68 use only standard axioms or a subset of them, and 11 additionally use native evaluation. The aggregate check found no `sorryAx`. Counts of constants include intermediate lemmas and generated declarations.

[归档检查](lean/checks/Archive.lean)追踪了 357 个项目模块和 30 个 Jordan 模块的 14,531 个定理常量，包含私有和自动生成的声明。79 条逐项列出的声明中，68 条只使用标准公理或其子集，11 条还依赖原生计算。全库依赖中未发现 `sorryAx`。常量数包含中间引理及自动生成项，不能据此计算独立数学成果的数量。

## Sources and acknowledgments · 来源与致谢

- The fixed ordinary-girth result also has a [preprint](https://doi.org/10.5281/zenodo.24635956) and a [separate Lean repository](https://github.com/Prixkuri/fixed-girth-power-cycles). 固定普通围长工作另有公开预印本与独立 Lean 仓库。
- Adapted Liu–Montgomery sources retain their [notices and Apache 2.0 license](lean/Erdos64/LiuMontgomery/LICENSE). The Jordan modules retain their [EPFL–LARA provenance and license](lean/vendor/jordan/README.md). 两处移植均保留来源与许可。
- The argument in [PlanarWinding](lean/Erdos64/PlanarWinding.lean) draws on [Tau Ceti's plane separation development](https://github.com/TauCetiProject/TauCeti/blob/cd41bffcb343151b3e58c89392e206b11fe78c1c/TauCeti/Analysis/Complex/PlaneSeparation/Basic.lean). 平面分隔的分段延拓论证参考该公开实现。
- The 620-vertex base is from [House of Graphs](https://houseofgraphs.org/data/cages/k3_g15_n620.g6). Other external results and data are cited where used. 620 点底图来自该图目录，其余文献与数据在相应条目就近标注。
