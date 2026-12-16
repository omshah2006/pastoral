# Verdict rule: recommendation

Status: proposal to decide on. No engine code has changed. The simulations behind every number here are throwaway scripts outside the repo (see [Reproducing](#reproducing-the-numbers)).

This document recommends the statistical rule the engine should use to call a hypothesis **supported**, **refuted** or **inconclusive**, and to turn a supported result into an **established** finding. It is written so that the decision can be made, and the change implemented, from this file alone.

---

## 1. Summary

### What is wrong today

The current rule is in `verdicts.decide` and `Engine._decide`. Its structure is sound: a pre-registered minimum effect, two independent stages (discovery, then replication on fresh seeds), and a refutation test against the minimum effect. Its stated error rates are not its real ones, and it loses most true effects when seed noise is large.

1. **Repeated testing inflates both error rates, silently.** The engine re-tests at the same thresholds after every batch of 5 seeds. With 4 looks (5 → 20 seeds), one stage's real false-positive rate is **6.3%**, not the nominal 2.5% (one-sided). Its false-refutation rate at a true effect of exactly `min_effect` is **11.7%**, not 5%. Both grow with `max_seeds`: with 12 looks (to 60 seeds) the false-positive rate is 10.4%.
2. **False negatives are high when noise is high.** Let σ be the seed-to-seed standard deviation of one arm and δ = `min_effect`. At σ = 2δ, which is common for fine-tuning and RL, **52%** of true effects of 1.5δ are never established. Most end up parked or fail replication.
3. **Raising `max_seeds` buys power by spending false positives.** At σ = 2δ with `max_seeds` = 90, false negatives drop to 9.9%. The false-positive rate rises to 0.66%, 9.6% of half-size effects get established, and 4.4% of true 1.5δ effects are permanently refuted.
4. **Doubt reverts true findings.** A Doubt retest reverts anything not re-supported. At σ = 2δ it reverts a true 1.5δ improvement **30%** of the time, and repeated Doubts will eventually revert any finding.
5. **Budget exhaustion during replication closes the hypothesis**, which is a permanent negative caused by bookkeeping.

The end-to-end false-positive rate at zero true effect is already low (0–0.4%), because two independent stages must both pass. The main problems are therefore calibration (the numbers are not what they claim, and change with the schedule) and false negatives.

### Recommended rule (one paragraph)

Keep the two-stage, minimum-effect design. In each stage, run a **paired t-test** on the per-seed differences with **group-sequential boundaries** (Lan–DeMets, Pocock-type spending), so that each stage's error rates are exact at any number of looks:

- **Supported** when the one-sided p-value against zero is below that look's boundary *and* the estimate is at least δ.
- **Refuted** when the one-sided test of "effect ≥ δ" rejects at that look's boundary.

Spend α = 0.05 in discovery, α = 0.025 in replication, and α_R = 0.05 for refutation. **Plan the seed cap from measured noise**, so that a true 1.5δ effect is established about 95% of the time. **Revert on Doubt only when the retest refutes.**

### Headline numbers

Normal noise, uncorrelated arms. The paired-correlation, heavy-tailed, skewed and unequal-variance results are in §4.

| σ/δ | Rule | FPR (θ = 0) | Established at θ = 0.5δ | FNR (θ = 1.5δ) | Refuted when θ = 0 | Seeds/arm (θ = 0 / 1.5δ) |
|---|---|---|---|---|---|---|
| 0.5 | Current | < 0.002% | 0.36% | 0.23% | 100% | 5.6 / 10.7 |
| 0.5 | **Recommended** | < 0.002% | 0.18% | 0.14% | 100% | 7.3 / 12.1 |
| 1 | Current | 0.08% | 3.8% | 7.1% | 93% | 9.9 / 16.2 |
| 1 | **Recommended** | 0.02% | 1.9% | 5.2% | 92% | 14.9 / 21.7 |
| 2 | Current | 0.40% | 3.5% | 51.7% | 56% | 15.5 / 23.8 |
| 2 | **Recommended** | 0.04% | 2.9% | 5.7% | 90% | 50.4 / 67.2 |

- **What the recommended rule guarantees** (by construction, not only in simulation): **P(established | θ ≤ 0) ≤ 0.05 × 0.025 = 0.125%** for any look schedule and any seed budget, and **P(refuted | θ ≥ δ) ≤ 5% per stage**.
- **What it costs:** more seeds when noise is high. At σ = 2δ, the recommended rule spends about 3× the seeds of today's rule, and that is what removes most of the 52% false negatives. If the budget cannot grow, the same boundaries with today's 20-seed cap give honest error rates. False negatives then rise to 65%, almost all as parked or unreplicated hypotheses; wrong refutations stay at 1.3% (§4.1).

### Decisions for you

| # | Decision | Recommendation | Main alternative |
|---|---|---|---|
| D1 | Is a real effect smaller than δ a false positive? | Yes: keep "estimate ≥ δ" in both stages | Superiority only. False negatives fall 5% → 1%, but 13–26% of half-size effects get established (§5.2) |
| D2 | End-to-end error budget | α = 0.05 (discovery) × 0.025 (replication) ≤ 0.125% | 0.10 × 0.05 ≤ 0.5%, which is about today's real level, with slightly fewer seeds (§5.3) |
| D3 | Seed cap | Planned from noise: 21.6 (σ̂/δ)², clamped to [20, 100] | Keep 20 and accept high false negatives at σ ≥ 2δ |
| D4 | Seeds spent on nulls | Refute at α_R = 0.05; no extra futility stop | α_R = 0.10, or a futility stop at 1.5δ: 17–29% fewer seeds on nulls, +0.6–1.9 points FNR (§5.4) |
| D5 | Test statistic | Paired t | Welch: 2–9% cheaper when arms are uncorrelated, but 14–35% costlier when ρ = 0.5 (§4.3) |
| D6 | Doubt policy | Revert only on REFUTED; INCONCLUSIVE → "contested" | Today: revert unless SUPPORTED |
| D7 | "No effect" claims | Support natively with a pre-registered `direction`: `no_improvement` (one-sided) or `equivalent` (TOST), replicated like improvements (§8) | One-stage null findings at 2.5%, or keep today's prompt workaround |

---

## 2. What the engine does today

I re-implemented the current rule and checked it against the engine's own `verdicts.welch` + `verdicts.decide` on 48,000 simulated comparisons, with zero mismatches.

- **Signing.** improvement = treatment − baseline for higher-is-better metrics (reversed for lower-is-better), so positive is better.
- **Verdict** (`verdicts.decide`, contract `alpha = 0.05`, `ci_level = 0.90`):
  - SUPPORTED if `effect ≥ min_effect` and two-sided Welch p < 0.05. Because the effect must be positive, this is a one-sided test at 0.025 plus a point-estimate condition.
  - REFUTED if the upper end of the 90% Welch CI is below `min_effect`. This is a one-sided test of H0: θ ≥ δ at 0.05: an "inferiority test" in Lakens et al.'s (2018) terms.
  - INCONCLUSIVE otherwise.
- **Seed adding** (`Engine._decide`).
  - Discovery uses seeds 0..`prereg.seeds`−1 (default 5) on both arms.
  - While inconclusive and under `max_seeds` (20), it adds `seed_step` (5) seeds and re-applies the same test: 4 looks at nominal levels.
  - Each extra round costs one budget unit.
- **Replication** (`Engine._replicate`).
  - Compares merge(main, branch) against main on fresh seeds (≥ 10000), starting at max(`prereg.seeds`, `replication_seeds`) = 5, with the same loop to 20.
  - Only SUPPORTED establishes. Anything else closes the node, including running out of budget mid-replication (the loop breaks and returns INCONCLUSIVE).
- **Doubt** (`Engine._doubt`). Same loop on fresh seeds. Anything other than SUPPORTED reverts the finding and re-queues Doubts for every later improvement.
- **Baseline cache.** Baseline runs are cached per (commit, seed). Every hypothesis tested against the same `main` version shares the same baseline values on seeds 0..19. This doesn't change any single hypothesis's error rate, but it correlates errors across hypotheses on the same version (§4.4).
- **Guardrails** are a point-estimate veto on supported results and can only lower the establishment rate. They are unchanged here and not simulated.

---

## 3. Recommended rule, exactly

### 3.1 Notation

| Symbol | Meaning |
|---|---|
| δ | `min_effect` for the pre-registered metric, in metric units. Must be > 0 (§3.8). |
| T_s, B_s | treatment and baseline values on seed s, signed so higher is better (negate for `direction = "min"`) |
| d_s | T_s − B_s, over the n seeds measured so far (same seed numbers on both arms) |
| θ | true mean improvement E[d_s] |
| est | mean(d) (identical to mean(T) − mean(B)) |
| SE | sd(d)/√n, with sd using ddof = 1; df = n − 1 |
| F_df | Student-t CDF with df degrees of freedom |

At each look, compute two one-sided p-values:

- p_sup = 1 − F_df(est / SE), testing H0: θ ≤ 0.
- p_ref = F_df((est − δ) / SE), testing H0: θ ≥ δ.

The deterministic case SE = 0 keeps today's handling: the difference is known exactly. SUPPORTED if est ≥ δ (and est > 0), REFUTED otherwise.

### 3.2 Look schedule and seed cap

**Looks.**
- n₁ = `prereg.seeds` (≥ `discovery_seeds` = 5).
- n_{k+1} = min(n_max, n_k + max(`seed_step`, 5·⌈n_k/10⌉)). Batches grow by about 50%, so the number of looks grows like log(n_max).
- Examples: n_max = 20 gives 5, 10, 15, 20. n_max = 25 gives 5, 10, 15, 25. n_max = 90 gives 5, 10, 15, 25, 40, 60, 90.

**Seed cap per arm per stage.**

  n_max = clamp( 5·⌈ 8 · z_P² · σ̂² / (5 δ²) ⌉ , 20 , `max_seeds_cap` )

with z_P = Φ⁻¹(`stage_power`). The defaults are `stage_power` = 0.95 (z_P = 1.645, so n_max ≈ 21.6·(σ̂/δ)²) and `max_seeds_cap` = 100.

- **Derivation.** At θ₁ = 1.5δ the binding condition is est ≥ δ. That needs SE ≤ 0.5δ / z_P, and SE² = 2σ²/n when the arms are uncorrelated. The planner deliberately assumes ρ = 0, which is conservative for the paired test.
- **Calibration.** The formula overshoots slightly. At σ = δ, n_max = 25 gives 97% per-stage power; at σ = 2δ, n_max = 90 gives 97%. End-to-end FNR is 5–6%.
- **σ̂.** Pooled within-version SD of the primary metric on the cached `main` validation runs, summed over versions, with df = Σ(seeds per version − 1). Use its 80% upper confidence limit, σ_UCL = s·√(df / χ²_{0.20, df}). A small pilot underestimates σ and so under-powers the study (Browne 1995; Kieser & Wassmer 1996; Colas et al. 2018 saw this in RL).
  - Require df ≥ 9. To get there, evaluate each new `main` version on `version_seeds` = 10 seeds instead of 5.
- **When n_max is fixed.** Compute it when the stage starts, from baseline runs only, before any treatment run exists, and record it in provenance.
  - Because it uses no treatment data, it cannot inflate the type I error. This is the logic of blinded sample-size re-estimation (Kieser & Friede 2003; FDA 2019 §IV).
  - Never change n_max after seeing treatment results: Lan–DeMets needs the maximum information fixed in advance (Proschan, Follmann & Waclawiw 1992).
- **If the cap binds** (n_max would exceed `max_seeds_cap`), emit a warning at plan time with the predicted end-to-end power: [Φ(0.5δ·√(n_max/2)/σ̂)]². For example: "min_effect is too small for this metric's noise: expect ~40% of 1.5δ effects to be missed. Raise min_effect, raise the cap, or reduce noise."

### 3.3 Boundaries (Lan–DeMets, Pocock-type)

Use the spending function α(t) = α · ln(1 + (e − 1)·t) (Lan & DeMets 1983) with information fraction t_k = n_k / n_max.

1. Solve for z-boundaries c_k in order:

   P(Z₁ < c₁, …, Z_{k−1} < c_{k−1}, Z_k ≥ c_k) = α(t_k) − α(t_{k−1}),

   where (Z₁…Z_K) is multivariate normal with Corr(Z_i, Z_j) = √(t_i / t_j) for i ≤ j.
2. The nominal one-sided level at look k is 1 − Φ(c_k). Apply it to the t-test p-value.
3. Compute two sets of levels:
   - **Efficacy levels a_k**, with α = `alpha_stage`: **0.05 in discovery, 0.025 in replication and Doubt**.
   - **Refutation levels b_k**, with α = `alpha_refute` = **0.05** in every stage.

Reference values (one-sided nominal p thresholds):

| Looks | α = 0.05 | α = 0.025 |
|---|---|---|
| 5, 10, 15, 20 | .0179, .0189, .0200, .0209 | .0089, .0090, .0092, .0094 |
| 5, 10, 15, 25 | .0148, .0160, .0173, .0245 | .0074, .0076, .0080, .0113 |
| 5, 10, 15, 25, 40, 60, 90 | .0046, .0053, .0062, .0100, .0140, .0176, .0223 | .0023, .0026, .0029, .0047, .0065, .0081, .0102 |

These match published Lan–DeMets values: for O'Brien–Fleming-type spending at K = 4, my solver gives z = 4.333, 2.963, 2.359, 2.014, and a 2-million-path Monte Carlo check of the overall level gives 0.0252 against a target of 0.025.

### 3.4 Verdict at look k

1. **SUPPORTED** iff p_sup < a_k **and** est ≥ δ.
2. Else **REFUTED** iff p_ref < b_k. Equivalently, est + t_{df, 1−b_k}·SE < δ: the look's upper confidence bound is below δ.
3. Else, if n_k = n_max: **INCONCLUSIVE** (final for this stage).
4. Else, if the budget is exhausted: **PAUSED**. The stage keeps its schedule and boundaries and resumes at look k + 1 when budget returns.
5. Else: measure seeds up to n_{k+1} and go to the next look.

For display, report the look's interval [est − t_{df,1−a_k}·SE, est + t_{df,1−b_k}·SE]. SUPPORTED ⇔ lower > 0 and est ≥ δ; REFUTED ⇔ upper < δ. This replaces the fixed `ci_level`, and it is a repeated confidence interval in the sense of Jennison & Turnbull (1989).

Keep the reason text's equivalence classification ("confidently worse", "inside ±δ", "too small to matter"). Equivalence is checked with the TOST pair: the upper bound below δ, and the lower bound est − t_{df,1−b_k}·SE above −δ.

### 3.5 Two stages

| Stage | Seeds | Efficacy α | Refutation α_R | On SUPPORTED | On REFUTED | On INCONCLUSIVE at n_max | On PAUSED (budget) |
|---|---|---|---|---|---|---|---|
| Discovery | 0, 1, 2, … on both arms (baseline cached) | 0.05 | 0.05 | queue replication | close | park | park; resume later |
| Replication | fresh (≥ 10000) on both arms, current `main` | 0.025 | 0.05 | establish / merge | close | close ("not replicated") | **stay in the merge queue; resume** (today: closes) |
| Doubt | fresh, current `main` | 0.025 | 0.05 / 2^(j−1) (j-th Doubt of this finding) | holds | **revert** | **"contested"**: stays merged, flagged, no revert | stay queued |

- **Established** iff discovery is SUPPORTED and replication is SUPPORTED.
- The stages use independent seeds on both arms, so P(established | θ ≤ 0) ≤ α_D·α_Rep = 0.00125.
- Given that a hypothesis reaches replication, P(established | θ ≤ 0 on the current `main`) ≤ 0.025, even if `main` moved between the two stages.
- Guardrails keep their veto in every stage.

### 3.6 Test statistic: paired by default

The engine already runs both arms on the same seed numbers, so analyze them as pairs.

- **Validity.** The paired t-test is valid for any correlation between arms: it only needs the differences d_s to be independent across seeds. When correlation is zero it wastes degrees of freedom; when correlation is positive it removes the shared variance.
- **Diagnostic.** Record ρ̂ = corr(T_s, B_s) for every comparison, so you can see which regime the project is in.
- **Fallback.** Welch remains available as `test = "welch"`, for projects where seeds can't be paired or where ρ̂ stays near 0 (§4.3).

### 3.7 What stays the same

- Signing and the guardrail veto.
- Discovery on seeds 0..n and replication on fresh seeds on the current `main`.
- The estimate ≥ δ condition (pending D1).
- Explanations and improvements use the same rule.

### 3.8 Contract validation

- Verdict metrics need δ > 0. The `throughput` preset has `min_effect = 0.0`.
  - With δ = 0, "estimate ≥ δ" is vacuous, "refuted" can only mean "confidently worse", and no seed cap can be planned. Nulls then park at the cap.
  - Either reject δ = 0 for the metric a hypothesis is judged on, or require a separate positive planning effect.
- Keep `alpha_discovery ≥ alpha_replication`, and keep all alphas in (0, 0.5).

---

## 4. Simulated operating characteristics

### Setup

**Units and effects.** Units are δ = 1, and seed-to-seed SD per arm is σ ∈ {0.5, 1, 2}·δ. The true effect θ is in {0, 0.5, 1, 1.5}·δ, and is the same on the discovery and the replication `main`.

**Process.** Each simulated hypothesis runs discovery with seed adding. If supported, it runs replication on independent fresh seeds, also with seed adding. It is **established** only if both stages say SUPPORTED. `prereg.seeds` = 5 and the budget never binds.

**Precision.** 240,000 hypotheses per cell at θ = 0 and 60,000 elsewhere. Monte Carlo SE is about 0.004 points at a 0.04% rate and ≤ 0.2 points elsewhere. "< 0.002%" means zero events in 240,000.

**Columns.**
- FPR: P(established | θ = 0).
- FNR: P(not established | θ = 1.5δ).
- Refuted when θ = 0: the discovery-stage refutation rate for a true null.
- Seeds/arm: expected seeds per arm across both stages.
- Runs: new training runs per hypothesis, counting discovery treatment runs plus both arms of replication. Discovery baseline runs are cached and shared per `main` version, so they are not counted.

**Noise models.** Each is scaled so that σ_T² + σ_B² = 2σ², which makes the comparisons like for like.
- **Normal.** Arms uncorrelated (ρ = 0), or sharing seed-level noise (ρ = 0.5).
- **t₃.** Symmetric heavy tails.
- **Divergent runs.** Each run independently has a 5% chance of a 6σ drop in quality: skewed, a realistic failure mode in training.
- **Unequal variance.** σ_T = 2σ_B.

**Realistic noise.** Seed-to-seed SD relative to a typical δ:
- CIFAR-10 ResNets: 0.15–0.25 points of accuracy (Picard 2021; Summers & Dinneen 2021; Jordan 2024). Against the 0.5-point accuracy preset, σ/δ ≈ 0.3–0.5.
- BERT fine-tuning on small GLUE tasks: 1–7 points (Dodge et al. 2020; Mosbach et al. 2021), so σ/δ ≈ 2–14 at the same δ.
- Deep RL is typically worse (Henderson et al. 2018; Agarwal et al. 2021).
- So σ/δ = 0.5 is "easy", 1 is typical, and 2 is hard but common. Above 2, every valid rule needs a seed count that grows with σ².

### 4.1 Main comparison (normal noise, ρ = 0)

| σ/δ | Rule | FPR (θ=0) | Established at θ=0.5δ | Established at θ=δ | FNR (θ=1.5δ) | Refuted when θ=0 | Seeds/arm, θ=0 | Seeds/arm, θ=1.5δ | Runs, θ=1.5δ |
|---|---|---|---|---|---|---|---|---|---|
| 0.5 | Current rule (max_seeds 20) | < 0.002% | 0.36% | 51% | 0.23% | 100% | 5.6 | 10.7 | 16 |
| 0.5 | **Recommended** (paired, planned n_max = 20) | < 0.002% | 0.18% | 48% | 0.14% | 100% | 7.3 | 12.1 | 19 |
| 0.5 | Recommended, Welch instead of paired | < 0.002% | 0.28% | 51% | 0.12% | 100% | 6.6 | 11.0 | 17 |
| 0.5 | Superiority only, no estimate ≥ δ (Welch) | 0.03% | 26.1% | 96% | 0.02% | 97% | 6.7 | 10.6 | 16 |
| 0.5 | Anytime-valid e-values (paired) | < 0.002% | 0.06% | 45% | 0.10% | 100% | 9.6 | 14.7 | 22 |
| 1 | Current rule (max_seeds 20) | 0.08% | 3.8% | 44% | 7.1% | 93% | 9.9 | 16.2 | 24 |
| 1 | Current rule, max_seeds raised to 25 | 0.08% | 4.0% | 48% | 4.8% | 96% | 10.1 | 16.6 | 25 |
| 1 | Recommended boundaries, capped at 20 (Welch) | 0.03% | 2.6% | 41% | 7.0% | 87% | 12.5 | 18.5 | 28 |
| 1 | **Recommended** (paired, planned n_max = 25) | 0.02% | 1.9% | 40% | 5.2% | 92% | 14.9 | 21.7 | 33 |
| 1 | Recommended, Welch instead of paired | 0.02% | 2.4% | 42% | 4.7% | 93% | 14.3 | 19.9 | 30 |
| 1 | Superiority only, no estimate ≥ δ (Welch) | 0.11% | 13.7% | 81% | 0.69% | 92% | 14.5 | 19.4 | 30 |
| 1 | Anytime-valid e-values (paired) | < 0.005% | 0.72% | 32% | 7.0% | 72% | 18.5 | 27.3 | 42 |
| 2 | Current rule (max_seeds 20) | 0.40% | 3.5% | 17% | 51.7% | 56% | 15.5 | 23.8 | 34 |
| 2 | Current rule, max_seeds raised to 90 | 0.66% | 9.6% | 53% | 9.9% | 91% | 24.3 | 35.8 | 53 |
| 2 | Recommended boundaries, capped at 20 (Welch) | 0.12% | 1.5% | 10% | 64.7% | 38% | 17.8 | 25.9 | 37 |
| 2 | **Recommended** (paired, planned n_max = 90) | 0.04% | 2.9% | 43% | 5.7% | 90% | 50.4 | 67.2 | 103 |
| 2 | Recommended, Welch instead of paired | 0.04% | 3.0% | 44% | 5.6% | 91% | 49.6 | 64.9 | 99 |
| 2 | Superiority only, no estimate ≥ δ (Welch) | 0.13% | 12.6% | 77% | 1.1% | 90% | 50.4 | 63.6 | 98 |
| 2 | Anytime-valid e-values (paired) | 0.01% | 1.9% | 41% | 5.4% | 75% | 57.7 | 72.7 | 111 |

How to read it:

- **"Established at θ = δ" is about 40–50% under every rule that requires estimate ≥ δ and has enough seeds.** An effect exactly at the minimum is a coin flip by design. The transition region runs from about 0.5δ to 1.5δ, and the planned seed cap is what makes it that narrow. Rules capped at 20 seeds establish only 10–17% of exactly-δ effects at σ = 2δ.
- **Where the current rule's false negatives go** at σ = 2δ:
  - 3.7% are wrongly refuted in discovery;
  - 26.5% park at the cap;
  - 21.4% pass discovery but fail replication.

  Under the recommended rule the same 5.7% splits into 0.5% refuted, 2.3% parked and 3.0% failed replication.
- **The cost of honest boundaries at a fixed 20-seed cap** ("capped at 20" rows): FPR falls about 3×, and FNR rises at σ = 2δ, from 52% to 65%. Calibrated boundaries are stricter than the inflated ones, so at the same budget they trade false negatives for false positives. The planned seed cap is what buys both down.
- **Simply raising `max_seeds` on the current rule is cheaper but loose.**
  - At σ = 2δ and 90 seeds it reaches 9.9% FNR with half the recommended rule's seeds.
  - In exchange: FPR 0.66% (16× the recommended rule's), 9.6% of half-size effects established, and 4.4% of true 1.5δ effects permanently refuted (0.45% for the recommended rule).
  - Its error rates also keep growing with every extra look.

### 4.2 Robustness across noise models

Current rule against the recommended rule (paired, planned n_max). Each cell gives FPR / established at 0.5δ / FNR at 1.5δ / seeds per arm at 1.5δ.

| Noise | σ/δ = 1: current | σ/δ = 1: recommended | σ/δ = 2: current | σ/δ = 2: recommended |
|---|---|---|---|---|
| Normal, ρ = 0 | 0.08% / 3.8% / 7.1% / 16.2 | 0.02% / 1.9% / 5.2% / 21.7 | 0.40% / 3.5% / 51.7% / 23.8 | 0.04% / 2.9% / 5.7% / 67.2 |
| Normal, ρ = 0.5 | < 0.005% / 0.8% / 1.5% / 15.4 | < 0.005% / 0.8% / 0.8% / 16.2 | 0.02% / 0.7% / 47.4% / 25.6 | 0.02% / 1.9% / 1.2% / 43.8 |
| t₃ heavy tails | 0.01% / 2.6% / 5.3% / 14.8 | < 0.005% / 1.3% / 4.1% / 19.4 | 0.23% / 4.2% / 39.2% / 22.3 | 0.02% / 2.8% / 4.7% / 59.5 |
| Divergent runs | 0.01% / 2.8% / 5.5% / 15.3 | < 0.005% / 1.3% / 4.4% / 20.0 | 0.18% / 3.8% / 43.6% / 22.3 | 0.02% / 2.9% / 4.9% / 62.2 |
| Unequal SD (2×) | 0.08% / 3.7% / 7.4% / 16.5 | 0.02% / 1.8% / 5.2% / 21.8 | 0.40% / 3.5% / 52.3% / 23.6 | 0.04% / 2.9% / 5.8% / 67.1 |

At σ = 0.5δ every rule gets FPR < 0.002% and FNR ≤ 0.3% under every noise model. The recommended rule's error rates hold across all five noise models. Heavy tails and divergent runs make the t-test slightly conservative (§4.5), not liberal.

### 4.3 Paired vs Welch

Same recommended boundaries and planned n_max:

| | ρ = 0, σ = δ | ρ = 0, σ = 2δ | ρ = 0.5, σ = δ | ρ = 0.5, σ = 2δ |
|---|---|---|---|---|
| FNR: paired / Welch | 5.2% / 4.7% | 5.7% / 5.6% | 0.8% / 0.7% | 1.2% / 1.0% |
| Seeds/arm on nulls: paired / Welch | 14.9 / 14.3 | 50.4 / 49.6 | 10.5 / 14.0 | 32.9 / 50.9 |
| Seeds/arm at 1.5δ: paired / Welch | 21.7 / 19.9 | 67.2 / 64.9 | 16.2 / 18.8 | 43.8 / 62.9 |

- **The trade is lopsided.** Paired costs 2–9% more seeds when arms are uncorrelated and saves 14–35% when ρ = 0.5. Welch at ρ = 0.5 isn't wrong, just conservative: its stage-level type I error is 0.33% against a nominal 2.5%, and that conservatism is wasted power.
- **Break-even ρ** for paired against Welch at the boundaries' nominal levels is 0.33–0.41 at n = 5, 0.15–0.19 at n = 10, 0.07–0.09 at n = 20 and about 0.04 at n = 40. Most decisions fall at n ≥ 10.
- **What decides ρ in practice:**
  - Long training on GPUs decorrelates same-seed runs almost completely. Summers & Dinneen (2021) found a single bit flip in one initial weight gives the same run-to-run SD as changing every source of randomness. Implementation-level GPU nondeterminism alone produces variance comparable to all seed variance (Zhuang et al. 2022; Pham et al. 2020).
  - Correlation survives when training is short: Jordan (2024) found single-source variance 25–40% lower than all-source variance under 16 epochs on CIFAR-10. It also survives when the seed controls a data split or subsample, which Bouthillier et al. (2021) found to be the largest variance source, and in small or convex models.
  - Bouthillier et al. recommend reusing the same seed for both arms ("it does not hurt"), and the MultiBERTs Multi-Bootstrap (Sellam et al. 2022) offers both paired and unpaired analyses.
- **Small-sample caveat.** With the paired test at n = 5 (df = 4), applying normal-theory nominal levels to t p-values gives a stage type I error of 2.70% against a target of 2.5%. Welch gives 2.45%, or 2.66% under unequal variance. The end-to-end bound becomes 0.135% instead of 0.125%. Accept it, or compute the boundaries on the t scale (§6.2).

### 4.4 Multiplicity: replication versus online FDR

Hypotheses arrive continuously, run in parallel and finish out of order. I simulated streams of 400 hypotheses (fixed n = 20, σ = δ, paired t; nulls θ = 0, non-nulls θ = 1.5δ), 2,000 streams each:

| Procedure | FDR, π₀ = 0.8 | Power, π₀ = 0.8 | FDR, π₀ = 0.95 | Power, π₀ = 0.95 | Seeds/arm per true discovery, π₀ = 0.95 |
|---|---|---|---|---|---|
| No correction, one stage, α = .025 | 9.1% | 99.4% | 32.4% | 99.4% | 400 |
| LORD++ at FDR .05, one stage | 1.3% | 92.2% | 1.4% | 73.3% | 533 |
| LOND at FDR .05, one stage | 0.4% | 80.8% | 0.6% | 61.7% | 667 |
| BH at .05 (offline, all p-values at once) | 3.9% | 98.0% | 4.8% | 91.9% | 444 |
| **Two-stage replication, .025 × .025** | **0.3%** | **98.9%** | **1.3%** | **98.9%** | **432** |

Independent replication beats online FDR here. It has power near 99% at FDR ≤ 1.3%, and it is cheaper per true discovery than LORD++, whose test levels decay when discoveries are rare. The engine's discovery p-values also violate what the online rules assume:

- They are positively dependent, because hypotheses on the same `main` version share cached baseline runs.
- They arrive asynchronously.

LORD, LORD++, SAFFRON and ADDIS are proven under independence (Javanmard & Montanari 2018; Ramdas et al. 2017, 2018; Tian & Ramdas 2019). LOND holds under PRDS and e-LOND under arbitrary dependence (Zrnic, Ramdas & Jordan 2021; Xu & Ramdas 2024), but both pay in power, as the table shows. Asynchronous variants exist (Zrnic et al. 2021) but add machinery for little gain.

**Recommendation: no online-FDR layer.** Fresh-seed replication is the control. This is the "two-trials rule" with overall α = 0.025² (Held 2024). The engine should report the assumption-free bound:

  E[# established findings with θ ≤ 0] ≤ α_D · α_Rep · (# hypotheses that entered discovery)

For example, 400 hypotheses give ≤ 0.5 expected false findings. The FDR follows as π₀·FPR / (π₀·FPR + (1 − π₀)·power) (Ioannidis 2005).

- At π₀ = 0.9 and σ = 2δ, today's rule has FDR ≈ 7%, because its power is low.
- The recommended rule has FDR ≈ 0.4%.

Two limits on what replication protects against:

- **Selection on the validation split.** Replication on fresh seeds guards against selection on seed noise, not against agents adapting to the fixed validation split across many hypotheses (Dwork et al. 2015). The per-version test-split score in `_evaluate_version` is the guard there. Keep test results hidden from agents.
- **Biased reported effects.** The effect recorded on a finding comes from a sequential stage. It is biased upward when the stage stops early (Jennison & Turnbull 1999, ch. 8), so treat it as a display value, not a ranking key.

### 4.5 Non-normal metrics: t-test versus bootstrap and permutation

Fixed n, one-sided α = 0.025, σ = δ. Each cell gives type I error at θ = 0 | power at 1.5δ.

| Test | Normal n = 5 | Normal n = 10 | Normal n = 20 | t₃ n = 5 | t₃ n = 20 | Divergent n = 5 | Divergent n = 20 |
|---|---|---|---|---|---|---|---|
| Welch t | .021 \| .52 | .024 \| .89 | .023 \| 1.00 | .017 \| .66 | .022 \| .98 | .014 \| .66 | .022 \| .99 |
| Paired t | .024 \| .44 | .025 \| .85 | .024 \| .99 | .019 \| .59 | .022 \| .98 | .017 \| .60 | .023 \| .99 |
| Paired sign-flip (exact) | .000 \| .00 | .025 \| .84 | .023 \| .99 | .000 \| .00 | .025 \| .98 | .000 \| .00 | .028 \| .99 |
| Paired percentile bootstrap | **.086** \| .74 | **.050** \| .92 | .033 \| 1.00 | **.079** \| .83 | .045 \| .98 | **.077** \| .78 | .045 \| .99 |
| Two-sample percentile bootstrap | **.063** \| .73 | .044 \| .92 | .029 \| 1.00 | **.067** \| .83 | .041 \| .98 | **.059** \| .78 | .042 \| .99 |

**Keep t-tests.** They hold their level in every noise model, and heavy tails or divergent runs make them conservative.

- **Bootstrap.** Percentile-bootstrap tests are anti-conservative by 1.8–3.4× at n ≤ 10. Their apparent extra "power" is that error. This matches Colas et al. (2018, 2019) and Ulmer et al. (2022), who report 8.5% type I at n = 5 against a nominal 5%.
- **Permutation.** The exact sign-flip test cannot reject at n = 5 (its smallest p-value is 1/32), so it can't serve the small first look.
- **Other ML-specific statistics** serve different purposes:
  - Bouthillier et al.'s P(A > B) needs about 29 runs per arm and isn't in metric units.
  - IQM and stratified bootstrap (Agarwal et al. 2021) are designed for aggregates over many tasks.
  - Almost stochastic order (Dror et al. 2019; Ulmer et al.'s τ = 0.2) is useful as a report but not as the decision rule here.
- **Why the mean.** The mean is the right estimand for a merge decision: a change that diverges 1 run in 20 should pay for it. Trimming would hide that.
- **Caveat.** These simulations give both arms the same noise shape. Colas et al. (2019) report Welch false-positive rates near 10% when the two arms differ in skew. An optional "divergence-rate" guardrail would catch a change that makes runs unstable.

### 4.6 Doubt retests

One Doubt retest under each policy. The recommended column uses Welch with a planned n_max.

| σ/δ | True effect now | Today: P(revert) | Recommended: P(revert) | Recommended: P(contested) |
|---|---|---|---|---|
| 0.5 | 0 | 99.9% | 99.9% | 0% |
| 0.5 | δ | 28% | 4.8% | 25% |
| 1 | 0 | 97% | 94% | 5% |
| 1 | δ | 34% | 4.9% | 32% |
| 1 | 1.5δ | 3.5% | 0.24% | 2.3% |
| 2 | 0 | 94% | 92% | 7% |
| 2 | δ | 58% | 5.0% | 31% |
| 2 | 1.5δ | **30%** | **0.39%** | 2.6% |

Today's policy treats "not re-supported" as evidence of absence, so true findings are reverted often. Because Doubts can repeat, every finding is eventually reverted. With "revert only on REFUTED", a vanished effect (θ = 0) is still reverted 92–99.9% of the time. Halving α_R for each repeat Doubt (α_R / 2^(j−1)) bounds the total false-revert probability for one finding at 2·α_R = 10%, across any number of Doubts.

---

## 5. Evidence and trade-offs by topic

### 5.1 Optional stopping: group-sequential versus anytime-valid

- **The problem is real and standard.** Repeated testing at nominal two-sided 0.05 gives overall error of about 0.08 after 2 looks, 0.11 after 3, 0.14 after 5 and 0.19 after 10 (Armitage, McPherson & Rowe 1969), and about 0.126 after 4 by numerical integration. One-sided at 0.025, my simulation gives 6.3% after 4 looks and 10.4% after 12. FDA (2019) states that repeated tests at one-sided 0.025 inflate type I error.
- **Group-sequential designs** fix it by spending α across looks: Pocock (1977) and O'Brien & Fleming (1979), made flexible by Lan & DeMets (1983) spending functions (Jennison & Turnbull 1999). The engine's looks are scheduled batches with a cap fixed in advance, which is exactly the setting these designs serve.
- **Pocock-type versus O'Brien–Fleming-type.** O'Brien–Fleming almost never stops at n = 5 (its nominal level there is 7×10⁻⁶). In pilot runs it needed 20.3 seeds per arm at 1.5δ against Pocock's 12.7 at σ = 0.5δ, and 27.0 against 21.3 at σ = δ. Its higher power at a fixed cap doesn't matter once the cap is planned. Pocock-type also matches the spirit of today's "same threshold every look".
- **Anytime-valid inference** stays valid under any continuation rule, even unplanned. The family includes the mixture SPRT (Johari et al. 2022), e-values (Vovk & Wang 2021; Grünwald, de Heide & Koolen 2024; Ramdas et al. 2023), confidence sequences (Howard et al. 2021) and the anytime-valid t-test (Lai 1976; Pérez-Ortiz et al. 2024; Wang & Ramdas 2023).
  - I simulated the right-Haar t-test Bayes factor with a normal prior scaled to 1.5δ, using the closed form of Gönen et al. (2005), with e ≥ 1/(2α) plus the sign as the threshold.
  - At the same caps it costs 8–32% more seeds and refutes far fewer nulls (72–75% against 90–92% at σ ≥ δ), with similar FNR.
  - Pérez-Ortiz et al. note that this e-process is a martingale only in the filtration of the t-statistics. "Stop when e ≥ 1/α" is fine.
- **Verdict.** Use group-sequential designs for the planned schedule. Anytime-valid methods become the right tool if the engine later lets a stage run past its planned n_max, for example resuming a parked node after the user raises the budget. Lan–DeMets can't absorb a data-driven increase in maximum information, but an e-process computed on the new seeds can.

### 5.2 Refutation: one-sided against TOST, and the meaning of δ

- **Today's refutation test is the right test.** It is a one-sided test of H0: θ ≥ δ: an inferiority test in Lakens, Scheel & Isager (2018), Fig. 1D, mirroring non-inferiority logic (FDA 2016).
- **Why not TOST.** TOST (Schuirmann 1987; Lakens 2017) claims equivalence only when θ is confidently inside (−δ, δ). For a merge decision, "confidently worse" and "confidently negligible" should both close the hypothesis. TOST would leave confidently-worse changes un-refuted, or need a fourth verdict. The one-sided test is also more powerful for closing.
- **What to keep from TOST.** Use the TOST classification as the reason text. It becomes the right *decision* test only if the engine ever supports pre-registered "no effect" claims, such as an ablation explanation predicting no change.
- **What changes.** Spend α_R over looks. Today's per-look 0.05 becomes 11.7% at θ = δ over 4 looks; the spent version gives 4.9%.
- **D1, the meaning of δ.**
  - The standard clinical-trial approach is superiority against zero, powered at a clinically meaningful effect, with no condition on the point estimate.
  - Bouthillier et al.'s ML rule pairs a significance test with a meaningfulness threshold, and today's "estimate ≥ δ" is in that spirit.
  - With "estimate ≥ δ", effects in (0, δ) are rarely established: 0.2–2.9% at 0.5δ.
  - Without it, 13–26% of half-size effects get established, but FNR at 1.5δ falls to about 1% at equal seeds, and the FPR at θ = 0 stays ≤ 0.13%.
  - A strict "minimal effect" test of H0: θ ≤ δ would push establishment of every θ < δ under α, but needs about 9× the seeds for the same power at 1.5δ (distance 0.5δ instead of 1.5δ). I rejected it.

### 5.3 Error budget (D2)

**Why the stages are asymmetric.** Replication is the confirmatory test on the current `main`, so it carries the strict α. Discovery is a screen, so a looser α buys power cheaply. The end-to-end bound is the product.

At σ = δ and σ = 2δ, with α = .05/.025 against .10/.05:

| Budget | FPR | FNR | Seeds/arm at 1.5δ |
|---|---|---|---|
| .05 / .025 (σ = δ) | 0.02% | 5.3% | 21.7 |
| .10 / .05 (σ = δ) | 0.04% | 4.8% | 18.9 |
| .05 / .025 (σ = 2δ) | 0.04% | 5.8% | 67.3 |
| .10 / .05 (σ = 2δ) | 0.14% | 5.2% | 57.8 |

The looser budget is roughly today's real level, but exact. I recommend the stricter one: the false-negative difference is small, and a guaranteed ≤ 0.125% is a strong claim.

### 5.4 Seed budget dials (D3, D4)

Paired, planned n_max, normal noise:

| Variant | FNR, σ = δ | Seeds on nulls, σ = δ | FNR, σ = 2δ | Seeds on nulls, σ = 2δ | Seeds at 1.5δ, σ = 2δ | Established at θ = δ, σ = 2δ |
|---|---|---|---|---|---|---|
| **Default** (refute α_R = .05) | 5.3% | 15.0 | 5.8% | 50.5 | 67.3 | 43% |
| Refute α_R = .10 | 5.9% | 12.4 | 6.7% | 41.6 | 66.5 | 42% |
| + futility stop at 1.5δ, β = .025 | 7.2% | 11.6 | 7.4% | 35.7 | 65.7 | 41% |
| + futility stop at 1.5δ, β = .05 | 9.6% | 9.8 | 9.8% | 30.2 | 63.7 | 39% |
| Lower cap (n_max 20 at σ = δ; 65 at σ = 2δ) | 7.9% | 13.0 | 10.1% | 42.6 | 60.2 | 39% |
| Today's rule, cap 90 (for reference) | | | 9.9% | 24.4 | 35.7 | 53% |

**Futility stop.** It closes a stage when the upper bound is below 1.5δ ("can't be the planned effect"), with its own Pocock spending at β. It is the standard non-binding futility boundary designed under the alternative (Jennison & Turnbull 1999).

**Why nulls dominate the budget.** Most agent ideas fail: π₀ is high. Expected seeds per hypothesis are π₀·(seeds on nulls) + (1 − π₀)·(seeds on true effects). At σ = 2δ and π₀ = 0.8, that comes to:

- 54 seeds for the default;
- 47 for α_R = .10;
- 42 with the β = .025 futility stop.

Today's rule needs 17 at the cap of 20, but at 52% FNR.

**Picking a dial.** If the budget binds, take α_R = .10 first: it gives the most savings per point of FNR, and it keeps "refuted" meaning "below δ".

### 5.5 Rejected alternatives

| Alternative | Why not |
|---|---|
| Keep today's boundaries, raise `max_seeds` | Cheapest, but its error rates grow with every look and aren't documented. At 90 seeds: FPR 0.66%, 4.4% of 1.5δ effects permanently refuted. |
| O'Brien–Fleming spending | 1.3–1.6× the seeds of Pocock at low to moderate noise. Its power edge disappears once n_max is planned. |
| Anytime-valid e-values as the main rule | 8–32% more seeds and many fewer refutations at the same cap. Keep it for open-ended extensions. |
| Online FDR (LORD++, SAFFRON) on discovery | Lower power than replication (§4.4), assumptions broken by the shared baseline and asynchrony, and its α-wealth decays with sparse signals. |
| Bootstrap or permutation tests | Invalid at n ≤ 10 (bootstrap), or unable to reject at n = 5 (sign-flip). |
| Pooled or combination test across stages (inverse normal; Bauer & Köhne 1994; Lehmacher & Wassmer 1999) | More powerful than the two-trials rule at the same α (Held 2024). But discovery and replication often run on different `main` versions, so the pooled test answers "real on average across versions", not "real on the current main". Worth revisiting for the case where versions match. |
| Minimal-effect test (H0: θ ≤ δ) | About 9× the seeds for the same power at 1.5δ. |

---

## 6. Implementation spec

The changes are confined to `contract.py`, `verdicts.py`, `engine.py`, `db.py` (two helpers and a column), `models.py` (one status each), `prompts.py` and the README. Nothing here has been implemented. The claim-direction changes for "no effect" claims are specified separately in §8.7.

### 6.1 `contract.py`

Add these fields to `Contract`, with defaults:

```python
alpha_discovery: float = 0.05     # one-sided efficacy α spent over discovery looks
alpha_replication: float = 0.025  # one-sided efficacy α for replication and Doubt
alpha_refute: float = 0.05        # one-sided α for "effect < min_effect", spent per stage
spending: str = "pocock"          # Lan–DeMets spending family: "pocock" | "obf"
test: str = "paired"              # "paired" | "welch"
stage_power: float = 0.95         # planned power per stage at 1.5 × min_effect
max_seeds_cap: int = 100          # upper clamp on the planned n_max
version_seeds: int = 10           # seeds per main-version evaluation (σ̂ needs df ≥ 9)
```

- **`max_seeds`** becomes the lower clamp on n_max (default 20). `seed_step`, `discovery_seeds` and `replication_seeds` keep their meanings.
- **Deprecate `alpha` and `ci_level`.** In `from_json`, map an old two-sided `alpha = a` to `alpha_replication = a/2` and `alpha_discovery = a`, and ignore `ci_level`.
- **Validation:**
  - every alpha in (0, 0.5);
  - `alpha_discovery ≥ alpha_replication`;
  - 0.5 < `stage_power` < 1;
  - `max_seeds_cap ≥ max_seeds`;
  - the primary metric's `min_effect > 0`.
- **The `throughput` preset** needs a positive `min_effect`, or it can't be the judged metric (§3.8).

### 6.2 `verdicts.py`

New pure functions; keep `check_guardrail` as is.

```python
def spending(t: float, alpha: float, kind: str) -> float
    # pocock: alpha*log(1+(e-1)*t);  obf: 2-2*Phi(Phi^{-1}(1-alpha/2)/sqrt(t))

@functools.lru_cache
def nominal_levels(looks: tuple[int, ...], n_max: int, alpha: float, kind: str) -> tuple[float, ...]
    # z boundaries by sequential root-finding on the multivariate-normal recursion (§3.3),
    # Corr(Z_i,Z_j)=sqrt(t_i/t_j); return 1-Phi(c_k). scipy.stats.multivariate_normal.cdf
    # with abseps<=1e-6 plus scipy.optimize.brentq is enough for K<=10.
    # Optional: exact t-scale boundaries by simulation, to remove the 2.5%→2.7% small-df excess.

def look_schedule(n0: int, n_max: int, step: int) -> tuple[int, ...]   # §3.2

def plan_n_max(sigma_ucl: float, min_effect: float, contract: Contract) -> tuple[int, bool]
    # §3.2 formula; returns (n_max, cap_bound)

def predicted_power(n_max: int, sigma: float, min_effect: float) -> float   # for warnings

@dataclass(frozen=True)
class StageDesign:
    stage: str                    # "discovery" | "replication" | "doubt"
    looks: tuple[int, ...]
    n_max: int
    alpha: float
    alpha_refute: float
    a: tuple[float, ...]          # efficacy nominal levels per look
    b: tuple[float, ...]          # refutation nominal levels per look
    sigma_hat: float
    sigma_df: int
    test: str
    def to_dict(self) -> dict

def compare(treatment, baseline, *, metric, direction, test) -> Comparison
    # Comparison gains: test, p_sup (one-sided vs 0), p_ref (one-sided vs min_effect; needs min_effect),
    # rho (corr of T_s, B_s; NaN for welch). Keep effect/se/df/means.
    # Paired: d = signed(T) - signed(B); se = sd(d, ddof=1)/sqrt(n); df = n-1.
    # Welch: today's formulas.

def decide(cmp: Comparison, min_effect: float, a_k: float, b_k: float, *, final: bool) -> tuple[Verdict, str]
    # §3.4 steps 1-3. Reason text reports [lower, upper] at this look and the TOST classification.

def evaluate(contract, metric, min_effect, treatment, baseline, design: StageDesign, k: int) -> VerdictResult
    # as today, but takes the design and look index; VerdictResult gains design + look index;
    # guardrail veto unchanged
```

`Verdict` doesn't need a PAUSED member. A budget pause is an engine state, not a statistical verdict.

### 6.3 `engine.py`

**`_decide(rt, node, treatment, baseline, prereg, *, stage)`**, replacing `fresh: bool`:

1. Get σ̂ and its df from `store.baseline_sd(pid, metric)`, then σ_UCL. If df < 9, run `version_seeds` baseline seeds on `main` first; those runs are cached and reused as the baseline arm anyway.
2. Plan the stage:
   - n0 = `prereg.seeds` for discovery; max(`prereg.seeds`, `replication_seeds`) otherwise.
   - n_max, cap_bound = `plan_n_max(...)`. If `cap_bound`, emit a `power_warning` event with the predicted power.
   - looks = `look_schedule(...)`.
   - a = `nominal_levels(looks, n_max, alpha_stage)`, b = `nominal_levels(looks, n_max, alpha_refute_stage)`.

   Store the `StageDesign` on the node: a new `design` JSON column per stage, or inside the existing `discovery`/`replication` JSON. On resume, reuse the stored design and never re-plan.
3. For k, n_k in looks, starting from the stored next look on resume:
   - Measure seeds up to n_k. Discovery uses seeds `range(n_k)`. Fresh stages allocate `n_k − n_{k−1}` new fresh seeds and keep their list on the node.
   - `result = evaluate(..., design, k)`. Stop on SUPPORTED or REFUTED.
   - Before measuring the next batch, `try_spend(1, reserve=...)` as today. If that fails, **return PAUSED**: the result plus a flag and the next look index. Don't return INCONCLUSIVE.
4. Return (result, problem, seeds, paused).

**`_work_hypothesis`.** PAUSED → `Status.PARKED` with reason "paused at look k of K (budget)". Add a resume path that re-queues parked-by-budget nodes when budget rises (optional; today parked nodes never resume). INCONCLUSIVE at n_max → `PARKED`, as today.

**`_replicate`.**
- REFUTED or final INCONCLUSIVE → `CLOSED`, as today.
- **PAUSED → leave the merge item pending.** Set it back to pending with the stored design and seeds, and return. Today it closes.
- SUPPORTED → as today.
- Provenance gains both stage designs and ρ̂.

**`_doubt`.**
- Use `stage="doubt"` (replication α), with α_R / 2^(j−1) for the j-th Doubt of this finding (j = `len(store.doubts(finding.id)) + 1`).
- SUPPORTED → holds, as today.
- REFUTED → revert, as today.
- **INCONCLUSIVE → `FindingStatus.CONTESTED`**: record it, emit `doubt_inconclusive`, and don't revert or re-queue later findings.
- PAUSED → stays queued.

**`_evaluate_version`.** Use `version_seeds` (10) instead of `discovery_seeds`.

### 6.4 `db.py`, `models.py`, prompts and README

- `Store.baseline_sd(pid, metric, split="val") -> (sd, df)`: pooled within-version SD over the cached runs of every `main` version's commit.
- Store the stage design, next look and fresh-seed list on nodes, as new columns or JSON fields.
- `FindingStatus.CONTESTED = "contested"`.
- `prompts.py` line ~41: replace the "Welch p < alpha" text with:

  > "Supported needs the estimate ≥ min_effect and a sequential paired t-test; seeds are added in batches up to a cap planned from measured noise (≈ N for this metric)."

- README line 27: the same change.

### 6.5 Tests to add

1. `nominal_levels`:
   - reproduces the §3.3 table to 4 decimals;
   - O'Brien–Fleming-type at K = 4 gives z = 4.333, 2.963, 2.359, 2.014;
   - Monte Carlo on Brownian motion with 10⁶ paths gives an overall level within ±0.001 of α.
2. Stage type I: a seeded simulation (normal, θ = 0, no estimate condition, 200k replicates) gives a SUPPORTED rate ≤ α + 3 SE (allowing the documented 2.7% for paired at n0 = 5). A refutation simulation at θ = δ gives ≤ α_R + 3 SE.
3. `decide` at a single look:
   - agrees with a hand computation;
   - with a = 0.025, b = 0.05 and Welch, matches today's `decide` exactly. That is the equivalence check I ran: 0 mismatches in 48,000.
4. `look_schedule` / `plan_n_max`: the examples in §3.2; clamps; the `cap_bound` flag.
5. Engine:
   - budget exhaustion mid-replication leaves the merge item pending, and resumes at the next look with the same design;
   - an inconclusive Doubt marks the finding contested without reverting;
   - provenance contains both designs;
   - the existing `test_engine.py` replication-seed assertion (≥ 10000) still holds.

---

## 7. Assumptions and limits of the simulation

- **Seeds and effects.** Seeds are i.i.d. draws, and the noise models are those in §4. The true effect is the same on the discovery and replication `main` versions; in reality interactions can change it, and the per-stage guarantees still hold for each stage's own null.
- **Planning.** The simulated planner knew σ. In practice σ̂ and its UCL make n_max somewhat larger: about 1.13× σ at df = 30, so about 1.28× seeds.
- **Not modelled:** budget limits, guardrails, merge conflicts, and the cross-hypothesis correlation from shared cached baseline runs. None of these changes a single hypothesis's error rates. Guardrails can only lower the establishment rate.
- **`prereg.seeds` = 5.** Larger values make the first look more informative under both rules.
- **Error-rate definitions.** FPR is measured at θ = 0. "Established at 0.5δ" is reported separately, because whether it counts as a false positive is decision D1.

## 8. Claims of no meaningful effect

### 8.1 The problem and the recommendation

The first real agent run proposed a null claim: "Adding L2 weight decay will NOT lower validation loss by 0.01, because the baseline is underfit." The verdict code only tests "the change improves the metric by at least δ". A REFUTED verdict would therefore confirm the agent's claim, while the ledger would read as if the claim were false. The current stopgap, in `prompts.py` and the `propose_hypothesis` description in `toolserver.py`, makes agents phrase every claim as an improvement and put their real expectation in `prediction`.

**Recommendation: support null claims natively** with a pre-registered `direction` field.

| `direction` | Claim | Typical use |
|---|---|---|
| `improves` (default) | θ ≥ δ | everything today |
| `no_improvement` | θ < δ: it won't improve the metric by δ (worse counts) | the agent's example; "the baseline is not limited by X" |
| `equivalent` | −δ < θ < δ: no meaningful effect either way | ablations, "X doesn't matter" |

The governing principle: **SUPPORTED always means the claim as written passed a test at the stage's α; REFUTED always means its negation passed at α_R.** For `improves` this is exactly §3.4. The direction only changes which error gets the stricter α and how the ledger reads. The data's evidence zone stays the same, so rephrasing a claim cannot make weak evidence look strong.

Null-direction claims are always type `explanation`: recorded in the ledger, never merged.

### 8.2 Exact rules

Notation is from §3.1, plus two more one-sided p-values:

- p_gt = 1 − F_df((est + δ)/SE), testing H0: θ ≤ −δ.
- p_neg = F_df(est/SE), testing H0: θ ≥ 0.

As before, a_k and b_k are the stage's efficacy and refutation levels (§3.3). b′_k are the levels from α_R/2, because the negation of `equivalent` is two-sided.

| `direction` | SUPPORTED at look k | REFUTED at look k |
|---|---|---|
| `improves` | p_sup < a_k and est ≥ δ | p_ref < b_k |
| `no_improvement` | p_ref < a_k (upper bound < δ) | p_sup < b_k and est ≥ δ |
| `equivalent` | p_ref < a_k **and** p_gt < a_k (TOST: the interval is inside ±δ) | (p_sup < b′_k and est ≥ δ) **or** (p_neg < b′_k and est ≤ −δ) |

Look schedule, PAUSED and INCONCLUSIVE handling are as in §3.4. SUPPORTED is checked first.

- **Why sequential TOST is valid.** TOST is an intersection–union test (Berger & Hsu 1996). Equivalence is declared only when both one-sided sequential tests reject at the same look, so P(declare equivalence | θ ≥ δ) ≤ P(the upper sequential test ever rejects | θ ≥ δ) ≤ α_stage, and the same holds at θ ≤ −δ. Jennison & Turnbull (1993) give the same construction through repeated confidence intervals.
- **Why refutation mirrors the improvement rule.** Refuting a null claim requires "significant and |est| ≥ δ": the same evidence that would support an improvement. A null claim with true θ just under δ is therefore a coin flip, exactly as an improvement claim at θ = δ is (§4.1). The strict alternative, "refute only when the lower bound exceeds δ", would need roughly 9× the seeds (§5.2).
- **Why `no_improvement` and `equivalent` are separate.** Agents should pick `no_improvement` when worse also counts, as in the weight-decay example. It needs 15–32% fewer seeds than `equivalent`, which must also exclude −δ.

### 8.3 Seed cap

Null claims are planned for power at θ = 0, where the whole interval has to fit inside the bound or bounds. That needs δ ≥ (c + z)·SE, where c ≈ 2.3 is the final-look nominal z:

  n_max = clamp( 5·⌈ 2·(2.3 + z)² · σ̂² / (5 δ²) ⌉ , 20 , `max_seeds_cap` )

- `equivalent` uses z = Φ⁻¹(0.975), giving ≈ 36·(σ̂/δ)².
- `no_improvement` uses z = Φ⁻¹(0.95), giving ≈ 31·(σ̂/δ)².
- For comparison, `improves` needs 21.6·(σ̂/δ)².

Showing that something doesn't matter takes more seeds than showing it does. At σ = 2δ the default cap of 100 binds for both null directions, and the plan-time power warning (§3.2) should fire.

### 8.4 Replication, Doubt and guardrails

- **Replication.** Two stages, as for improvements.
  - Discovery SUPPORTED → replication on fresh seeds, comparing merge(`main`, branch) against `main`, as today for explanations. Discovery spends α = 0.05 (per side for TOST), replication 0.025.
  - Both SUPPORTED → an established null finding, tagged `finding/…` and recorded in the ledger.
  - The guarantee is the same as for improvements: P(established | the claim is false) ≤ 0.00125 at the worst point, θ = δ (or −δ for `equivalent`).
  - **Why replicate null claims at all.** Agents read null findings as facts and stop exploring those directions. Selection on lucky seeds affects null claims too. And one evidence standard for "established" keeps the ledger interpretable.
- **REFUTED null claims are evidence of an improvement.** For `no_improvement`, and for `equivalent` in the positive direction, REFUTED means the change improved the metric by ≥ δ at level 0.05. That meets the discovery standard for an `improves` claim.
  - Recommendation: treat it as a surprise. The engine proposes the matching `improves` hypothesis, which may skip discovery and go straight to replication.
  - Replication supplies the confirmatory 0.025, so the end-to-end bound stays at 0.125%.
- **Doubt.** Same policy as §3.5: revert (mark REVERTED) only on REFUTED; INCONCLUSIVE → contested.
- **Guardrails** are a merge veto, so they don't apply: nothing in a null claim is merged.

### 8.5 Simulated error rates

Paired t, Pocock-type spending, n_max from §8.3 (σ = 0.5δ: 20; σ = δ: 40 for `equivalent` and 35 for `no_improvement`; σ = 2δ: 100, capped), normal noise, ρ = 0. Rates at the boundary θ = δ come from 200,000 replicates; everything else from 60,000.

For a null claim, a **false positive** means establishing it when it is false, worst at θ = δ. A **false negative** means failing to establish it when θ = 0.

The "workaround" rows are today's stopgap. The agent phrases the claim as `improves`, and the null counts as "confirmed" when discovery REFUTES it. That is a single stage, never replicated, and the node simply closes.

| σ/δ | Rule | FP at θ = δ | FP at θ = 1.5δ | FN at θ = 0 | Established at θ = 0.5δ | Wrongly refuted at θ = 0 | Seeds/arm at θ = 0 |
|---|---|---|---|---|---|---|---|
| 0.5 | **`equivalent`, two stages** | 0.13% | < 0.002% | 0.19% | 63% | 0.07% | 18.5 |
| 0.5 | `equivalent`, one stage (α = .025 per side) | 2.6% | 0.03% | 0.09% | 75% | 0.06% | 9.9 |
| 0.5 | **`no_improvement`, two stages** | 0.12% | < 0.002% | 0.14% | 63% | 0.06% | 15.7 |
| 0.5 | Workaround, recommended boundaries | 5.1% | 0.04% | 0.06% | 84% | 0.06% | 7.3 |
| 0.5 | Workaround, today's engine | 10.9% | 0.09% | 0.08% | 91% | 0.08% | 5.6 |
| 1 | **`equivalent`, two stages** | 0.10% | < 0.002% | 7.7% | 28% | 1.5% | 51.5 |
| 1 | `equivalent`, one stage (α = .025 per side) | 2.2% | 0.08% | 5.1% | 47% | 1.6% | 28.1 |
| 1 | **`no_improvement`, two stages** | 0.13% | < 0.002% | 7.8% | 23% | 1.5% | 35.1 |
| 1 | Workaround, recommended boundaries | 5.3% | 0.35% | 7.5% | 44% | 1.8% | 14.7 |
| 1 | Workaround, today's engine | 11.4% | 1.2% | 6.6% | 54% | 2.7% | 9.6 |
| 2 | **`equivalent`, two stages** | 0.06% | < 0.002% | 36% (cap binds) | 12% | 3.1% | 148 |
| 2 | `equivalent`, one stage (α = .025 per side) | 1.6% | 0.03% | 25% (cap binds) | 30% | 3.0% | 85 |
| 2 | **`no_improvement`, two stages** | 0.14% | < 0.002% | 19% (cap binds) | 14% | 2.6% | 105 |
| 2 | Workaround, recommended boundaries | 5.1% | 0.48% | 9.5% | 41% | 2.8% | 49 |
| 2 | Workaround, today's engine | 11.7% | 3.8% | 44% | 29% | 6.1% | 15 |

How to read it:

- **False positives.** Native null claims hold the bound: 0.06–0.14% simulated. The top end reflects the paired small-df excess of §4.3, which moves the bound from 0.125% to about 0.135%. For `equivalent`, the rate at θ = −δ is the same by symmetry: 0.05–0.13%.
- **The workaround's real error.** Its "confirmation" is wrong 5% of the time at θ = δ with the recommended boundaries, and 11–12% with today's engine. With today's engine at σ = 2δ, it even "confirms" that a change won't improve the metric when the change actually improves it by 1.5δ, 3.8% of the time.
- **The price.** Native null claims cost seeds. At σ = δ, `equivalent` needs 51 seeds per arm to establish a true null with 92% probability; the workaround needs 15 for an unreplicated, 5%-error answer.
- **When the cap binds.** At σ = 2δ the 100-seed cap leaves 19–36% of true nulls unestablished. Those mostly end INCONCLUSIVE, which is the honest outcome when the noise is twice the effect of interest.
- **"Established at θ = 0.5δ" is not an error** for null claims: |0.5δ| < δ, so the claim is true. The column shows how fast power falls as θ approaches the boundary.

### 8.6 Why native support beats the prompt workaround

1. **Ledger semantics.** The verdict refers to the claim as written. A reader never has to invert "refuted".
2. **Error control.** A workaround "confirmation" is a single-stage result at level 0.05 (0.117 with today's boundaries). It is never replicated and never becomes a finding. A native null finding is replicated, with error ≤ 0.125%.
3. **"No effect" vs "worse".** The workaround's REFUTED also fires when the change is confidently *worse*, which contradicts an "equivalent" claim. Native `equivalent` refutes that case instead of confirming it.
4. **No evidence is wasted.** A refuted null claim feeds the improvement pipeline (§8.4).

The workaround is a reasonable stopgap until this is implemented. Keep `prediction` as free text either way.

**A possible fourth direction, not recommended yet.** `not_worse` (non-inferiority, θ > −δ; FDA 2016) would let simplification or removal changes merge when they don't hurt. It needs a merge policy and guardrails for "simpler", so it is left out here.

### 8.7 Spec additions for claim direction

- **`prereg.py`**
  - Add `direction: str = "improves"` to `Preregistration` (enum: `improves`, `no_improvement`, `equivalent`) and validate it in `build()`.
  - Null directions force `type = explanation`. Reject `type = improvement` with a null direction.
  - The field goes into the canonical JSON and the SHA-256. Old pre-registrations without it read as `improves`.
- **`toolserver.py` / `prompts.py`**
  - Add `direction` (with the descriptions from §8.1) to `lock_preregistration`, `propose_hypothesis` and `report_surprise`.
  - Replace the "must be phrased as a predicted improvement" instruction with: "state the claim and its direction; `no_improvement` if you predict it won't help by min_effect, `equivalent` if you predict no meaningful effect either way."
- **`verdicts.py`**
  - `decide(cmp, min_effect, a_k, b_k, b2_k, *, direction, final)` implements the §8.2 table.
  - `Comparison` gains `p_gt` and `p_neg`.
  - `nominal_levels` is also called with α_R/2 for `equivalent`.
  - Reason text names the direction, for example "supported: no meaningful effect — interval [−0.004, 0.006] inside ±0.01".
- **`engine.py`**
  - `plan_n_max` takes the direction (§8.3).
  - `_replicate` never merges for null directions; it records a finding with `merge_commit = None` and tags it, as explanations do today.
  - On a REFUTED null claim, emit a surprise and offer the matching `improves` hypothesis for direct replication (§8.4).
  - `_doubt` uses the same direction.
- **Tests**
  - A Monte Carlo test of the intersection–union level at θ = ±δ: P(SUPPORTED) ≤ α_stage + 3 SE per stage.
  - For one fixed dataset and look schedule, a look that SUPPORTS an `improves` claim REFUTES the matching `no_improvement` claim when α_stage = α_R. The converse holds under the same condition.

## Reproducing the numbers

The scripts are in this session's scratchpad (not in the repo), at `/private/tmp/claude-501/s/525925577435/scratchpad/sim/`:

| Script | What it does |
|---|---|
| `vsim.py` | Vectorized simulator and Lan–DeMets solver |
| `check.py` | Checks the solver against known boundaries and the engine's `verdicts.decide` (0 mismatches) |
| `final.py` | Main grid |
| `fmt2.py` | Turns the grid into tables |
| `tune.py`, `tune2.py` | Budget dials |
| `tests_validity.py` | Fixed-n test validity |
| `stream_fdr.py` | Online FDR against replication |
| `calibrate.py` | Power against n_max |
| `null_sim.py` | "No effect" claims: `equivalent` and `no_improvement`, against the workaround (§8.5) |

The scratchpad can be cleared, so a copy of the scripts, raw outputs and verified bibliography notes is also in `~/Library/Application Support/Claude/side-session-notes/local_935dc518-6f26-4b56-af28-a852b014a78e/verdict-sim/`. Run them with `engine/.venv/bin/python` and `PYTHONHASHSEED=0`. The full grid takes about 5 minutes on 8 cores.

---

## References

**Sequential testing and equivalence**
- Armitage, P., McPherson, C. K., & Rowe, B. C. (1969). Repeated significance tests on accumulating data. *JRSS-A* 132(2):235–244. doi:10.2307/2343787
- Pocock, S. J. (1977). Group sequential methods in the design and analysis of clinical trials. *Biometrika* 64(2):191–199. doi:10.1093/biomet/64.2.191
- O'Brien, P. C., & Fleming, T. R. (1979). A multiple testing procedure for clinical trials. *Biometrics* 35(3):549–556. doi:10.2307/2530245
- Lan, K. K. G., & DeMets, D. L. (1983). Discrete sequential boundaries for clinical trials. *Biometrika* 70(3):659–663. doi:10.1093/biomet/70.3.659
- Jennison, C., & Turnbull, B. W. (1989). Interim analyses: the repeated confidence interval approach. *JRSS-B* 51(3):305–334. doi:10.1111/j.2517-6161.1989.tb01433.x
- Jennison, C., & Turnbull, B. W. (1999 [©2000]). *Group Sequential Methods with Applications to Clinical Trials*. Chapman & Hall/CRC. doi:10.1201/9780367805326. 2nd ed. (2025), *Group Sequential and Adaptive Methods for Clinical Trials*.
- Proschan, M. A., Follmann, D. A., & Waclawiw, M. A. (1992). Effects of assumption violations on type I error rate in group sequential monitoring. *Biometrics* 48(4):1131–1143. doi:10.2307/2532704
- Bauer, P., & Köhne, K. (1994). Evaluation of experiments with adaptive interim analyses. *Biometrics* 50(4):1029–1041. doi:10.2307/2533441
- Lehmacher, W., & Wassmer, G. (1999). Adaptive sample size calculations in group sequential trials. *Biometrics* 55(4):1286–1290. doi:10.1111/j.0006-341X.1999.01286.x
- U.S. FDA (2019). *Adaptive Designs for Clinical Trials of Drugs and Biologics: Guidance for Industry.* https://www.fda.gov/media/78495/download
- U.S. FDA (2016). *Non-Inferiority Clinical Trials to Establish Effectiveness: Guidance for Industry.* https://www.fda.gov/media/78504/download
- Schuirmann, D. J. (1987). A comparison of the two one-sided tests procedure and the power approach for assessing the equivalence of average bioavailability. *J. Pharmacokinet. Biopharm.* 15(6):657–680. doi:10.1007/BF01068419
- Lakens, D. (2017). Equivalence tests: a practical primer for t tests, correlations, and meta-analyses. *Soc. Psychol. Personal. Sci.* 8(4):355–362. doi:10.1177/1948550617697177
- Lakens, D., Scheel, A. M., & Isager, P. M. (2018). Equivalence testing for psychological research: a tutorial. *AMPPS* 1(2):259–269. doi:10.1177/2515245918770963
- Berger, R. L., & Hsu, J. C. (1996). Bioequivalence trials, intersection-union tests and equivalence confidence sets. *Statist. Sci.* 11(4):283–319. doi:10.1214/ss/1032280304
- Jennison, C., & Turnbull, B. W. (1993). Sequential equivalence testing and repeated confidence intervals, with applications to normal and binary responses. *Biometrics* 49(1):31–43. doi:10.2307/2532600

**Anytime-valid inference**
- Lai, T. L. (1976). On confidence sequences. *Ann. Statist.* 4(2):265–280. doi:10.1214/aos/1176343406
- Johari, R., Koomen, P., Pekelis, L., & Walsh, D. (2022). Always valid inference: continuous monitoring of A/B tests. *Operations Research* 70(3):1806–1821. doi:10.1287/opre.2021.2135
- Howard, S. R., Ramdas, A., McAuliffe, J., & Sekhon, J. (2021). Time-uniform, nonparametric, nonasymptotic confidence sequences. *Ann. Statist.* 49(2):1055–1080. doi:10.1214/20-AOS1991
- Vovk, V., & Wang, R. (2021). E-values: calibration, combination and applications. *Ann. Statist.* 49(3):1736–1754. doi:10.1214/20-AOS2020
- Grünwald, P., de Heide, R., & Koolen, W. (2024). Safe testing. *JRSS-B* 86(5):1091–1128. doi:10.1093/jrsssb/qkae011
- Ramdas, A., Grünwald, P., Vovk, V., & Shafer, G. (2023). Game-theoretic statistics and safe anytime-valid inference. *Statist. Sci.* 38(4):576–601. doi:10.1214/23-STS894
- Pérez-Ortiz, M. F., Lardy, T., de Heide, R., & Grünwald, P. D. (2024). E-statistics, group invariance and anytime-valid testing. *Ann. Statist.* 52(4):1410–1432. doi:10.1214/24-AOS2394
- Wang, H., & Ramdas, A. (2025). Anytime-valid t-tests and confidence sequences for Gaussian means with unknown variance. *Sequential Analysis* 44(1). doi:10.1080/07474946.2024.2428245 (arXiv:2310.03722, 2023)
- Gönen, M., Johnson, W. O., Lu, Y., & Westfall, P. H. (2005). The Bayesian two-sample t test. *Am. Stat.* 59(3):252–257. doi:10.1198/000313005X55233

**Multiplicity and replication**
- Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery rate. *JRSS-B* 57(1):289–300. doi:10.1111/j.2517-6161.1995.tb02031.x
- Benjamini, Y., & Yekutieli, D. (2001). The control of the false discovery rate in multiple testing under dependency. *Ann. Statist.* 29(4):1165–1188. doi:10.1214/aos/1013699998
- Foster, D. P., & Stine, R. A. (2008). α-investing. *JRSS-B* 70(2):429–444. doi:10.1111/j.1467-9868.2007.00643.x
- Javanmard, A., & Montanari, A. (2018). Online rules for control of false discovery rate and false discovery exceedance. *Ann. Statist.* 46(2):526–554. doi:10.1214/17-AOS1559. LOND was introduced in their 2015 arXiv:1502.06197.
- Ramdas, A., Yang, F., Wainwright, M. J., & Jordan, M. I. (2017). Online control of the false discovery rate with decaying memory. *NeurIPS 30*, 5650–5659.
- Ramdas, A., Zrnic, T., Wainwright, M. J., & Jordan, M. I. (2018). SAFFRON. *ICML*, PMLR 80:4286–4294.
- Tian, J., & Ramdas, A. (2019). ADDIS. *NeurIPS 32*, 9388–9396.
- Zrnic, T., Ramdas, A., & Jordan, M. I. (2021). Asynchronous online testing of multiple hypotheses. *JMLR* 22(33):1–39.
- Xu, Z., & Ramdas, A. (2024). Online multiple testing with e-values. *AISTATS*, PMLR 238:3997–4005.
- Robertson, D. S., Wason, J. M. S., & Ramdas, A. (2023). Online multiple hypothesis testing. *Statist. Sci.* 38(4):557–575. doi:10.1214/23-STS901
- Held, L. (2020). A new standard for the analysis and design of replication studies. *JRSS-A* 183(2):431–448. doi:10.1111/rssa.12493
- Held, L. (2024). Beyond the two-trials rule. *Stat. Med.* 43(26):5023–5042. doi:10.1002/sim.10055
- Ioannidis, J. P. A. (2005). Why most published research findings are false. *PLoS Med.* 2(8):e124. doi:10.1371/journal.pmed.0020124
- Benjamin, D. J., et al. (2018). Redefine statistical significance. *Nat. Hum. Behav.* 2(1):6–10. doi:10.1038/s41562-017-0189-z
- Dwork, C., Feldman, V., Hardt, M., Pitassi, T., Reingold, O., & Roth, A. (2015). The reusable holdout: preserving validity in adaptive data analysis. *Science* 349(6248):636–638. doi:10.1126/science.aaa9375

**Power and sample size**
- Browne, R. H. (1995). On the use of a pilot sample for sample size determination. *Stat. Med.* 14:1933–1940. doi:10.1002/sim.4780141709
- Kieser, M., & Wassmer, G. (1996). On the use of the upper confidence limit for the variance from a pilot sample for sample size determination. *Biometrical Journal* 38(8). doi:10.1002/bimj.4710380806
- Wittes, J., & Brittain, E. (1990). The role of internal pilot studies in increasing the efficiency of clinical trials. *Stat. Med.* 9(1–2):65–72. doi:10.1002/sim.4780090113
- Kieser, M., & Friede, T. (2003). Simple procedures for blinded sample size adjustment that do not affect the type I error rate. *Stat. Med.* 22(23):3571–3581. doi:10.1002/sim.1585

**Variance and testing in ML**
- Bouthillier, X., Delaunay, P., Bronzi, M., et al. (2021). Accounting for variance in machine learning benchmarks. *MLSys 3*. arXiv:2103.03098
- Agarwal, R., Schwarzer, M., Castro, P. S., Courville, A., & Bellemare, M. G. (2021). Deep reinforcement learning at the edge of the statistical precipice. *NeurIPS*. arXiv:2108.13264
- Dror, R., Shlomov, S., & Reichart, R. (2019). Deep dominance – how to properly compare deep neural models. *ACL*, 2773–2785.
- Dror, R., Baumer, G., Shlomov, S., & Reichart, R. (2018). The hitchhiker's guide to testing statistical significance in natural language processing. *ACL*, 1383–1392.
- Ulmer, D., Hardmeier, C., & Frellsen, J. (2022). deep-significance: easy and meaningful statistical significance testing in the age of neural networks. arXiv:2204.06815
- Colas, C., Sigaud, O., & Oudeyer, P.-Y. (2018). How many random seeds? Statistical power analysis in deep reinforcement learning experiments. arXiv:1806.08295
- Colas, C., Sigaud, O., & Oudeyer, P.-Y. (2019). A hitchhiker's guide to statistical comparisons of reinforcement learning algorithms. arXiv:1904.06979
- Henderson, P., Islam, R., Bachman, P., Pineau, J., Precup, D., & Meger, D. (2018). Deep reinforcement learning that matters. *AAAI*, 3207–3214.
- Picard, D. (2021). torch.manual_seed(3407) is all you need. arXiv:2109.08203
- Summers, C., & Dinneen, M. J. (2021). Nondeterminism and instability in neural network optimization. *ICML*, PMLR 139. arXiv:2103.04514
- Zhuang, D., Zhang, X., Song, S. L., & Hooker, S. (2022). Randomness in neural network training: characterizing the impact of tooling. *MLSys*. arXiv:2106.11872
- Pham, H. V., et al. (2020). Problems and opportunities in training deep learning software systems: an analysis of variance. *ASE*. doi:10.1145/3324884.3416545
- Dodge, J., Ilharco, G., Schwartz, R., Farhadi, A., Hajishirzi, H., & Smith, N. A. (2020). Fine-tuning pretrained language models: weight initializations, data orders, and early stopping. arXiv:2002.06305
- Mosbach, M., Andriushchenko, M., & Klakow, D. (2021). On the stability of fine-tuning BERT. *ICLR*. arXiv:2006.04884
- Reimers, N., & Gurevych, I. (2017). Reporting score distributions makes a difference. *EMNLP*, 338–348.
- Card, D., et al. (2020). With little power comes great responsibility. *EMNLP*, 9263–9274.
- Jordan, K. (2024). On the variance of neural network training with respect to test sets and distributions. *ICLR*. arXiv:2304.01910
- Sellam, T., et al. (2022). The MultiBERTs: BERT reproductions for robustness analysis. *ICLR*. arXiv:2106.16163
- Dietterich, T. G. (1998). Approximate statistical tests for comparing supervised classification learning algorithms. *Neural Computation* 10(7):1895–1923. doi:10.1162/089976698300017197
- Benavoli, A., Corani, G., Demšar, J., & Zaffalon, M. (2017). Time for a change: a tutorial for comparing multiple classifiers through Bayesian analysis. *JMLR* 18(77):1–36.
- Miller, E. (2024). Adding error bars to evals: a statistical approach to language model evaluations. arXiv:2411.00640
