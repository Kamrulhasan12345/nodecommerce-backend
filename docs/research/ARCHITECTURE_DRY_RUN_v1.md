# Architecture Dry Run — Complete Workflow Walkthrough

## Table of Contents
1. [Technical Terms Glossary](#1-technical-terms-glossary)
2. [How SHAP Works](#2-how-shap-works)
3. [How LightGBM Quantile Regression Works](#3-how-lightgbm-quantile-regression-works)
4. [Scenario Setup](#4-scenario-setup)
5. [Step-by-Step Dry Run](#5-step-by-step-dry-run)
6. [Edge Cases](#6-edge-cases)

---

## 1. Technical Terms Glossary

### LightGBM
A gradient-boosted decision tree framework. It builds many shallow decision trees sequentially — each new tree tries to correct the errors of all previous trees combined. The "decision tree" part means it learns yes/no rules from features (e.g., "if `eid_proximity > 5 days` AND `seller_confidence > 0.7`, predict +150 units"). The "boosting" part means it builds ~100-1000 of these small trees and sums their outputs. LightGBM is chosen because it's faster than XGBoost on high-dimensional data and handles categorical features natively.

### Quantile Regression (Pinball Loss)
Normal regression minimizes squared error (`(predicted - actual)²`). This gives the conditional mean — the "average" prediction. Quantile regression uses **pinball loss**:
- For p50 (median): symmetric — half errors above, half below → the "typical" forecast
- For p10: asymmetric — errors where `predicted > actual` are penalized 9× more than `predicted < actual` → always undershoots, gives a "low" bound
- For p90: asymmetric — errors where `predicted < actual` are penalized 9× more than `predicted > actual` → always overshoots, gives a "high" bound

This gives **prediction intervals** without assuming Gaussian distributions. The p90 is the safety-stock forecast: "90% of the time, actual demand will be at or below this number."

### SHAP / Shapley Values
A game-theoretic method to decompose a prediction into per-feature contributions. See §2 below.

### EWMA (Exponentially Weighted Moving Average)
A way to track a statistic over time where recent observations matter more than old ones. `value_t = decay × value_{t-1} + (1 - decay) × observation`. Half-life: how long until an observation's weight is halved. Half-life of 7 days means a signal from 7 days ago has 50% of the weight of today's signal. Used in the reliability tracker to detect when a seller's signals start degrading.

### PELT (Pruned Exact Linear Time)
A changepoint detection algorithm. Given a time series (e.g., daily demand), it finds points where the statistical properties change (mean, variance, or both). "Pruned" means it efficiently discards irrelevant candidates. Used to detect structural regime changes (e.g., highway opening changed demand patterns).

### SHOS (Sparse and Heterogeneous Observation System)
A way to characterize intermittent demand patterns. Instead of just using "average sales per day," SHOS tracks:
- `alpha_occurrence`: how frequently the product sells (0 = never, 1 = every day)
- `alpha_size`: the typical quantity when it does sell
- `intermittency coefficient`: how irregular the pattern is
- `CV`: coefficient of variation of sale sizes

These features help the model distinguish between "this product didn't sell because there was no demand" vs "this product didn't sell because it was out of stock."

### Dual Calendar Features
Gregorian months (`greg_month_sin/cos`, 12-month cycle) PLUS Hijri months (`hijri_month_sin/cos`, ~354-day cycle). The sin/cos encoding ensures December and January are "close" (instead of being 11 apart numerically). This is critical for Bangladesh where both Gregorian (harvest cycles, Pahela Baishakh on April 14) and Hijri (Eid, Ramadan, which shift ~11 days earlier each year) calendars drive demand.

### OOV (Out-of-Vocabulary)
A feature value that was never seen during training. If the model trained on `event_type ∈ {flood, cyclone}` and inference sees `event_type = political_unrest`, that's OOV. The model has no learned weight for it — the prediction would be based on unrelated patterns (potentially catastrophically wrong). The OOV fallback widens the prediction interval 3× and escalates to human review.

### Fast Path vs Slow Path
- **Slow path**: agent signals → become training features (lag-7) → next weekly LightGBM retraining learns their weights → model predicts with them next day. Takes 7+ days for a new signal type to influence the model. This is the primary, learned integration.
- **Fast path**: today's agent signals → weighted by the slow model's *already learned* per-signal coefficients → bounded additive adjustment (±20% max) → added to today's forecast. Bridges the 7-day gap without separate learning. Weights are extracted from the slow model, not independently learned.

### Hierarchical Feature Aggregation
Prevents feature explosion: instead of creating one feature per (node × product × signal_type) = 495K columns, aggregate into tiers:
- District-level (64 × signal_types = 640)
- Node-level (495 × signal_types = 4,950)
- Category-level (200 × signal_types = 2,000)
- Product-level (100 × signal_types = 1,000)
- Top-3 per (node, product) = bounded at 6 columns

Total: ~8,600 columns instead of 1.5M. LightGBM's built-in importance then prunes to ~2,500 active.

---

## 2. How SHAP Works

### Core Idea

SHAP answers: **"Why did the model predict 1,247 instead of the average of 1,100?"**

It decomposes the difference into per-feature contributions:
```
prediction = average_prediction + sum(contribution_of_each_feature)
```

For example:
```
1,247 = 1,100        (average prediction over all training data)
        + 200        (because eid_proximity = 5 days)
        + 100        (because seller_confidence = 0.85)
        - 150        (because flood_severity = 0.65)
        + -3         (because neighbor_trend = -0.02)
```

This is an **additive feature attribution** method — the contributions sum to the total prediction difference.

### Where the Numbers Come From: Shapley Values

The Shapley value formula (from cooperative game theory):

```
φᵢ = Σ_{S ⊆ N\{i}} [ |S|! (|N|-|S|-1)! / |N|! ] × [ f(S ∪ {i}) - f(S) ]
```

In English:
- **N** = all features (players)
- **S** = a subset of features that are "present" (a coalition)
- **f(S)** = what the model would predict if only features in S were known
- The contribution of feature **i** is the average of its marginal contribution when added to every possible coalition S

### Why It's Exponential (and How TreeSHAP Fixes It)

The number of coalitions to check is 2^|N| — for 50 features, that's 2^50 ≈ 10^15 evaluations. Impossible.

**TreeSHAP** exploits the structure of decision trees:
- In a tree, most features are never split on in a given path — they're "dummy players"
- TreeSHAP efficiently computes Shapley values in `O(TLD²)` where T = number of trees, L = leaves, D = depth
- For a LightGBM with 500 trees × 31 leaves × depth 7 = ~75,000 operations per prediction — milliseconds

### The Algorithm (Simplified)

For a single decision tree:

```
To compute contribution of feature F to prediction for sample x:

1. Follow x's path through the tree (the normal decision path)
2. For each node that splits on feature F:
   - That node's prediction impact is split across all features in the path
   - TreeSHAP tracks which features are "on the path" and distributes credit
3. For nodes NOT on x's path (alternative branches):
   - Use the weighted average of all training samples in each leaf
   - This represents "what the model would predict if this feature were unknown"
4. Average over all possible orderings of features (efficiently computed using
   recursive path tracking)
```

### Two Modes

**Tree-path-dependent** (no background data needed):
- When computing `f(S)` (prediction with only subset S of features known), follows all branches of the tree where split features are NOT in S, weighted by training sample counts
- Fastest, requires no extra data
- Slightly less accurate if features are highly correlated

**Interventional** (requires background dataset):
- When computing `f(S)`, replaces unseen features by sampling from a background dataset
- More accurate for correlated features (breaks dependencies via causal intervention)
- Linear scaling with background dataset size (100-1000 samples is typical)

### Why We Use SHAP (Not LLM Attribution)

| | SHAP | LLM-generated attribution |
|---|---|---|
| Mathematical guarantee | Yes (accuracy, consistency, missingness) | No |
| Reproducible | Yes (same input → same output) | No (temperature) |
| Grounds in model | Yes (reflects actual model behavior) | No (LLM invents) |
| Interaction detection | Yes (SHAP interaction values) | No |
| Cost per forecast | Milliseconds (CPU) | $0.0001 + 2 seconds (API) |

SHAP tells you what the model *actually* did. An LLM tells you what a reasonable model *might* do. For attribution, SHAP is correct and LLM is a hallucination risk.

---

## 3. How LightGBM Quantile Regression Works

### Gradient Boosting Refresher

```
Start: predict the mean for everyone (simple baseline)
Repeat 100 times:
    1. Compute the error of the current model (residuals)
    2. Build a small decision tree to predict these residuals
    3. Add this tree to the ensemble (with a small learning rate)

Final prediction = baseline + tree₁ + tree₂ + ... + tree₁₀₀
```

### Quantile Variant

For quantile regression, instead of minimizing squared error (which gives the mean), LightGBM minimizes **pinball loss**:

```
L(y, ŷ, τ) =  τ × max(y - ŷ, 0)  +  (1 - τ) × max(ŷ - y, 0)
```

Where:
- **τ** = target quantile (0.1, 0.5, 0.9)
- **y** = actual value
- **ŷ** = predicted value

For τ = 0.9:
- If prediction is too LOW (y > ŷ): penalty = 0.9 × error (heavy — 90% weight)
- If prediction is too HIGH (y < ŷ): penalty = 0.1 × error (light — 10% weight)
- Result: the model intentionally over-predicts to minimize expected loss → gives an upper bound

For τ = 0.1:
- Opposite: under-predicts → gives a lower bound

For τ = 0.5:
- Symmetric: both errors weighted 0.5 → gives the median

### How LightGBM Builds Trees for Quantile Regression

1. **Grow tree normally**: use standard gradient boosting (second-order Newton step) to decide splits
2. **Recompute leaves**: after tree is built, replace each leaf's value with the **empirical τ-quantile** of the training samples in that leaf
3. This two-step approach gives better quantile estimates than the Newton approximation alone

Three separate models are trained: one for p10, one for p50, one for p90.
They share the same training data and features but have different leaf values.

---

## 4. Scenario Setup

**System state**: June 2, 2026, 6:00 AM

### Nodes

| Node ID | Name | District | Type | Status |
|---------|------|----------|------|--------|
| N-1234 | Savar Bazar | Dhaka | Retailer | Active, 2 yrs data |
| N-9999 | New Market | Dhaka | Retailer | Registered June 1 (cold start) |

### Products

| Product ID | Name | Category |
|-----------|------|----------|
| P-001 | Rice 5kg | Staple grain |

### Active Events

| Central Agent Event | Type | Severity | Affected |
|-------------------|------|----------|----------|
| Sylhet flood (May 30) | flood | 0.65 | N-2001, N-2002, N-2003 (Sylhet nodes) |

### Model State

- LightGBM trained on 730 days of data (June 2024 → May 2026)
- Training event types seen: `{flood, cyclone}` (both with >5 occurrences)
- Feature count after pruning: 2,348 active columns
- Last retrain: June 1 (yesterday)

---

## 5. Step-by-Step Dry Run

### 5.1 Feature Engineering (Midnight, June 2)

Input: raw database state → Output: feature matrix for all (node, product, date) pairs

**Step A: Transaction lags** — for each (N-1234, P-001):
```
lag_1: 1,180 units (yesterday's sales)
lag_7: 1,250 units (same day last week)
lag_14: 1,100 units (two weeks ago)
lag_28: 1,050 units (four weeks ago)
mean_7: 1,210 units (rolling 7-day average)
std_7: 85 units (volatility)
```

**Step B: Calendar features** — June 2, 2026:
```
greg_month_sin: 0.87   (June ≈ month 6 of 12)
greg_month_cos: 0.50
hijri_month_sin: 0.10  (Shawwal ≈ month 10 of 12, post-Ramadan)
hijri_month_cos: 0.99
eid_proximity: 18       (Eid ul-Adha is ~June 20 — 18 days away)
ramadan_week: 0         (not Ramadan)
pahela_baishakh: 0      (was April 14 — 49 days ago)
boro_harvest: 1         (Boro harvest extends through May-June)
```

**Step C: SHOS features**:
```
alpha_occurrence: 0.94  (Rice sells almost every day)
alpha_size: 38.7        (Average sale size when it occurs)
intermittency: 0.06     (Very low intermittency — daily staple)
cv: 0.31                (Moderate variation)
```

**Step D: Event features** — Sylhet flood is running:
```
event_type_flood: 0         (Savar is NOT in affected_nodes)
event_type_cyclone: 0       (No cyclone)
event_type_political: 0     (No political event)
flood_severity: 0           (0 for non-affected)
flood_x_severity: 0         (Interaction = 0)
days_since_flood_start: 3   (started May 30)
```

But for Sylhet nodes (N-2001, N-2002, N-2003):
```
event_type_flood: 1
flood_severity: 0.65
flood_x_severity: 0.65
days_since_flood_start: 3
```

**Step E: Agent signals** — checking `local_signals` table for signals in the last 7 days:

*For Savar:*
- No recent signals from Local Agent (seller hasn't contacted the system)
- `seller_confidence_mean_7d: 0` (no data)
- `demand_increase_absolute_7d: 0`

*For Sylhet nodes:*
- No signals from sellers either
- But the central agent wrote event data in Step D

**Step F: Graph features** — from Neo4j KG Agent (runs daily):
```
avg_neighbor_affinity: 0.74        (Neighbors have similar RecSys scores)
neighbor_trend_7d: -0.02           (Neighbors' demand slightly down)
affinity_rank_in_district: 0.68    (68th percentile in Dhaka district)
supply_distance_to_hub: 12km       (Distance to nearest distribution center)
intent_signal_count: 3             (3 neighbors have active intent edges)
```

**Step G: Static features** — from `nodes` table:
```
node_type: retailer
district: dhaka
product_category: staple_grain
base_price: 55 (taka/kg)
holding_cost: 0.02 (taka/unit/day)
```

**Step H: Hierarchical aggregation & reliability weighting:**

For today's signal features (used by fast path and as lagged features for tomorrow's slow path):
- No signals → `seller_confidence = 0`
- Reliability tracker: no sources to track

**Final feature vector for (N-1234, P-001, 2026-06-02):**
2,348 columns, mostly zeros (sparse). Key active features:
```
lag_1: 1180
lag_7: 1250
lag_14: 1100
lag_28: 1050
mean_7: 1210
std_7: 85
greg_month_sin: 0.87
greg_month_cos: 0.50
hijri_month_sin: 0.10
hijri_month_cos: 0.99
eid_proximity: 18
eid_proximity_sq: 324         (squared for non-linear effect)
boro_harvest: 1
alpha_occurrence: 0.94
alpha_size: 38.7
intermittency: 0.06
cv: 0.31
event_type_flood: 0
flood_severity: 0
flood_x_severity: 0
days_since_flood_start: 3
days_since_flood_start_sq: 9
supply_distance_to_hub: 12
neighbor_trend_7d: -0.02
[... 2,326 more mostly-zero columns ...]
```

---

### 5.2 Slow Path Inference (1:00 AM, June 2)

LightGBM loads the three trained models (p10, p50, p90) and predicts:

**For Savar (N-1234, P-001):**

The ensemble traverses ~500 decision trees. Let's trace tree #42:

```
Tree #42 (single shallow tree in the ensemble):
                    
                  [root: eid_proximity < 30?]
                  /                          \
               YES (18<30)                   NO
               /                                \
       [eid_proximity < 10?]               predict: +5
       /                    \
    YES (18>10)             NO
    /                          \
predict: -3              [lag_7 < 1100?]
                         /              \
                      YES              NO (1250>1100)
                                        /
                              [neighbor_trend < -0.01?]
                              /                          \
                           YES                           NO (-0.02 < -0.01=YES)
                                                            /
                                                     predict: +42
```

This tree contributes +42 units to the forecast (balance of eid_proximity pull + neighbor trend push).

Across all ~500 trees, the ensemble output is:
```
Expected value (base):        1,100  (average over all training data)
Tree contributions:           +147   (sum of all 500 trees' leaf values)
─────────────────────────────────────────────
p50 forecast:                 1,247  units

p10 forecast:                 1,020  units  (-227 from p50)
p90 forecast:                 1,540  units  (+293 from p50)
```

The p10-p50-p90 spread tells us: "There's a 10% chance demand < 1,020 and a 10% chance demand > 1,540." The asymmetry (293 above vs 227 below) reflects the model's skew awareness.

**OOV check (Fix A):**
```
Training vocabulary for event_type: {flood, cyclone}
Inference event_type: flood → in vocabulary ✓
No OOV → prediction interval stays normal (not widened)
```

---

### 5.3 Synthesizer Runs (2:00 AM, June 2)

**Tiered synthesis check:** should we run the Synthesizer for this (node, product, date)?

```python
# Check if any condition triggers synthesis:
uncertainty = (1540 - 1020) / 1247 = 0.42  # moderate
len(signals) = 0  # no active signals
change_vs_last_week = (1247 - 1250) / 1250 = -0.002  # negligible
prediction_interval_widened = False  # OOV not triggered

# No condition met → skip synthesis
# Stable forecast, no signals, no events for Savar
```

Result: no Synthesizer output. The forecast auto-releases with a brief template:
```
Forecast: 1,247 units (p50) | 1,540 units (p90-stock)
Confidence: MODERATE
Explanation: Stable forecast. No significant changes or agent signals.
```

**But for Sylhet nodes (N-2001):** the check fires:
```python
event_type_flood = 1  # active signal present → trigger synthesis
```

**SHAP computes attribution for N-2001:**
Prediction = 1,100 (average) + contributions:
```
event_type_flood:              -200  (main effect: floods reduce demand)
flood_severity:                 -65  (severity amplifies effect)
flood_x_severity:              -49   (interaction: both together = worse)
days_since_flood_start:         +15  (day 3 → recovery beginning)
days_since_flood_start_sq:       -5  (non-linear recovery curve)
lag_7:                          -23  (last week was pre-flood, higher)
lag_1:                          +10  (yesterday was lower, mean reverting)
eid_proximity:                  +80  (Eid still approaching)
[... all others: small]          +12
─────────────────────────────────────
p50 forecast:                    875  units
```

The Synthesizer uses SHAP values to explain:
```json
{
  "forecast_p50": 875,
  "forecast_p90": 1200,
  "shap_attribution": {
    "base_value": 1100,
    "event_type_flood": -200,
    "flood_severity": -65,
    "flood_x_severity": -49,
    "days_since_flood_start": 15,
    "eid_proximity": 80,
    "other": -6,
    "total": 875
  },
  "confidence": "MODERATE",
  "explanation": "Flood event in Sylhet is reducing demand by -314 units (flood main effect + severity + interaction). Recovery is beginning (day 3: +15). Eid proximity partially offsets (+80). Historical flood impact (±18% MAPE) is within expected range."
}
```

---

### 5.4 Seller Request Arrives (10:30 AM, June 2)

A seller at Savar Bazar sends a voice message in Bengali:
> "দোকানে ডিমান্ড বাড়ছে, আরও ৫০০ কেজি চাল লাগবে। তিন দোকানদারের স্টক শেষ।"
> ("Demand increasing at the shop, need 500 kg more rice. Three shops' stock is finished.")

**Local Agent processes this:**

1. **Whisper** transcribes Bengali audio to text
2. **Multilingual NER** extracts entities:
   - Entity: "চাল" → product: "rice" (NER confidence: 0.92)
   - Entity: "৫০০ কেজি" → quantity: 500 kg (NER confidence: 0.88)
   - Entity: "ডিমান্ড বাড়ছে" → signal: demand_increase (NER confidence: 0.85)
   - Entity: "তিন দোকানদার" → note: competitors (NER confidence: 0.76)
3. **BFS subgraph from Neo4j SKG:**
   - Seller node N-1234 → AFFINITY → product P-001 (score: 0.82, high)
   - NEIGHBOR → N-1235, N-1236 (both show recent demand increase)
   - Nearest warehouse: 12km (within normal range)
4. **Tool calls:**
   - `check_inventory(N-1234, P-001)`: current stock = 1,200 kg, covers 4 days
   - `query_recsys(N-1234, P-001)`: affinity = 0.82
   - `get_shelf_status(N-1234, P-001)`: 60% stocked
   - `get_competitor_price(P-001)`: avg market price 55 taka/kg, stable
   - `query_macro_coverage(Dhaka, rice)`: district-wide stock covers 12 days
5. **Guardrails:**
   - Spam filter: first request from this seller today → pass
   - Outlier cap: +500 kg vs 1,247 forecast = +40% → within cap (cap is +100%)
   - Macro-collision: query EKG → no flood events in Dhaka district → pass
6. **Assemble structured output:**

```json
{
  "seller_node_id": "N-1234",
  "product_id": "P-001",
  "timestamp": "2026-06-02T10:30:00Z",
  "signals": [
    {
      "signal_type": "seller_confidence",
      "value": 0.85,
      "ner_confidence": 0.85,
      "reliability_weight": 0.92,
      "effective_value": 0.78,
      "rationale": "Seller reports demand increasing, 3 competitors out of stock"
    },
    {
      "signal_type": "stockout_risk",
      "value": 0.6,
      "ner_confidence": 0.76,
      "reliability_weight": 0.85,
      "effective_value": 0.39,
      "rationale": "Current stock 1,200 kg covers 4 days"
    },
    {
      "signal_type": "demand_increase_request",
      "value_absolute": 500,
      "value_pct_of_forecast": 0.401,
      "unit": "kg",
      "current_inventory": 1200,
      "current_forecast": 1247,
      "ner_confidence": 0.88,
      "reliability_weight": 0.90,
      "effective_absolute": 450,
      "rationale": "Seller requests +500 kg rice. 3 competitors out of stock."
    }
  ],
  "guardrail_results": {
    "passed": true,
    "outlier_checked": true,
    "macro_collision_checked": true
  }
}
```

Written to `local_signals` table with timestamp 2026-06-02T10:30:00Z.

---

### 5.5 Fast Path Adjustment (10:31 AM, June 2)

The signal arrived after the midnight feature cut — the slow model can't use it until tomorrow. The **fast path** handles it now.

**Step 1: Extract per-signal weights from the slow model.**
At the last retrain (June 1), we ran:

```python
# For each signal type, sum feature importances of all related columns
signal_type_weights = {
    "seller_confidence": 142.3,      # total gain from all seller_confidence* cols
    "stockout_risk": 78.1,
    "demand_increase_request": 205.6  # per-unit effect of +1 unit request
}
```

The learned effect of `demand_increase_request`: the model sees that for every 1 unit of `effective_absolute` request, actual demand tends to be 0.76 units higher (the model learned that sellers over-request by ~24% on average):

```python
learned_per_unit_effect = 0.76
```

**Step 2: Compute adjustment.**
```python
signal_value = 500          # value_absolute
reliability = 0.90          # seller's historical reliability
effective = 500 * 0.90 = 450

adjustment = 450 * 0.76 = +342 units
```

**Step 3: Bounds check.**
```python
base_forecast = 1247
max_adjustment = 0.20 * 1247 = ±249
adjustment = min(+342, +249) = +249  # clamped at 20% cap
```

**Step 4: Apply to forecast.**
```python
final = 1247 + 249 = 1496 units (p50)
p90 = 1540 + 249 = 1789 units  (fast path adds same amount to all quantiles)
```

The fast path adjustment is logged: `{node: N-1234, product: P-001, date: 2026-06-02, adjustment: +249, source: "fast_path", signal_ids: [signal_8901]}`

---

### 5.6 Synthesizer Reevaluation (10:32 AM, June 2)

With a new signal present, the Synthesizer fires:

**SHAP attribution (slow model only — SHAP doesn't know about the fast path):**
```json
{
  "base_value": 1100,
  "eid_proximity": 200,
  "neighbor_trend": -3,
  "others": -50,
  "total_slow": 1247
}
```

**Fast path breakdown:**
```json
{
  "signal": "seller_request +500kg effective=450",
  "learned_per_unit_effect": 0.76,
  "reliability_weight": 0.90,
  "raw_adjustment": 342,
  "cap_applied": true,
  "capped_adjustment": 249,
  "total_fast": 249
}
```

**Final output:**
```json
{
  "forecast_p50": 1496,
  "forecast_p90": 1789,
  "shap_attribution": {
    "base_value": 1100,
    "calendar_eid": 200,
    "graph_effects": -3,
    "other": -50,
    "slow_model_total": 1247
  },
  "fast_path_adjustment": {
    "raw": "+342 (seller request +500kg)",
    "capped": "+249 (±20% bound applied)",
    "note": "Same-day signal: arrived after daily feature cut"
  },
  "final_p50": 1496,
  "confidence": "MODERATE",
  "explanation": "Base model predicts 1,247 from normal seasonal patterns. Seller reported +500kg request at 10:30 AM today (+249 fast-path adjustment, capped at 20% of base). This signal will be learned as a feature in tomorrow's model. No conflicting signals detected."
}
```

---

## 6. Edge Cases

### Edge Case 1: Conflicting Signals — Seller Optimism + Supply Chain Disruption

Scenario: Central agent detects flood in Sunamganj (major rice-growing region). The KG agent computes: `supply_chain_risk = 0.4` for Dhaka rice (moderate disruption through Dhaka hub). Seller at Savar still requests +500 kg.

**Feature vector for N-1234 on June 3** (after flood is detected):
```
event_type_flood: 0               (Savar not directly affected)
supply_chain_risk: 0.40           (indirect supply chain impact)
flood_severity: 0.30              (passed through supply_chain calc)
seller_confidence_eff: 0.78       (from June 2 signal)
demand_increase_eff_abs: 450      (from June 2 signal, after reliability)
```

**LightGBM inference:**
```
Learned weight for supply_chain_risk: -312 per unit
→ contribution: 0.40 × (-312) = -125

Learned weight for demand_increase_eff_abs: 0.76 per unit
→ contribution: 450 × 0.76 = +342

Base: 1,100
Calendar: +200
Graph: -3
Supply chain: -125
Seller request: +342
Other: -17
────────────────
p50: 1,497 units
```

**Synthesizer conflict detection:**
```python
# Top 2 signals have opposite signs?
top_signals = [("demand_increase_request", +342), ("supply_chain_risk", -125)]
signs = [+342 > 0, -125 < 0]  # opposite = True

# SHAP interaction values to check if conflict is meaningful
interaction = shap_interaction_values(model, X_row)
interaction["demand_increase", "supply_chain"] = -12
# → small interaction (-12) means these signals don't cancel much
# → the seller request and supply chain affect different parts of demand
```

```json
{
  "confidence": "MODERATE",
  "conflicts": [
    "Seller expects increase (+342). Supply chain risk suggests decrease (-125).",
    "These signals affect different demand channels (local demand vs supply availability).",
    "Net effect: +217 over base. Proceed with MODERATE confidence."
  ],
  "escalation_needed": false
}
```

No HITL needed — the Synthesizer can resolve the conflict.

---

### Edge Case 2: OOV Event Type — Political Unrest

Scenario: Central agent detects a country-wide hartal (political strike). Event type: `political_unrest`. The model has NEVER seen this in training.

**OOV check at inference:**
```python
training_vocab = {"event_type": {"flood", "cyclone"}}
if "political_unrest" not in training_vocab["event_type"]:
    X["_uncertainty_multiplier"] = 3.0
    X["_oov_flag"] = 1.0
```

**Prediction:** LightGBM predicts anyway (with whatever weight it has for the features it can use). But the `_uncertainty_multiplier = 3.0` tells the downstream pipeline to widen the prediction interval.

**Synthesizer:**
```python
confidence_rules = {
    "oov_event_type": True,  # political_unrest never seen
    # ... other rules ...
}

if any(confidence_rules.values()):
    output.confidence = "LOW"
    output.explanation = (
        "Event type 'political_unrest' not seen in 730 days of training data "
        "(0 occurrences). Forecast uncertainty is elevated. Historical patterns "
        "from similar event types (cyclone, flood) may not apply. "
        "Manual review required."
    )
```

**HITL escalation:**
```python
# Router checks confidence:
# LOW → auto-escalate to HITL

# HITL interface shows:
#   Base forecast: 1,247 units
#   p90 (normal): 1,540
#   p90 (widened): 1,540 × 3.0 = 4,620 units (huge interval)
#   OOV event: political_unrest
#   Synthesizer: "No historical data for this event type"
#
# Human can override within ±20%:
#   Human says: "Hartal typically reduces demand 60% for 2 days"
#   Override: base 1,247 × (1 - 0.60) = 499 units
#   Cap check: -60% exceeds ±20% → second approver needed
#   Second human approves → final forecast = 499 units
```

---

### Edge Case 3: Cold Start — New Market (N-9999)

Scenario: New Market registered June 1. June 2 is its first day. Zero transaction history.

**Feature engineering:** no rows in `transactions`, `feature_store`, or `local_signals`.

**KG transfer (Fix F1):**
```python
similar_nodes = [N-5678, N-9012, N-3456, N-7890, N-2345]
# All: district=dhaka, node_type=retailer, capacity_tier=medium

# Aggregate their signal histories:
proxy_signals = {
    "seller_confidence_mean_7d": 0.62,     # avg of similar nodes
    "demand_increase_abs_mean_7d": 180,    # avg request volume
    "stockout_risk_mean_7d": 0.35,
}
```

**RecSys proxy (Fix F2):**
```python
recsys_affinity = model.predict(N-9999, P-001)
# Uses static features: district=dhaka, node_type=retailer, capacity=medium
# → affinity = 0.71 (moderate)
```

**Blend (Fix F3):**
```python
days_active = 1
proxy_weight = max(0, 1.0 - 1/30) = 0.967
real_weight = 1.0 - 0.967 = 0.033
# Essentially 97% proxy, 3% real (nothing real yet)
```

**Heuristic fallback (Fix F4):**
```python
training_rows = 0
if training_rows < 14:
    # Fall back to district average × node_type adjustment
    forecast = district_avg["dhaka"]["P-001"] * node_type_mult["retailer"]
    # = 800 × 1.2 = 960 units
    forecast.uncertainty = "HIGH"
```

**Final:** 960 units, HIGH uncertainty, Synthesizer states "Cold-start node — limited historical data. Forecast uses district average plus node-type adjustment. Signal proxy from 5 similar retailers."

**Fast path:** no signals, so no fast path adjustment.

**Day 7:** if the agent has engaged: proxy_weight = 1 - 7/30 = 0.77, real_weight = 0.23
**Day 30:** proxy_weight = 0, real_weight = 1.0. Node now has enough data for LightGBM.
**Day 31:** training_rows = 30 > 14 → LightGBM can train → full model prediction.

---

### Edge Case 4: Strategic Manipulation — Seller Inflates Signals

Scenario: Seller learns that high confidence → more inventory. Starts reporting confidence=0.95 and demand_request=+1000kg every day, even when demand is normal.

**Reliability tracker (Fix E1)** catches this:

```python
# Day 1-5: seller reports 0.95/1000, actual demand is normal (1,200)
#   reliability_tracker.correlation starts dropping
#   After 5 days:
#     correlation: 0.85 → 0.52 → 0.31 → 0.18 → 0.09
#     reliability_weight: 0.91 → 0.72 → 0.44 → 0.25 → 0.15

# Day 6: effective_signal = 1000 × 0.15 = 150 (down from 1000)
#   The model barely notices the signal now
```

**Scoring rule (Fix G1)** operates silently:

```python
# Each day, when actual demand is observed:
#   Signal: 1000, actual effect (from model): ~0
#   score = -(1000 - 0)² = -1,000,000
#   seller.signal_score drops → further reduces reliability_weight
```

**Peer validation (Fix G2):**
```python
# Other sellers in same node report confidence=0.50, requests=0
# This seller's z-score = (0.95 - 0.50) / 0.15 = 3.0 → outlier
# → dampen to peer mean: 0.50
```

**Stochastic incorporation (Fix G3):**
```python
# 10% chance the signal is only half-applied
# Over a month: 3 random days where signal is halved
# Seller can't predict which days → can't game the system
```

By day 10, the seller's signals are effectively ignored (weight < 0.1). The system self-heals without any manual intervention.

---

### Edge Case 5: Signal Reliability Drift — Gradual Degradation

Scenario: A normally reliable seller starts exaggerating slowly over 3 months.

```python
# Month 1: correlation = 0.72 → weight = 0.91
# Month 2: correlation = 0.65 → weight = 0.85
# Month 3: correlation = 0.52 → weight = 0.72
# Month 4: correlation = 0.35 → weight = 0.55

# Without tracker: weight stays at 0.91 for 4 weeks (until weekly retrain)
# With tracker (half-life = 7 days):
# Day 1 of drift: weight = 0.90
# Day 3 of drift: weight = 0.82
# Day 7 of drift: weight = 0.65
# Day 14 of drift: weight = 0.40
```

The EWMA tracker dampens gradually but effectively. The 7-day half-life means the tracker detects drift within 3-5 days, not waiting for the weekly retrain.

---

### Edge Case 6: Distribution Shift — Regime Change

Scenario: A new highway opens, diverting 40% of traffic from Savar to another district.

```python
# PELT changepoint detection (weekly job, Fix A4):
series = get_demand_series("N-1234", lookback=180)
changepoints = rpt.PELT(min_size=30).fit(series.values).predict(penalty=10)

# Returns: [2026-05-15] ← 18 days ago
# Changepoint detected within last 90 days!

# Adaptive window:
days_since_change = 18
if changepoint_detected:
    training_window = min(90, 18 + 30) = 48
    # Model only trained on post-changepoint data (last 48 days)
```

Without this: the 90-day window would include 72 days of old-regime (pre-highway) + 18 days new-regime. The model would predict somewhere in between — wrong for both regimes.

With adaptive window: model only sees the last 48 days (all post-highway). Prediction aligns with the new regime. After 60 more days, the window expands back to 90 days (all new-regime data).

---

### Summary: All 10 Fixes in Action

| Fix | Where It Appeared in the Dry Run |
|-----|----------------------------------|
| A. Distribution shift | OOV event_type=political_unrest → 3× interval widening, HITL escalation |
| B. Feature explosion | Feature engineering produces 2,348 active columns (from 8,600 aggregated) |
| C. Synthesizer trust | SHAP attribution, Pydantic validator, forced LOW confidence on OOV |
| D. Temporal lag (7d) | Fast path: +249 adjustment for same-day seller request (10:30 AM signal) |
| E. Signal drift | EWMA tracker: seller over-reporting → weight drops from 0.92 to 0.15 in 6 days |
| F. Cold start | New Market: KG transfer (960 district avg) + RecSys proxy (0.71 affinity) |
| G. Manipulation | Scoring rule + peer validation + stochastic incorporation block gaming |
| H. Residual multiplier | No feature-driven residual model — only statistical holdout bias correction |
| I. Bengali NER | NER confidence=0.88 for quantity extraction → signal weighted by 0.88 |
| J. Compute cost | Tiered synthesis: Savar (no signals, stable) → skipped; Sylhet (flood) → ran |
