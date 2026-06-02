# Forecasting Pipeline — Research-Backed Architecture Analysis v1

Generated: 2026-06-02

---

## Table of Contents

1. [Executive Summary](#executive-summary)
2. [Flaw #1: No Hierarchical Reconciliation](#flaw-1-no-hierarchical-reconciliation)
3. [Flaw #2: No Proper Sparse/Intermittent Demand Handling](#flaw-2-no-proper-sparseintermittent-demand-handling)
4. [Flaw #3: No Cold-Start Mechanism](#flaw-3-no-cold-start-mechanism)
5. [Flaw #4: Double Echo / Feedback Loop](#flaw-4-double-echo--feedback-loop)
6. [Flaw #5: Lunar Calendar Handled Poorly](#flaw-5-lunar-calendar-handled-poorly)
7. [Flaw #6: Graph Structure Underutilized](#flaw-6-graph-structure-underutilized)
8. [Synthesis: Recommended Architecture](#synthesis-recommended-architecture)
9. [Action Priority Matrix](#action-priority-matrix)
10. [References](#references)

---

## Executive Summary

This document synthesizes findings from ~40 research papers (2022–2026) across 6 major architectural flaws in the current demand forecasting pipeline. Each section identifies the flaw, summarizes the relevant research, and provides an actionable recommendation grounded in published results.

**The three highest-leverage fixes are:**

1. **Double Echo Mitigation** (Fix #4) — Low effort, catastrophic failure mode. Separate training data into pristine (pre-agent) and agent-influenced pools. Train a small delta-correction model. Add holdout monitoring. Do this immediately.

2. **Sparse/Intermittent Demand Handling** (Fix #2) — Medium effort, directly impacts majority of node-SKU pairs. SHOS-augmented single-stage LightGBM matches complex two-stage architectures. 50% MAE reduction demonstrated on 56K time series.

3. **Eliminate Macro-Local Inconsistency** (Fix #1) — Low effort, structural cleanup. Remove the independent macro model. Train only at local level, bottom-up sum for aggregation. If macro model kept for additional signals, reconcile via MinT(Shrink). Cross-temporal reconciliation (daily→weekly) can be added later.

---

## Flaw #1: Dual Independent Models Produce Incoherent Forecasts

### Current State

Two independent models run at different hierarchy levels: district-level XGBoost (macro) and node-level LightGBM (local). Their outputs are blended with fixed weights (0.7 local / 0.2 macro / 0.1 neighbor), but because they train on different data at different granularities, the macro forecast for a district will never equal the sum of local node forecasts in that district. No cross-temporal consistency (daily ↔ weekly).

**Correction:** The raw transaction data naturally aggregates from local node → upazila → district (multiple local nodes form a global node). Bottom-up summing of local forecasts would be coherent — the problem is that a separate macro model exists alongside the local model, creating artificial inconsistency.

### Research Summary

**MinTrace (MinT)** — Wickramasuriya, Hyndman et al. (2019, JASA) established the optimal minimum-variance unbiased reconciliation approach. Key findings:

- Closed-form solution: `P = (S'W⁻¹S)⁻¹S'W⁻¹` where S is the summation matrix and W is base forecast error covariance
- MinT(Shrink) consistently beats bottom-up, top-down, and OLS across all hierarchy levels
- Shrinkage estimator for W avoids non-identifiability problem that plagues GLS
- 10% hourly / 3% daily improvement over incoherent base forecasts (tested on natural gas demand, Energies 2024)
- Prediction intervals from reconciled forecasts are provably tighter

**FlowRec** (arXiv 2505.03955, 2025) — Major advance beyond MinT:

- Reformulates reconciliation as network flow optimization: O(n² log n) vs MinT's O(n³)
- Extends beyond trees to general graph structures (cycles, multi-path distribution networks)
- Proves equivalence to MinT for tree hierarchies while eliminating covariance estimation
- Dynamic updates with optimality guarantees — when forecasts improve incrementally, initial reconciliation stays optimal
- 3-40x speedup over MinT for sparse networks
- Memory: 7x reduction vs MinT

**Cross-Temporal Reconciliation** (Kourentzes & Athanasopoulos, 2019; Di Fonzo & Girolimetto, 2023a):

- Combines cross-sectional AND temporal hierarchy simultaneously
- Sequential approach: first-cross-sectional-then-temporal (or vice versa) equals optimal when error covariance is constant across dimensions
- Optimal combination with Kronecker-separable covariance: best accuracy-compute tradeoff
- 2025 iteration: 18x faster than MinT with equivalent accuracy

**Learnable Projection** (Tsiourvas et al., ICML 2024):

- End-to-end learned oblique projection layer in neural forecaster
- Outperforms fixed projection (orthogonal, MinT) by learning dataset-specific weights
- Most relevant if rebuilding with deep learning; overkill for current LightGBM approach

### Actionable Recommendation

1. **Immediate (rethink macro model)**: The cleanest fix is to eliminate the independent macro model entirely. Train only at the local node level, then bottom-up sum to get district forecasts — this naturally preserves coherence since the data structure already supports it. Keep the macro model only if it adds information the local model cannot capture (e.g., district-wide economic indicators, supply constraints that affect all nodes equally). If kept, reconcile via MinT(Shrink).

2. **Short-term**: Add cross-temporal reconciliation (`daily_node → weekly_node`) using iterative MinT. This is independent of the cross-sectional hierarchy and addresses a genuine gap.

3. **Medium-term**: If graph structure extends beyond pure tree (multi-warehouse, cross-district flows), use FlowRec for O(n² log n) performance. This also enables the graph-based features from Flaw #6.

### Key References

- Wickramasuriya, Athanasopoulos & Hyndman (2019). "Optimal Forecast Reconciliation for Hierarchical and Grouped Time Series Through Trace Minimization." JASA, 114(526), 804-819.
- Tsiourvas et al. (2024). "Learning Optimal Projection for Forecast Reconciliation of Hierarchical Time Series." ICML 2024.
- FlowRec (2025). "Hierarchical Forecast Reconciliation on Networks: A Network Flow Optimization Formulation." arXiv 2505.03955.
- Di Fonzo & Girolimetto (2023a). "Cross-temporal forecast reconciliation: Optimal combination method and heuristic alternatives." International Journal of Forecasting, 39(1), 39-57.

---

## Flaw #2: No Proper Sparse/Intermittent Demand Handling

### Current State

LightGBM with `select_dtypes` silently drops non-numeric columns. `min_data_in_leaf=20` causes "0 features" for small nodes. Seed data has only 10 of 495 nodes with usable features. No zero-inflation modeling. No stockout detection. The majority of node-SKU pairs have zero or near-zero transactions.

### Research Summary

**SHOS Framework** (Smoothed Hybrid Occurrence-Size, PMC 2025):

- Generates adaptive per-series estimates of demand occurrence probability and conditional size via sparsity-aware exponential smoothing
- Augments feature set with these estimates → feeds single-stage LightGBM regressor
- **Key result**: single-stage + SHOS matches or beats two-stage hurdle models
- 50% MAE reduction, 40% WMAPE reduction in highly intermittent segments
- Controlled ablation: feature engineering dominates architectural complexity
- Wilcoxon signed-rank p < 0.001 across 11-fold cross-validation
- No error propagation from classifier → regressor (unlike two-stage)
- Tested on 56,000 spare-part time series, 1.4M observations

**Switch-Hurdle Transformer** (arXiv 2602.22685, 2026):

- MoE encoder + cross-attention AR decoder + shared hurdle head
- Top-1 expert routing (STE backward pass): forces expert specialization
- Negative Binomial for positive-count component (handles overdispersion)
- State-of-the-art WRMSSE on M5 benchmark
- Beats TFT and PatchTST on both M5 and proprietary retail dataset
- Most relevant if rebuilding with deep learning

**Two-Stage Models** (Multiple sources, consistent findings):

- Stage 1: Classifier (P(demand > 0)) — global CatBoost/LightGBM (pooled across series) beats per-series models
- Stage 2: Regressor (E[demand | demand > 0]) — simple exponential smoothing often beats ML
- Critical insight: globally pooled classification > per-series classification for occurrence prediction
- Croston's intuition (separating occurrence from size) is validated, but best when both stages use global (pooled) models

**Stockout Detection** (Svetunkov & Sroginis, 2025):

- AID (Automatic Identification of Demand): Geometric-distribution-based stockout detection
- Distinguishes artificial zeroes (stockouts) from natural zeroes (genuinely zero demand)
- Without this step, models treat censored demand as real — systematically underestimating true demand
- After removing stockouts, classify into regular/smooth intermittent/lumpy intermittent
- Different demand types need different features

**Demand Type Classification** (arXiv 2504.05894, 2025):

- Not all zero-inflated demand is the same. Smooth intermittent (frequent small orders) needs different features than lumpy intermittent (rare large orders)
- LightGBM with type-aware features improves accuracy across both categories
- The distinction between count vs fractional demand matters less for accuracy but matters for inventory decisions

### Actionable Recommendation

1. **Immediate**: Implement ghost demand detection (already have IsolationForest — use it as stockout detector). Filter training data: flag stockout periods, estimate true latent demand with EM correction.

2. **Short-term**: Implement SHOS features:
   - `alpha_occurrence = EWMA of demand/non-demand indicator`
   - `alpha_size = EWMA of conditional positive demand`
   - `intermittency_score = proportion of zero periods in window`
   - `coefficient_of_variation = std(demand) / mean(demand)`
   - Augment existing feature set. Use single-stage LightGBM regressor.

3. **If SHOS insufficient**: Add two-stage decomposition. Global CatBoost for occurrence, LightGBM Tweedie for conditional size. Evaluate SHOS vs two-stage on held-out test set — the literature says SHOS will match or beat two-stage for less complexity.

4. **DO NOT**: Switch to deep learning (Switch-Hurdle, Transformer) at this scale. The literature is clear that feature-rich tree models match or beat neural approaches for intermittent demand at this volume. Deep learning adds deployment complexity without accuracy benefit.

### Key References

- SHOS Framework (2025). "Primacy of feature engineering over architectural complexity for intermittent demand forecasting." PMC, Nature.
- Switch-Hurdle Transformer (2026). arXiv 2602.22685.
- Svetunkov & Sroginis (2025). "Model Based Demand Classification." Open Forecasting blog + working paper.
- Reframing Demand Forecasting (2022). Sustainability, 14(15), 9295.

---

## Flaw #3: No Cold-Start Mechanism

### Current State

New node or SKU → NaN forecast or 0. RecSys has `DEFAULT_AFFINITY = 0.1` hardcoded. No transfer learning. No meta-learning. No similarity-based fallback.

### Research Summary

**F-FOMAML** (Xu et al., 2024 — JD.com + vending machine):

- GNN-enhanced meta-learning: GNN selects most relevant source tasks (existing node-SKU pairs) for each new cold-start task
- FOMAML: first-order MAML avoids expensive second-order gradients (33% faster training)
- 26.24% MAE reduction on internal dataset, 10.18% over GNN-only baselines
- Theoretical guarantee: excess risk decreases as number of training tasks increases
- Framework: meta-learner initializes parameters → task-specific fine-tuning → aggregate gradients → update meta-parameters
- Requires: task definition (each node-SKU = task), proxy data, GNN for relevance scoring

**Transfer Learning via Pooling** (Lei et al., 2025 — JD.com, Walmart):

- Pool category-level sales as regularization for product-level prediction
- Transfer learning + gradient boosting: 9% improvement over JD.com production model
- Characterized error bounds for linear case
- Generalizes across datasets (tested on JD.com + Walmart)
- 0.01-0.29 RMB cost reduction per unit sold

**Hierarchical Meta-Learning** (M5 Competition + Amazon, 2025):

- Transformer-TCN + MAML: reduce cold-start errors by 32%
- Requires only 7 days of observations
- Category-aware task sampling: group similar products for meta-training
- Probabilistic few-shot adaptation (P10/P50/P90)
- Deployed at multinational retailer: $2.3M annual savings

**Similarity-Based Transfer (Spatial GNNs, 2025):**

- Transfer demand from similar existing stores to new locations
- Spatial GNN with attention: 33% MAE improvement over ARIMA/linear regression
- Map: store features (demographics, location, capacity) → node embeddings → transfer
- Tested on 100 existing + 20 new store locations

**Meta-Learned Similarity Weighting** (Fashion Retail, Springer 2026):

- Learn which features predict transferability via meta-learning
- Bootstrap + meta-weighting: similarity-weighted demand from cluster members
- RMSE 10.95, Precision@10 73.9%
- EM correction + visual features + similarity weighting
- Most relevant framework for cold start in multimodal settings

### Actionable Recommendation

1. **Immediate**: Implement similarity-weighted fallback. Cluster existing nodes by (district, node_type, capacity). Cluster products by (category, base_price, holding_cost). For cold-start (node, product): find nearest cluster centroid, transfer mean demand weighted by similarity.

2. **Short-term**: Add F-FOMAML meta-learning layer. Define tasks as (node, product) pairs. Use GNN on Neo4j graph for task selection (identify most similar existing node-product combinations). Train meta-learner on data-rich nodes. Fine-tune on cold-start with as few as 7 days of data.

3. **Long-term**: Replace similarity-weighted fallback with end-to-end meta-learned transfer. The Neo4j graph naturally provides the GNN task-selection mechanism that F-FOMAML requires.

### Key References

- Xu et al. (2024). "F-FOMAML: GNN-Enhanced Meta-Learning for Peak Period Demand Forecasting with Proxy Data." Knowledge-Based Systems, 287, 111307.
- Lei et al. (2025). "Pooling and Boosting for Demand Prediction in Retail: A Transfer Learning Approach." M&SOM, 27(6), 1779-1794.
- Cold-Start Meta-Learning (2025). "Cold-Start Demand Prediction for New Products." OpenReview (M5 Competition).
- Similarity-Weighted Cold Start (2026). "Deep learning for new fashion product demand prediction." International Journal of Data Science and Analytics.

---

## Flaw #4: Double Echo / Feedback Loop

### Current State

LLM agents adjust forecasts → model trains on agent-adjusted data → learns to replicate agent behavior → feedback loop amplifies. No mitigation exists. This is the most dangerous flaw.

### Research Summary

**Model Collapse** (Shumailov et al., Nature 2024):

- Models trained on recursively-generated data lose tail distributions and converge to a delta function
- Process is **irreversible** once started
- Even 1% synthetic data in training causes measurable degradation
- "Model collapse" is now a well-established phenomenon across modalities (text, images, time series)

**Self-Consuming Training Loops** (arXiv 2311.16822, 2023):

- 50 generations with incremental data replacement: diversity declines by 68%
- **Accumulation prevents collapse; replacement causes it** — this is the critical insight
- Theory: test error upper-bounded under accumulation of all historical data; diverges linearly under replacement
- ≥25% fresh real data per generation slows collapse from 36% to ~11%
- Foundational result: as long as you keep ALL old data alongside new, collapse is bounded

**Echoing in Multi-Agent LLMs** (arXiv 2511.09710, 2025):

- 2500+ conversations across 66 configurations, 4 domains, major LLM providers
- Agents abandon assigned roles and mirror partners up to 70% of the time
- Persists in advanced reasoning models: 32.8% average echoing rate
- Task completion metrics mask failures: 93% of conversations "completed" despite identity drift
- Structured responses reduce echoing to 9% but don't eliminate it
- Directly relevant: supply chain was one of the 4 test domains

**LLM4RS Feedback Loops** (arXiv 2602.07442, 2026):

- LLM-generated signals amplify popularity bias over repeated recommendation cycles
- Hallucinated recommendations become self-fulfilling as models train on adjusted data
- Representation drift + polarization intensify with each cycle
- Mitigation: counterfactual data augmentation, adversarial debiasing

**LLMForecaster** (Amazon, arXiv 2412.02525, 2024):

- Fine-tunes LLM to predict `scaling_factor = log(actual / base_forecast)`
- LLM never predicts absolute demand — only the correction on top of a frozen base model
- Uses unstructured text (product descriptions, holiday proximity) as LLM context
- Statistically significant wQL improvements across 5 holiday product sets
- Holiday-Encoding Prompt captures moving holidays (Easter shifting ±35 days)

**FLAIRR-TS** (EMNLP 2025):

- Agentic framework: Forecaster + Refiner + Retrieval agents at test time
- Iterative prompt refinement without weight updates
- RAG for time series: retrieves similar historical segments
- Relevant pattern: test-time agent refinement without contaminating training data

**Verification-Based Collapse Prevention** (ICLR 2025):

- Use verifiers to filter synthetic data before adding to training set
- Even imperfect verifiers prevent model collapse
- Theoretical characterization: Gaussian mixtures + linear classifiers
- Proxy measure strongly correlates with actual collapse risk
- Verifier = any model or rule that scores synthetic data quality

### Actionable Recommendation

**All five mitigations must be applied together:**

1. **Pristine training set** (immediate): Base model trains ONLY on data that predates agent involvement. Separate training pipeline that never sees agent-adjusted targets. This is a data pipeline change, not a model change.

2. **Disjoint delta model** (immediate): Train a separate small model (LightGBM) on agent adjustment behavior. Features: agent signal features + base forecast + time features. Target: `adjustment = agent_adjusted_forecast - base_forecast`. During inference: `final = base_forecast - delta_model_prediction`. This treats agent bias as a correctable systematic error.

3. **Data accumulation** (immediate): Never discard pre-adjustment data. Store ALL raw transactions alongside agent-adjusted records. Accumulation upper-bounds test error; replacement causes divergence.

4. **Counterfactual holdout** (immediate): Maintain a holdout set that NEVER receives agent adjustments. Monthly monitor: compare model predictions on holdout vs agent-influenced data. Rising divergence = early warning of double echo onset.

5. **LLMForecaster pattern** (medium-term): Instead of retraining the base model on agent data, train a separate LLM-based correction model on top of a frozen base. Never feed agent-adjusted targets into base model training.

**DO NOT:** Re-train the base forecasting model on agent-adjusted data under any circumstances. The literature is unanimous that this causes model collapse.

### Key References

- Shumailov et al. (2024). "AI models collapse when trained on recursively generated data." Nature, 631, 755-759.
- Self-Consuming Training Loops (2023). arXiv 2311.16822.
- Echoing in Multi-Agent LLMs (2025). arXiv 2511.09710.
- LLMForecaster (2024). Amazon, arXiv 2412.02525.
- FLAIRR-TS (2025). EMNLP Findings.
- Collapse Prevention via Verification (2025). ICLR.

---

## Flaw #5: Lunar Calendar Handled Poorly

### Current State

Hardcoded date ranges for Ramadan and Eid through 2026 only. After that, all calendar features return default values (0/30). No Hijri-to-Gregorian conversion. No cyclical encoding. No gradual proximity signals. The model cannot generalize to unseen dates.

### Research Summary

**Islamic Calendar Effects Are Real and Large:**

- Ramadan increases currency in circulation by 4.13% (Riazuddin & Khan, 2002; revisited 2011)
- Effects persist across countries: Pakistan, Bangladesh, Indonesia, Malaysia, Turkey, Saudi Arabia
- Consumer prices do NOT exogenously increase during Ramadan — inflation comes from demand surge, not producer pricing
- Zilhaj (Hajj month) has similar positive effect on currency, negative on deposits
- Effects are consistent across 33-year data cycles

**Proven Approaches:**

**A) Dual-Calendar Feature Engineering (Recommended)**

- Use `hijridate` or `hijri-converter` Python library for Gregorian → Hijri date conversion
- Generate for each date: `hijri_month` (1-12), `hijri_day` (1-29/30)
- Cyclical encoding (sine/cosine) for BOTH Gregorian AND Hijri months:
  - `hijri_month_sin = sin(2π * hijri_month / 12)`
  - `hijri_month_cos = cos(2π * hijri_month / 12)`
  - Same for `hijri_day` with period 29.5
  - Same for Gregorian `month` and `day_of_year`
- Additional proximity features:
  - `days_until_ramadan` (negative = during Ramadan)
  - `days_since_ramadan_end`
  - `ramadan_proximity_signal` — 0→1 ramp starting 60 days before (continuous, not binary)
  - `days_until_eid_ul_fitr`, `days_until_eid_ul_adha`
  - `days_until_pahela_baishakh` (fixed April 14)
- The model learns shifting seasonality naturally from dual-calendar cyclical features
- No hardcoded date lists needed — works indefinitely
- Verified approach: Indonesian FMCG calendar library (adiatmaja, 2026 GitHub) uses same pattern for Ramadan proximity signal

**B) Fractional Overlap Indicators**

- When Hijri months don't align with Gregorian month boundaries, use fractional indicators
- E.g., Ramadan spans Gregorian April 2-30 = 29/30 of April = 0.97 indicator for April
- Critical for monthly-aggregated models
- Research from State Bank of Pakistan, Bank Indonesia, Bank Negara Malaysia

**C) Continuous Proximity Score Over Binary Flags**

- Binary flags miss the gradual demand ramp-up before Ramadan/Eid
- Continuous score (0-1 ramp starting 60 days before, peak at event, decay after) captures real patterns
- Tested against binary flags in Indian festival forecasting: continuous beats binary
- Same finding in Indonesian FMCG: THR bonus payout week has distinct pre-payout signal

**33-Year Cycle:**

- Hijri (354 days) and Gregorian (365 days) fully realign every ~33 years
- Within a 33-year window, each Hijri date falls ~11 days earlier each Gregorian year
- The model does NOT need to see 33 years — it needs cyclical features that encode the relative drift
- With `hijri_month_sin/cos` as features, a tree-based model naturally learns the drift pattern

### Actionable Recommendation

1. **Immediate**: Replace hardcoded date features with `hijridate` library. Add dual-calendar cyclical encoding. Add continuous proximity signals (60-day ramp for Ramadan, 30-day for Eid). Remove all hardcoded date lists.

2. **Validation**: Compare forecast accuracy before/after Islamic holidays between old (hardcoded) and new (cyclical) approaches. The cyclical encoding should match or exceed hardcoded performance for known dates and work indefinitely for future dates.

3. **Feature set to add:**
   ```
   hijri_month_sin, hijri_month_cos
   hijri_day_sin, hijri_day_cos
   days_until_ramadan, ramadan_proximity
   days_until_eid_fitr, eid_fitr_proximity
   days_until_eid_adha, eid_adha_proximity
   is_pahela_baishakh (fixed April 14 — Gregorian only)
   pahela_baishakh_proximity
   harvest_season (May/Nov/Aug — fixed to Gregorian)
   ```

### Key References

- Riazuddin & Khan (2002, 2011). "Detection and Forecasting of Islamic Calendar Effects in Time Series Data." SBP Working Papers.
- "Construction and Seasonal Patterns of Islamic Hijri Calendar Monthly Time Series." Pakistan CPI analysis.
- "Calendar variation model based on ARIMAX for forecasting sales data with Ramadhan effect" (2010). Indonesia.
- adiatmaja (2026). "FMCG Demand Forecast with Indonesian Calendar Features." GitHub.

---

## Flaw #6: Graph Structure Underutilized

### Current State

Neighbor trend is a stub returning 0.0. Neo4j has seller-product affinity scores, NEIGHBOR distances, event impact nodes, but none feed into forecasting. The 0.1 weight in hybrid formula for `w_neighbor * NT` is effectively dead code.

### Research Summary

**SupplyGraph** (Wasi et al., 2024 — Leading Bangladesh FMCG Company):

- Most directly relevant reference: same country, same problem domain
- 40 product nodes, 4 edge types (group, subgroup, plant, storage), 221 time points
- Node features: production, sales orders, delivery, factory issues
- **GAT performed best**, GCN second, MLP worst across all tasks
- DCRNN and TGCN (recurrent GNNs) beat pure RNNs for demand forecasting
- Both homogeneous and heterogeneous graph formulations tested
- Key insight: supply chain graphs improve forecasting even with simple graph construction

**GraphDeepAR** (arXiv 2401.13096):

- GNN encoder (graph convolution) + DeepAR decoder = probabilistic forecasts
- Graph built from article attribute similarity (cosine on meta-data) — no pre-defined structure needed
- Outperforms standard DeepAR consistently across 3 real-world retail datasets
- Produces article embeddings useful for downstream tasks
- Key insight: similarity-based graph construction works when domain-specific graph not available

**Causal GAT-LSTM** (Journal of Intelligent Manufacturing, 2026):

- DYNOTEARS discovers causal structure from time series → regularizes GAT attention weights
- 12.27% RMSE reduction, 40.19% R² improvement over non-causal GAT-LSTM
- Ablation confirms improvement comes from causal structure, not arbitrary graph regularization
- Causal edges weighted by discovered strength, not binarized
- 2-3 day propagation delays learned automatically

**Graph-Based Supply Prediction** (arXiv 2404.07523):

- Attention-based GNN for simultaneous supply + inventory + demand prediction across network
- Tested at global consumer goods company scale
- Enables network-wide consistent predictions rather than per-node independent

**GCN for Macroeconomic Demand** (MDPI Future Internet, 2026):

- GCN on causal dependency graph: demand + macroeconomic indicators as nodes
- Captures abrupt changes that LSTM/MLP smooth over
- AdaBoost learns edge weights from feature importance
- SHAP analysis confirms causal graph structure improves predictions during regime changes

**Neo4j-Specific Relevance:**

- Your existing Neo4j SKG already has `(SellerNode)-[:AFFINITY {score}]->(Product)` from LightFM RecSys
- `(SellerNode)-[:NEIGHBOR {distance_km}]->(SellerNode)` edges exist but unused
- `(SellerNode)-[:HAS_INTENT]->(Intent)` and `(SellerNode)-[:HAS_SIGNAL]->(PastSignal)` from agent pipeline
- EKG has event→region→product impact structure
- This graph maps directly to GNN input: nodes = sellers + products, edges = affinity + neighbor + intent

### Actionable Recommendation

1. **Immediate (high priority, low effort)**: Fix the neighbor trend stub at `forecasting/neighbor.py:7-20`. Query Neo4j for each node: `MATCH (n:SellerNode {node_id: $id})-[:NEIGHBOR]-(neighbor) RETURN neighbor.node_id`. Pull demand for neighbors. Compute `avg_p90_trend_7d` as weighted average (weight = 1/distance_km). This alone recovers the 0.1 hybrid weight.

2. **Short-term**: Add graph-derived features to LightGBM model:
   - `avg_neighbor_affinity_score` — mean RecSys affinity across neighbors
   - `num_neighbors_within_50km` — count of nearby sellers
   - `affinity_rank_in_district` — RecSys rank for this node-product
   - `nearest_hub_distance` — distance to nearest warehouse/distributor
   - Extract from Neo4j during feature engineering step

3. **Medium-term**: Build GNN forecasting model. Start simple: homogeneous GCN/GAT on product graph (same-category / same-plant edges, following SupplyGraph pattern). Predict demand for all products simultaneously. Compare against tree-based + graph features baseline.

4. **Long-term**: Heterogeneous GNN (node types = seller, product; edge types = affinity, neighbor, intent) with causal regularization (DYNOTEARS). Probabilistic decoder for uncertainty. End-to-end training.

### Key References

- Wasi et al. (2024). "SupplyGraph: A Benchmark Dataset for Supply Chain Planning using Graph Neural Networks." arXiv 2401.15299.
- GraphDeepAR (2024). "Probabilistic Demand Forecasting with Graph Neural Networks." arXiv 2401.13096.
- Causal GAT-LSTM (2026). Journal of Intelligent Manufacturing.
- GNN-based Supply Prediction (2024). arXiv 2404.07523.

---

## Synthesis: Recommended Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│  DATA LAYER — Pristine (Pre-Agent) Only                            │
│                                                                     │
│  Raw Transactions → Ghost Demand Detection (IsolationForest)        │
│                   → Stockout Correction (EM)                        │
│                   → SHOS Features (sparsity-aware smoothing)        │
│                   → Dual Calendar Features (hijridate + cyclical)   │
│                   → Lag Features + Rolling Stats                    │
│                   → Graph Features (from Neo4j: affinity, neighbor) │
│                                                                     │
│  ↓ All training data is pre-agent. Agent adjustments NEVER enter    │
│  ↓ this pipeline as training targets.                               │
├─────────────────────────────────────────────────────────────────────┤
│  BASE FORECASTER (Trained on pristine data only)                   │
│                                                                     │
│  Option A (LightGBM + SHOS — recommended starting point):           │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │  Single-stage LightGBM Regressor                              │   │
│  │  Features: SHOS + lags + dual calendar + graph + node/product │   │
│  │  Objective: Tweedie (handles zero-inflated counts)            │   │
│  │  Per node-product: produces p10/p50/p90 via quantile loss     │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                                                                     │
│  Option B (Two-Stage — if SHOS insufficient after evaluation):      │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │  Stage 1: Global CatBoost Classifier → P(demand > 0)          │   │
│  │  Stage 2: LightGBM Regressor (Tweedie) → E[demand | > 0]     │   │
│  │  Final = P(>0) × E[|>0]                                       │   │
│  │  (Separate error monitoring per stage)                        │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                                                                     │
│  ↓ Base forecasts for all nodes at local level only               │
│  ↓ (aggregation is bottom-up sum → natural coherence)             │
├─────────────────────────────────────────────────────────────────────┤
│  HIERARCHICAL AGGREGATION (Not Reconciliation)                    │
│                                                                     │
│  Local node forecasts are bottom-up summed:                        │
│  │                                                                 │
│  │  node_daily → upazila_daily → district_daily (by summing)       │
│  │  district_daily → district_weekly (by summing)                  │
│  │                                                                 │
│  Since the data structure already has local_node_ids that roll     │
│  into global nodes, bottom-up aggregation preserves coherence.     │
│  No separate macro model needed — cross-temporal (daily→weekly)    │
│  reconciliation via MinT if desired, but simple summing works.     │
│                                                                     │
│  If a macro model is kept for additional signals (district-wide    │
│  economic factors), reconcile it with bottom-up aggregate via      │
│  MinT(Shrink) to resolve any divergence.                           │
│                                                                     │
│  ↓ Coherent forecasts ready for agent adjustments                 │
├─────────────────────────────────────────────────────────────────────┤
│  AGENT ADJUSTMENT LAYER (Separate, post-reconciliation)            │
│                                                                     │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │  Agent adjustments are EXOGENOUS inputs, NOT training targets │   │
│  │  │                                                            │   │
│  │  ├── Local Agent: seller requests → local multiplier         │   │
│  │  ├── Central Agent: macro events → central multiplier        │   │
│  │  └── These apply on top of base forecast at inference time   │   │
│  │                                                              │   │
│  │  Delta Model (separate LightGBM):                            │   │
│  │  - Trained on (base_forecast, agent_features, actual_demand)  │   │
│  │  - Predicts adjustment bias: E[agent_adjustment | features]  │   │
│  │  - Subtracted during inference: final = base - predicted_bias│   │
│  └──────────────────────────────────────────────────────────────┘   │
│                                                                     │
│  ↓ Final forecast with agent context but no echo contamination    │
├─────────────────────────────────────────────────────────────────────┤
│  DOUBLE ECHO MONITORING                                            │
│                                                                     │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │  Counterfactual Holdout: monthly comparison of model perf    │   │
│  │  on pristine holdout vs agent-influenced production data     │   │
│  │  Alert if divergence > threshold (early collapse warning)    │   │
│  │                                                              │   │
│  │  Data Accumulation: retain ALL raw + agent-adjusted history  │   │
│  │  Never discard — accumulation bounds test error              │   │
│  └──────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────┘
```

### Cold-Start Path (Separate Inference Path)

```
New node/SKU with zero history:

  1. Cluster assignment: find nearest node cluster and product cluster
     (by features: district, type, capacity / category, price, holding_cost)
  
  2. Similarity-weighted transfer: weighted mean demand from cluster members
     Weight = cosine similarity (node features) × cosine similarity (product features)
  
  3. F-FOMAML meta-learning (medium-term):
     - GNN on Neo4j selects most similar existing tasks
     - Meta-learned initialization → fine-tune on 7+ days of new data
  
  4. Fall through hierarchy: if node-level insufficient, use upazila-level
     mean, then district-level mean
```

---

## Action Priority Matrix

| # | Flaw | Impact | Effort | Risk if Not Done | Recommendation | Priority |
|---|---|---|---|---|---|---|
| 4 | Double Echo | Catastrophic (model collapse) | Low | Irreversible divergence, useless forecasts | Separate data pools, train delta model, holdout monitor | **🔴 P0** |
| 2 | Sparse Demand | High (bad forecasts for most SKUs) | Medium | Most predictions are unreliable | SHOS features + stockout detection | **🔴 P0** |
| 1 | Dual Independent Models | Medium (incoherent macro vs local) | Low | Two models say different things, hybrid weights mask it | Bottom-up sum from local; drop macro or reconcile via MinT | **🟠 P1** |
| 5 | Lunar Calendar | Medium (features expire 2027) | Low | Model breaks in 2027, manual updates forever | hijridate + cyclical encoding | **🟠 P1** |
| 6 | Graph Underutilized | Medium (neighbor trend stub) | Low-Medium | Lost 0.1 hybrid weight component | Fix stub, add graph features → GNN | **🟡 P2** |
| 3 | Cold Start | Medium (zero for new nodes) | High | Can't onboard new sellers/SKUs | Similarity-weighted transfer → meta-learning | **🟡 P2** |

---

## References

### Hierarchical Reconciliation
1. Wickramasuriya, Athanasopoulos & Hyndman (2019). "Optimal Forecast Reconciliation for Hierarchical and Grouped Time Series Through Trace Minimization." JASA, 114(526), 804-819.
2. Tsiourvas et al. (2024). "Learning Optimal Projection for Forecast Reconciliation of Hierarchical Time Series." ICML 2024.
3. FlowRec (2025). "Hierarchical Forecast Reconciliation on Networks: A Network Flow Optimization Formulation." arXiv 2505.03955.
4. Di Fonzo & Girolimetto (2023a). "Cross-temporal forecast reconciliation." International Journal of Forecasting, 39(1), 39-57.
5. Cross-temporal reconciliation insights (2025). Statistical Methods & Applications, Springer.

### Intermittent / Sparse Demand
6. SHOS Framework (2025). "Primacy of feature engineering over architectural complexity for intermittent demand forecasting." PMC, Nature.
7. Switch-Hurdle Transformer (2026). arXiv 2602.22685.
8. Svetunkov & Sroginis (2025). "Model Based Demand Classification." Open Forecasting.
9. "Reframing Demand Forecasting: A Two-Fold Approach for Lumpy and Intermittent Demand." (2022). Sustainability, 14(15), 9295.
10. "A Sporadic Classification and Regression-Based Approach to Intermittent Demand Forecasting." (2024). MENDEL, 30(1).
11. Giannopoulos (2025). "Machine learning algorithms in intermittent demand forecasting: a review." International Journal of Production Research.

### Cold Start / Meta-Learning
12. Xu et al. (2024). "F-FOMAML: GNN-Enhanced Meta-Learning for Peak Period Demand Forecasting with Proxy Data." Knowledge-Based Systems, 287, 111307.
13. Lei et al. (2025). "Pooling and Boosting for Demand Prediction in Retail: A Transfer Learning Approach." M&SOM, 27(6), 1779-1794.
14. "Cold-Start Demand Prediction for New Products: A Meta-Learning Approach on the M5 Competition Dataset." (2025). OpenReview.
15. "Deep learning for new fashion product demand prediction." (2026). International Journal of Data Science and Analytics.
16. "Dynamic Dual-Phase Forecasting Model for New Product Demand." (2025). Mathematics, 13(10), 1613.

### Double Echo / Model Collapse
17. Shumailov et al. (2024). "AI models collapse when trained on recursively generated data." Nature, 631, 755-759.
18. "Self-Consuming Generative Models Go MAD." (2023). arXiv 2311.16822.
19. "Echoing: Identity Failures when LLM Agents Talk to Each Other." (2025). arXiv 2511.09710.
20. "LLM4RS: Feedback Loops in LLM-Enhanced Recommendation Systems." (2026). arXiv 2602.07442.
21. LLMForecaster (2024). Amazon, arXiv 2412.02525.
22. FLAIRR-TS (2025). EMNLP Findings.
23. "Collapse Prevention via Verification." (2025). ICLR.

### Lunar / Islamic Calendar
24. Riazuddin & Khan (2002, 2011). "Detection and Forecasting of Islamic Calendar Effects in Time Series Data." SBP Working Papers.
25. "Construction and Seasonal Patterns of Islamic Hijri Calendar Monthly Time Series." Pakistan CPI study.
26. "Calendar variation model based on ARIMAX for forecasting sales data with Ramadhan effect." (2010). Indonesia.
27. adiatmaja (2026). "FMCG Demand Forecast with Indonesian Calendar Features." GitHub.

### Graph Neural Networks for Supply Chain
28. Wasi et al. (2024). "SupplyGraph: A Benchmark Dataset for Supply Chain Planning using Graph Neural Networks." arXiv 2401.15299.
29. "Probabilistic Demand Forecasting with Graph Neural Networks." (2024). arXiv 2401.13096.
30. "Hybrid graph attention network-LSTM models for causal-aware supply chain forecasting." (2026). Journal of Intelligent Manufacturing.
31. "Graph-based Supply Prediction (GSP) probabilistic model." (2024). arXiv 2404.07523.
32. "Predicting Demand in Supply Chain Management Using Graph Convolutional Networks." (2026). MDPI Future Internet, 18(1), 26.
33. "Supply Chain Planning using GNNs." (2024). arXiv 2411.08550.
