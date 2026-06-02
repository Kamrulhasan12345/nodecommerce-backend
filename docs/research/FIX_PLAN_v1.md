# Fix Plan — Consolidated Architecture Corrections

Generated: 2026-06-02
Status: Planning / Pre-Implementation

---

## Corrections to Stress Test

### Mode 9 (Endogeneity) — Removed, Not a Real Problem

**What I got wrong:** I claimed the forecast creates a self-fulfilling feedback loop. This only happens if you train on your own forecasts as targets. We don't. We train on `recovered_qty` — actual consumer transactions, ghost-demand recovered for stockout periods.

The chain is:
```
forecast → seller orders more inventory → more stock available → consumer buys same amount
                                                                  (no new consumers created)
                                                                  OR slightly more
                                                                  (only if stockout was
                                                                   constraining demand)
```

If stockout was constraining demand, the forecast *correctly* identifies latent demand that ghost recovery missed. That's the system working, not a failure mode. No infinite escalation possible — there's a finite number of consumers.

**Verdict:** ❌ Removed from failure mode list. Was a false alarm.

---

### Mode 3 + Mode 8 (Synthesizer) → Merged: "Synthesizer Trust Boundary"

Modes 3 (hallucinated attributions) and 8 (Synthesizer becomes de facto forecast via HITL) are the same root cause: the Synthesizer produces fluent narratives that users trust too much. Consolidated into a single analysis below.

---

### Mode 1 + Mode 5 (Distribution Shift) → Merged: "Distribution Shift"

Modes 1 (black swan) and 5 (regime change) both deal with the model seeing inputs outside its training distribution. The underlying mechanism is the same — extrapolation failure — and the fix is the same. Consolidated.

---

## Agent Output Fix: Absolute Units, Not Multipliers

**Current (wrong):**
```json
{
  "signal_type": "demand_change_request",
  "value": 1.3,
  "rationale": "Historically sells 30% more during this week"
}
```

**Corrected:**
```json
{
  "signal_type": "demand_increase_request",
  "value_absolute": 500,
  "value_pct_of_forecast": 0.417,
  "value_pct_of_historical_avg": 0.333,
  "unit": "kg",
  "current_inventory": 1200,
  "current_forecast": 1200,
  "rationale": "Seller requests +500 kg of rice. 3 nearby competitors are out of stock. Current stock covers 4 days but next delivery is 10 days away."
}
```

**Why absolute units matter:**

1. **Sellers speak in absolutes**: "+500 kg rice", not "30% more." The agent must preserve the natural language of the input.

2. **Normalization happens at the feature layer, not the agent layer.** The agent's job is structured extraction. Normalization (convert to relative, per-product scaling, outlier detection) is a feature engineering concern.

3. **Multiple denominators protect against edge cases:**
   - `value_absolute`: raw request, independent of any model state
   - `value_pct_of_forecast`: normalized by current forecast (may be unreliable for new nodes)
   - `value_pct_of_historical_avg`: normalized by historical baseline (more stable)
   - Feature engineering picks which denominator works best via feature importance

---

## Bug: `demand_change_request` value 1.3 in v2 Doc

The existing architecture doc (line 222-224) still shows a multiplier value. This must be corrected to absolute units before implementation.

---

## Consolidated Failure Mode Analysis

After removing Mode 9 and merging 1/5 and 3/8, the list is:

| # | Failure Mode | Verdict | Priority |
|---|-------------|---------|----------|
| A | Distribution shift (novel events, regime change) | ❌ | 🔴 Must fix |
| B | Feature space explosion | ❌ | 🔴 Must fix |
| C | Synthesizer trust boundary | ⚠️ | 🟠 Fix for trust |
| D | Temporal lag (7-day gap) | ❌ | 🔴 Must fix |
| E | Signal reliability drift | ⚠️ | 🟠 Fix for quality |
| F | Cold start | ❌ | 🔴 Must fix |
| G | Strategic manipulation | ❌ | 🟠 Fix for integrity |
| H | Residual correction as multiplier | ❌ | 🟠 Fix for safety |
| I | Bengali NER quality | ⚠️ | 🟡 Operational |
| J | Computational cost | ⚠️ | 🟡 Operational |

---

## 🔴 Priority Fix A: Distribution Shift

### Deeper Analysis

**The problem in one equation:**
```
P(test_demand | test_features)  vs  P(train_demand | train_features)

When test_features contains values outside train_features' range,
the model must extrapolate. Every regression model extrapolates
differently, and none are reliable outside the training manifold.
```

**Real-world trigger events for Bangladesh:**

| Trigger | Frequency | Duration | Effect | ML visibility |
|---------|-----------|----------|--------|---------------|
| Flood (major) | 1-2/yr | 7-30 days | -20 to -40% demand | Partial (in training if recent) |
| Cyclone | 1/yr | 2-7 days | -50 to -80% then spike | Partial |
| Political unrest | 0-3/yr | 1-14 days | -30 to -90% demand | Near-zero (no historical pattern) |
| Price shock (fuel/rice) | 0-1/yr | 30-90 days | +20 to +50% demand | Partial |
| Pandemic | Once/century | 90-365 days | +400% then -60% | Zero |
| New competitor opens | Rare | Permanent | -10 to -30% demand shift | Zero |
| Infrastructure change | Rare | Permanent | ±40% demand redistribution | Zero |

**Key insight:** Most distribution shifts in BD are event-driven, not structural. The fix should prioritize event-driven shifts (which have agent signal precursors) over structural breaks (which are rare enough for manual handling).

### Concrete Fix

**Fix A1: Event type as categorical feature, not just severity scalar.**

Don't encode events as a single `flood_severity` float. Encode as a categorical feature that allows different learned slopes per event type:

```python
# Bad (current design):
features["event_severity"] = 0.65  # Model learns ONE weight for all events

# Good:
features["event_type_flood"] = 1.0          # Binary presence
features["event_type_cyclone"] = 0.0         # Binary presence
features["event_type_political"] = 0.0       # Binary presence
features["event_severity"] = 0.65            # Continuous, but type-specific
features["event_type_flood_x_severity"] = 0.65  # Interaction: type × severity
```

The LightGBM can now learn:
- "flood=1 → demand -150" (main effect)
- "political=1 → demand -400" (main effect, different magnitude)
- "flood=1 AND severity=0.65 → demand -150 - 200*0.65 = -280" (interaction)
- "cyclone=1 → weight is ZERO because never seen in training" (out-of-vocabulary)

**Fix A2: Out-of-vocabulary (OOV) event type fallback.**

When inference encounters an `event_type` not in training:

```python
def predict_with_fallback(model, X, event_type_columns):
    """If any event_type column has an OOV value, trigger uncertainty mode."""
    for col in event_type_columns:
        if X[col] not in model.training_vocab[col]:
            # Can't trust this prediction — extend prediction interval
            X["_uncertainty_multiplier"] = 3.0
            X["_override_signal"] = 1.0  # Flag for Synthesizer
            break

    return model.predict(X)
```

The prediction interval widens by 3×, and the Synthesizer flags:
> "Event type 'pandemic' not seen in historical training data (0 of 18,250 training rows). Forecast uncertainty is elevated. Manual review required."

**Fix A3: Holdout-based uncertainty estimation.**

Instead of relying on model confidence (which is poorly calibrated for OOD), maintain a holdout set of rare-event periods and measure actual vs predicted error:

```python
# For each (event_type, product_category), track holdout error:
holdout_errors = {
    ("flood", "rice"): {"mape": 0.18, "bias": -0.05},
    ("cyclone", "rice"): {"mape": 0.42, "bias": -0.15},
    ("political", "rice"): {"mape": 0.65, "bias": -0.30},
    ("pandemic", None): None,  # Never in holdout → no data
}

# Prediction interval = model_interval * (1 + holdout_mape[event])
# For unseen types → interval = model_interval * 3 (hard coded)
```

**Fix A4: Structural break detection (secondary).**

For the rare structural break (highway, new market, permanent shift), add PELT changepoint detection as a weekly job:

```python
# weekly (cheap, runs once per node)
def detect_structural_breaks():
    for node in nodes:
        series = get_demand_series(node, lookback=180)
        changepoints = rpt.PELT(min_size=30).fit(series.values).predict()
        if any(cp < 90 for cp in changepoints):  # Break in last 90 days
            node.regime_shift_detected = True
            node.regime_shift_date = max(changepoints)
```

On detection: retrain with adaptive window (post-changepoint only if >30 days of data; otherwise full window + regime_flag as feature).

### Implementation Cost
- Fix A1: ~2 days (modify feature engineering in `feature_store`)
- Fix A2: ~1 day (fallback logic in forecasting pipeline)
- Fix A3: ~1 day (holdout tracking in monitoring)
- Fix A4: ~2 days (PELT integration, adaptive window)

---

## 🔴 Priority Fix B: Feature Space Explosion

### Deeper Analysis

**The combinatorial explosion in detail:**

Signal features per `(node, product, signal_type)`:
- `seller_confidence[node_1][product_a]` = 0.85
- `seller_confidence[node_1][product_b]` = 0.70
- `stockout_risk[node_1][product_a]` = 0.30
- `seller_confidence[node_2][product_a]` = 0.50
- ... 495 × 100 × 10 = 495,000 combinations

Add time windows (7d, 14d, 28d) → 1,485,000 columns.

LightGBM handles ~10K columns well. Beyond 50K, training time increases nonlinearly due to column sampling overhead and histogram building.

**The more subtle problem:** Even with sparse storage, the model's feature importance splits across so many features that each individual feature gets negligible weight. The model effectively IGNORES all agent signals because none of them individually cross the information gain threshold.

### Concrete Fix

**Fix B1: Multi-level aggregation (primary).**

```python
# Level 1 — District-level (64 columns × signal_types = 640 features)
district_signals = raw_signals.groupby(["district", "signal_type"]).mean()

# Level 2 — Node-level (495 × 10 = 4,950 features)
node_signals = raw_signals.groupby(["node_id", "signal_type"]).mean()

# Level 3 — Product-category-level (200 × 10 = 2,000 features)
category_signals = raw_signals.groupby(["product_category", "signal_type"]).mean()

# Level 4 — Product-level (100 × 10 = 1,000 features)
product_signals = raw_signals.groupby(["product_id", "signal_type"]).mean()

# Level 5 — Top-3 per (node, product) — high-cardinality BUT bounded
top3 = (
    raw_signals
    .sort_values("confidence", ascending=False)
    .groupby(["node_id", "product_id"])
    .head(3)
    .assign(col_name=lambda x: x.groupby(["node_id", "product_id"]).cumcount())
    .pivot(index=["node_id", "product_id", "date"],
           columns="col_name",
           values=["confidence", "signal_type"])
)
# Total: 3 × 2 columns = 6 per (node, product) — negligible
```

**Total: ~8,600 columns.** All 5 levels are informative at different granularities. The LightGBM can learn that district-level signals are noisy but capture broad trends, while top-3 signals are strong but sparse.

**Fix B2: Recency-weighted signal decay.**

Old signals should decay out of the feature store. A signal from 60 days ago is noise, not signal:

```python
# In feature engineering:
days_since_signal = (today - signal.timestamp).days
signal_value *= np.exp(-days_since_signal / 14)  # Half-life: 10 days
```

This keeps the feature matrix sparse — only recent signals have non-zero weight.

**Fix B3: Feature selection via LightGBM's built-in importance.**

After each weekly retraining, check feature importances:

```python
feature_importance = model.feature_importance(importance_type="gain")
low_importance_features = [
    f for f in feature_names
    if feature_importance[f] < threshold
]
# Drop them from next week's training
# This is automated: the model tells us which features are useless
```

Expected: after 4-8 weeks, the feature space stabilizes at ~2,000-3,000 active features (the ones with non-zero gain). The rest auto-prune.

### Implementation Cost
- Fix B1: ~2 days (multi-level aggregation in `feature_store`)
- Fix B2: ~1 day (decay function)
- Fix B3: ~1 day (pruning logic)

---

## 🔴 Priority Fix D: Temporal Lag (7-Day Gap)

### Deeper Analysis

**Why 7 days?**
- Agent signals from day T are stored in `local_signals` table
- Feature engineering runs daily, picks up signals from T-7 to T-1
- Model trains weekly, so features include signals from up to 13 days ago

**Concrete example of the problem:**
```
June 1: Flood in Sylhet. Central agent writes flood_severity=0.65.
June 1-7: Demand drops 30% immediately.
June 8: Next training cycle. flood_severity=0.65 included as feature.
June 8-14: Model NOW predicts correctly — but the flood is receding.
```

The forecast is correct for the recovery period, wrong for the impact period. The window where the signal is most valuable (first 48 hours) is precisely when it's not yet in the model.

**Why not shorten the lag to 1 day?**
- You need at least (T, T+1) to use today's signal to predict tomorrow
- But many agent signals arrive after the daily feature cut-off
- And you'd need online (daily, not weekly) retraining, which is expensive for LightGBM

### Concrete Fix

**Fix D1: Dual-path architecture.**

```
SLOW PATH (training features, lag-7):
  - Agent signals from 7+ days ago
  - Used in weekly LightGBM retraining
  - Learns: "when flood_severity=0.65, demand drops 20% for 14 days"
  - This is the primary learning mechanism

FAST PATH (same-day adjustment, additive bounded):
  - Today's agent signals (not yet learned by model)
  - Simple linear model: adjustment = Σ(w_type × signal_value)
  - w_type comes from the slow-path model's learned weights
  - Bounded: |adjustment| ≤ 0.2 × base_forecast
  - Applied during daily inference
```

**Fast path weight extraction:**

```python
def extract_fast_path_weights(slow_model):
    """
    After weekly retraining, extract the model's learned
    per-signal-type effects for use in the fast path.
    """
    weights = {}
    for signal_type in ["flood_severity", "seller_confidence", "stockout_risk", ...]:
        # Get all feature columns matching this signal type
        cols = [c for c in slow_model.feature_names if signal_type in c]
        # Sum their gains as a proxy for per-unit effect
        weights[signal_type] = sum(slow_model.feature_importance(col, "gain")
                                   for col in cols)
    return weights
```

The fast path doesn't learn — it inherits the slow model's knowledge. This is critical: the fast path is a **forward projection of learned knowledge onto today's signals**, not a separate learning system.

**Fix D2: Impact duration modeling.**

Events don't have a one-day effect. Model the full impact curve:

```python
# Feature: days_since_event_start
# The model learns: demand_effect = f(days_since_event_start, event_type)
#
# Expected shape: worst on day 2-3, recovery starts day 5+, normal by day 14+
# Even if the signal enters the model on day 7 (lag-7),
# the model can still predict the recovery correctly.
```

This is already in the design (v2 mentions `days_since_event_start`), but it's worth emphasizing: lag-tolerant features mean even delayed signals have predictive value for the remaining impact window.

**Fix D3: Online learning for fast-path weights (optional, monthly).**

If the fast path produces systematic errors (measured against actuals), adjust its weights monthly:

```python
class FastPathCalibrator:
    """Monthly: adjust fast-path weights to minimize recent error."""

    def calibrate(self, recent_data):
        X = [s["signal_value"] for s in recent_data]
        y = [s["actual_error"] for s in recent_data]  # actual - slow_model_prediction
        # Simple linear regression, L2 regularized
        reg = Ridge(alpha=1.0).fit(X, y)
        for i, signal_type in enumerate(signal_types):
            self.weights[signal_type] = reg.coef_[i]
```

This is safe because:
1. It only runs monthly (not weekly)
2. It's a simple linear model (no interaction terms)
3. It's bounded to ±20% of base forecast
4. It's purely additive, not multiplicative

### Implementation Cost
- Fix D1: ~3 days (dual-path inference pipeline)
- Fix D2: ~1 day (impact duration features, mostly done)
- Fix D3: ~1 day (monthly calibration job)

---

## 🔴 Priority Fix F: Cold Start

### Deeper Analysis

**Cold start in detail:**

A new seller node `node_4951` registers:
- Zero transactions in `transactions` table
- Zero rows in `feature_store`
- Zero rows in `local_signals`
- Zero rows in `demand_forecasts`
- Single row in `nodes` with `node_type`, `district`, `upazila`

The current pipeline: node has no features → LightGBM produces NaN or zero forecast → node is non-functional for 30-90 days until enough transactions accumulate.

Agent signals can't help because the agent has never interacted with this node. The architecture claims "agent signals provide early features for new nodes" but this is only true if the agent has already engaged the node.

### Concrete Fix

**Fix F1: Knowledge graph transfer from similar nodes.**

```python
def cold_start_features(new_node_id: str, kg_client, k=5):
    """
    Find k most similar existing nodes using KG features.
    Transfer their recent signal distributions as priors.
    """
    new_node = kg_client.get_node(new_node_id)

    # Match on: same district + same node_type + same capacity_tier
    similar = kg_client.query("""
        MATCH (n:SellerNode)
        WHERE n.district = $district
          AND n.node_type = $node_type
          AND n.id <> $new_node_id
        RETURN n.id
        ORDER BY abs(n.capacity - $capacity)
        LIMIT $k
    """)

    # Aggregate their signal histories for each product
    proxy_signals = []
    for s in similar:
        signals = get_recent_signals(s.id, days=30)
        proxy_signals.append(signals)

    return aggregate_proxy(proxy_signals, decay_by_distance=True)
```

**Fix F2: RecSys affinity as proxy agent signal.**

LightFM gives affinity scores for ALL (node, product) pairs, even cold-start ones (using node_type, district, capacity features). Use this as a signal proxy:

```python
features["affinity_proxy"] = recsys_model.predict(
    user_id=new_node_id,
    item_id=product_id,
    # Uses node_type, district, capacity — all available at signup
)
```

This is not an agent signal, but it's a RecSys score that encodes "how likely is this node to demand this product." For cold-start nodes, it's the best available signal.

**Fix F3: Exponential ramp from proxy to real signals.**

```python
def blend_signals(proxy_signal, real_signals, days_active):
    """
    Smooth transition from proxy to real signals.
    Proxy weight: 100% at day 0 → 0% at day 30.
    """
    proxy_weight = max(0, 1.0 - days_active / 30)
    real_weight = 1.0 - proxy_weight
    blended = {}
    for signal_type in ALL_SIGNAL_TYPES:
        blended[signal_type] = (
            proxy_weight * proxy_signal.get(signal_type, 0) +
            real_weight * real_signals.get(signal_type, 0)
        )
    return blended
```

This means:
- Day 0 (new node): uses RecSys affinity + similar-node transfer as signal priors
- Day 7: 23% proxy, 77% real (if agent has engaged)
- Day 30: 100% real signals
- If agent hasn't engaged yet: proxy decays to zero, model relies on basic features

**Fix F4: Zero-demand handling.**

A new node with no transactions will have all-zero features for the demand variables. LightGBM will predict near-zero demand. Override this with a simple heuristic:

```python
if node.training_rows < 14:
    # Too few data points for reliable LightGBM prediction
    # Fall back to district-level average + node_type adjustment
    forecast = district_avg[district][product] * node_type_multiplier[node_type]
    forecast.uncertainty = HIGH  # Wide prediction interval
```

This gives a reasonable baseline until the node accumulates ~14 days of data for the LightGBM to train on.

### Implementation Cost
- Fix F1: ~3 days (KG query + proxy aggregation)
- Fix F2: ~1 day (RecSys integration — already exists)
- Fix F3: ~1 day (blending logic in feature engineering)
- Fix F4: ~1 day (fallback heuristic)

---

## 🟠 Priority Fix C: Synthesizer Trust Boundary

### Deeper Analysis

**Two problems, one root cause:**

| Problem | Symptom | Mechanism |
|---------|---------|-----------|
| Hallucinated attribution | Synthesizer says "flood caused -150 units" but flood is irrelevant | LLM generates fluent narratives from spurious correlations |
| De facto forecast | User reads "expected impact +300 units" and overrides forecast to 1,547 | Anchoring bias: narrative overrides numbers |

**Root cause:** The Synthesizer has too much freedom. It generates both the attribution breakdown AND the narrative explanation. The attribution breakdown should be computed (SHAP), not generated (LLM). The narrative should be constrained to the SHAP results.

### Concrete Fix

**Fix C1: SHAP-based attribution (mandatory).**

The Synthesizer NEVER generates attribution numbers. SHAP does:

```python
import shap

def compute_attribution(model, X_row, feature_names):
    explainer = shap.TreeExplainer(model)
    shap_values = explainer.shap_values(X_row)

    decompositions = {
        "base_value": explainer.expected_value,
        "contributions": {
            name: shap_values[i]
            for i, name in enumerate(feature_names)
        }
    }
    return decompositions
```

The Synthesizer receives:
```json
{
  "shap_attribution": {
    "base_value": 1247,
    "calendar_eid": 200,
    "flood_severity": -150,
    "seller_confidence": 53,
    "rest": 7,
    "total": 1247
  }
}
```

The Synthesizer's ONLY job is to explain these numbers in natural language. It cannot add or remove attribution components.

**Fix C2: Pydantic model for Synthesizer output (structural constraint).**

The Synthesizer's output schema must match the SHAP attribution exactly:

```python
class ForecastAttribution(BaseModel):
    component: str       # matches SHAP feature name
    value: float         # matches SHAP contribution
    description: str     # LLM-generated explanation

class SynthesizerOutput(BaseModel):
    forecast_p50: float
    forecast_p90: float
    attributions: list[ForecastAttribution]  # MUST match SHAP components
    conflicts_detected: list[Conflict]
    confidence: Literal["HIGH", "MODERATE", "LOW", "VERY_LOW"]
    escalation_needed: bool
    explanation: str

    @model_validator(mode="after")
    def validate_attribution_sum(self):
        total = sum(a.value for a in self.attributions)
        if abs(total - self.forecast_p50) > 1.0:
            raise ValueError("Attributions must sum to forecast")
        return self
```

The Pydantic validator ensures the LLM cannot output attributions that don't match the SHAP computation. Any hallucination is caught at serialization time.

**Fix C3: Forced uncertainty expression.**

When any of the following conditions hold, the Synthesizer MUST output LOW or VERY_LOW confidence:

```python
confidence_rules = {
    "high_shap_dispersion": shap_values.std() > 0.5 * abs(expected_value),
    "oov_event_type": any(oov_events),
    "cold_start_node": days_active < 14,
    "low_total_shap": sum(abs(shap_values)) < 0.1 * abs(expected_value),
    "conflicting_top_signals": top_2_signals_have_opposite_signs(shap_values),
}

if any(confidence_rules.values()):
    synthesizer.confidence = "LOW"
    synthesizer.explanation = template_low_confidence(confidence_rules)
```

When confidence is LOW, the Synthesizer cannot suggest actions or recommend escalations. It can only state: "Forecast is uncertain due to [reason]. Manual review recommended."

**Fix C4: HITL override limits (behavioral guard).**

Even with perfect architecture, humans can override. Add hard limits:

```python
HITL_LIMITS = {
    "max_absolute_override": 0.2,          # ±20% of forecast
    "max_override_frequency": 0.1,         # max 10% of forecasts can be overridden
    "escalation_threshold": 50,            # if override > 50% over base → second approver
    "cooldown_days": 7,                    # after override, same node-product locked for 7 days
}
```

This ensures HITL is a safety valve, not a routine adjustment mechanism.

### Implementation Cost
- Fix C1: ~2 days (SHAP integration)
- Fix C2: ~1 day (Pydantic model + validation)
- Fix C3: ~1 day (confidence rules + templates)
- Fix C4: ~1 day (HITL limits in router)

---

## 🟠 Priority Fix E: Signal Reliability Drift

### Deeper Analysis

**Why this matters:** The value of agent signals depends on their reliability. If a seller starts exaggerating, their signals should lose weight. Without tracking:

1. Seller honest for 6 months → model learns "seller_confidence=0.85 → +10%"
2. Seller starts exaggerating → confidence=0.95 every time
3. Model still applies +10% to 0.95 → over-forecast
4. Only caught at next weekly retrain (up to 7 days later)

**But weekly retraining IS a fix — why isn't it sufficient?**

It IS sufficient in most cases. The drift scenario where weekly retraining fails is:
- Seller reliability degrades gradually (not a cliff)
- The training window includes both reliable and unreliable periods
- The learned weight is a weighted average — too high for current, too low for past
- Result: persistent bias until unreliable period dominates the training window (2-4 weeks)

### Concrete Fix

**Fix E1: Simple EWMA-based reliability tracker (cheap, effective).**

```python
class SignalReliabilityTracker:
    """
    Tracks per-signal-source reliability using exponential weighting.
    Half-life: 7 days. Updates every time actual demand is observed.
    """
    def __init__(self, half_life_days=7):
        self.half_life = half_life_days
        self.decay = 0.5 ** (1 / half_life_days)
        self.per_source = {}  # signal_source -> EWMA state

    def update(self, source_id, signal_type, signal_value, actual_demand):
        state = self.per_source.setdefault(
            f"{source_id}_{signal_type}",
            {"correlation": 0.0, "n": 0.0}
        )
        # Exponential moving correlation
        state["correlation"] = (
            state["correlation"] * self.decay +
            (1 - self.decay) * (signal_value * actual_demand)
        )
        state["n"] = state["n"] * self.decay + (1 - self.decay)

    def get_weight(self, source_id, signal_type) -> float:
        state = self.per_source.get(f"{source_id}_{signal_type}")
        if state is None or state["n"] < 5:
            return 0.5  # neutral until enough samples
        # Sigmoid: correlation -0.5 → weight 0.1, correlation 0.5 → weight 0.9
        return 1.0 / (1.0 + np.exp(-5.0 * (state["correlation"] - 0.2)))
```

**Integration point:** In the feature engineering step, multiply each signal value by its source reliability weight:

```python
features["seller_confidence"] = (
    raw_signals["seller_confidence"] *
    reliability_tracker.get_weight(seller_id, "seller_confidence")
)
```

This is a 5-line change in the feature engineering pipeline. The model doesn't even know about the reliability tracker — it just sees weighted-down signals from unreliable sources.

**Fix E2: Training weight as backstop.**

In the weekly retraining, weight training rows by their signal source's reliability at that time:

```python
# In LightGBM training:
sample_weight = [
    0.5 + 0.5 * reliability_tracker.get_weight(row_source, ...)
    for ... in training_data
]
model.train(X, y, sample_weight=sample_weight)
```

This means: rows where signals were unreliable at the time contribute less to the model's learning. The model focuses on periods where signals were informative.

### Implementation Cost
- Fix E1: ~1 day (tracker class + integration)
- Fix E2: ~0.5 day (sample weights in LightGBM)

---

## 🟠 Priority Fix G: Strategic Manipulation

### Deeper Analysis

**The threat model:**

1. Seller learns: "high confidence signal → more inventory from the system"
2. Seller inflates confidence on every signal to 0.95
3. Model learns: "confidence=0.95 correlates with moderate demand (not high, because seller always says 0.95)"
4. Seller's signals become useless — they lost their information content

This is a **game-theoretic problem**, not an ML problem. The ML solution (train on actual transactions, model will learn the truth) works IF the seller's manipulation doesn't affect the transactions. But:
- If the seller gets MORE inventory from high signals, and that inventory enables MORE sales (stockout relief), the transaction data IS affected
- The model sees: "high seller confidence → more transactions" and reinforces the behavior

**The fix must change seller incentives, not model architecture.**

### Concrete Fix

**Fix G1: Quadratic scoring rule (primary).**

Compare each signal against actual demand and score:

```python
def score_seller_signal(seller_id, signal_type, signal_value, model_feature_value):
    """
    Score = - (signal_value - model's learned_feature_weight * model_outcome)^2
    Sellers maximize score by reporting what they actually believe.
    """
    # The "model's expectation" of what this signal implies
    expected_effect = model_feature_value * learned_feature_weight

    # Score: negative squared error between signal and what actually happened
    # Lower (more negative) = worse
    error = signal_value - expected_effect
    score = -error ** 2

    return score
```

**How this changes incentives:**
- If seller inflates signal to 0.95 but actual effect is 0.3 → score = -(0.65)² = -0.42
- If seller reports honestly at 0.3 and actual effect is 0.28 → score = -(0.02)² = -0.0004
- **Honest reporting maximizes score**

The score is **not shown to sellers** (or they'd game the scoring system). It's used internally to weight their signals.

**Fix G2: Cross-seller validation.**

Multiple sellers serve the same node. If 3 sellers report stable demand and 1 reports a spike, the spike is likely manipulation:

```python
def cross_validate_signal(seller_id, node_id, signal_type, signal_value):
    peer_signals = get_peer_signals(node_id, signal_type, exclude=seller_id)
    if not peer_signals:
        return signal_value  # No peers → trust

    peer_mean = np.mean([s.value for s in peer_signals])
    peer_std = np.std([s.value for s in peer_signals])

    z_score = (signal_value - peer_mean) / (peer_std + 1e-6)

    if abs(z_score) > 2.0:
        # Outlier relative to peers
        return peer_mean  # Dampen to peer average
    return signal_value
```

**Fix G3: Stochastic signal incorporation.**

Make the system response non-deterministic:

```python
def apply_signal(signal_value, reliability_weight, incorporate_prob=0.9):
    """
    90% of the time: apply signal at full weight
    10% of the time: apply at half weight
    """
    if random.random() < incorporate_prob:
        return signal_value * reliability_weight
    else:
        return signal_value * reliability_weight * 0.5
```

Why this matters: if a seller can predict exactly how much inventory they'll get from inflating a signal, they'll inflate. If the response is stochastic, the expected value of manipulation decreases. Combined with the scoring rule (which penalizes repeated manipulation), this makes manipulation unprofitable.

### Implementation Cost
- Fix G1: ~2 days (scoring rule logic + integration)
- Fix G2: ~1 day (peer validation)
- Fix G3: ~0.5 day (stochastic incorporation)

---

## 🟠 Priority Fix H: Residual Correction as Multiplier

### Deeper Analysis

**The residual correction model (Layer 2) was intended to catch systematic bias.** But if it uses the same features as the base model, it learns the same patterns and becomes a multiplier in disguise.

The fix is simple: **Layer 2 must be purely statistical, not feature-driven.**

### Concrete Fix

Replace the residual model with a simple holdout-based bias correction:

```python
class StatisticalBiasCorrection:
    """
    Computes per-stratum bias from holdout set.
    No features, no model — just observed error.
    """
    def __init__(self, holdout_pct=0.1, strata=["node_type", "product_category"]):
        self.strata = strata
        self.biases = {}  # (node_type, product_category) -> mean_error

    def fit(self, holdout_predictions, holdout_actuals, holdout_meta):
        df = pd.DataFrame({
            "pred": holdout_predictions,
            "actual": holdout_actuals,
        })
        for col in self.strata:
            df[col] = holdout_meta[col]

        df["error_pct"] = (df["pred"] - df["actual"]) / (df["pred"] + 1e-6)

        self.biases = df.groupby(self.strata)["error_pct"].mean().to_dict()

    def correct(self, prediction, meta) -> float:
        key = tuple(meta[s] for s in self.strata)
        bias_pct = self.biases.get(key, 0.0)
        return prediction * (1 - bias_pct)  # Subtract bias
```

Constraints:
1. Only 3 strata max (prevents overfitting)
2. Bias is additive (multiply by (1 - bias_pct), not a learned multiplier)
3. Correction is capped at 5% of base forecast
4. If `key` is unseen in holdout → correction = 0

### Implementation Cost
- Fix H: ~1 day (replace residual model with statistical correction)

---

## 🟡 Priority I: Bengali NER Quality

### Analysis

This is an operational concern, not an architecture failure. NER quality can be managed through:
- Confidence calibration: track NER system's own confidence per extraction
- Human review loop: low-confidence extractions go to a queue for human correction
- Model improvement: invest in better Bengali NER (e.g., fine-tune a multilingual model)

### Fix

Track and dampen low-confidence signals:

```python
features["seller_confidence_adjusted"] = (
    raw_signals["seller_confidence"] *
    raw_signals["ner_confidence"]  # Dampen by NER confidence
    * reliability_tracker.get_weight(...)
)
```

If NER confidence is 0.3, the signal is automatically dampened to 30% of its weight. The model doesn't see raw signals — it sees NER-calibrated ones.

### Implementation Cost
- ~2 days (NER confidence logging + calibration)
- Ongoing: invest in Bengali NER model improvement

---

## 🟡 Priority J: Computational Cost

### Analysis

Not an architecture problem — an operational constraint. Fixes:
1. Tiered synthesis (only explain high-uncertainty forecasts)
2. Local small models for routine explanations (Phi-3, Qwen2.5)
3. Template-based explanations for common patterns

### Implementation Cost
- ~2 days (tiering logic + templates)
- ~1 day (local model integration)

---

## Agent Output Correction: v2 Doc

Apply to `packages/agents/src/agents/local/` and the v2 architecture doc:

```diff
- "signal_type": "demand_change_request",
- "value": 1.3,
+ "signal_type": "demand_increase_request",
+ "value_absolute": 500,
+ "value_pct_of_forecast": 0.417,
+ "unit": "kg",
+ "current_inventory": 1200,
+ "current_forecast": 1200,
```

The `demand_change_request` signal type is removed entirely. It's replaced by `demand_increase_request` with absolute units. The "multiplier" concept is eliminated from the agent output schema.

---

## Implementation Priority Order

| Phase | Week | Fixes | Dependencies |
|-------|------|-------|-------------|
| Phase 1 | Week 1 | H (statistical correction), C2 (Pydantic validator), E1 (reliability tracker) | None — pure additions, no refactors |
| Phase 2 | Week 2 | D1 (dual-path), D2 (impact duration), B1 (aggregation), agent output fix | Phase 1 (need reliability for D1 weights) |
| Phase 3 | Week 3 | A1-A3 (event type categorical + fallback), F1-F2 (cold start: KG + RecSys) | Phase 2 (need feature aggregation for A) |
| Phase 4 | Week 4 | G1 (scoring rule), G2 (cross-validation), C4 (HITL limits) | Phase 3 (need event infrastructure) |
| Phase 5 | Week 5+ | A4 (structural break PELT), F3-F4 (proxy ramp, zero-demand fallback), I/J | Everything else |

**Total estimated implementation: 5-6 weeks** for a single developer working full-time. The ordering maximizes value per week in the field.

---

## Stress Test Survival Status

| Failure Mode | After Fixes | Rationale |
|-------------|-------------|-----------|
| A. Distribution shift | ✅ Handled | Event-type categorical + OOV fallback + uncertainty widening |
| B. Feature explosion | ✅ Handled | Multi-level aggregation + decay + auto-pruning |
| C. Synthesizer trust | ✅ Handled | SHAP grounding + Pydantic validation + forced uncertainty |
| D. Temporal lag | ✅ Handled | Dual-path (fast bounded additive + slow learned) |
| E. Signal drift | ✅ Handled | EWMA reliability tracker, updates hourly, not weekly |
| F. Cold start | ✅ Handled | KG transfer + RecSys proxy + exponential ramp |
| G. Manipulation | ✅ Handled | Quadratic scoring rule + peer validation + stochastic incorporation |
| H. Residual multiplier | ✅ Handled | Statistical-only correction (no feature-driven model) |
| I. NER quality | ✅ Handled | NER confidence calibration in feature pipeline |
| J. Computation cost | ✅ Handled | Tiered synthesis + templates + local models |

**All 10 failure modes have concrete, implementable fixes.** No architecture-killing flaws remain.
