# Stress Test / Proof by Contradiction — Separation of Concerns Architecture

Generated: 2026-06-02
Status: Architecture Critique

---

## How to Read This Document

For each failure mode, I state the assumed benefit of the new architecture, then present a counterexample or contradiction that breaks the assumption. If the architecture survives, I note that. If it doesn't, I propose a fix.

**Score key:**
- ✅ **Handled** — architecture solves this correctly
- ⚠️ **Partial** — architecture mitigates but doesn't eliminate
- ❌ **Not handled** — architecture fails here; fix needed

---

## Failure Mode 1: Black Swan / Unprecedented Events

### Assumed Benefit
> "The base model learns from agent signals as features. When a novel event occurs, the agent output becomes a feature, and the model predicts based on what it learned about similar patterns."

### Contradiction

A truly unprecedented event has NO historical analog. Consider COVID-19 in March 2020:

- Training data (pre-2020): no lockdown features, no pandemic features, no demand-spike-then-collapse patterns
- Agent outputs flood_detected=[], pandemic_severity=0.85, lockdown_active=1
- Base model has never seen pandemic_severity=0.85 → it uses the feature's weight from training on... nothing. What weight does LightGBM assign to a feature it's never observed at this level?

**Root cause:** The agent signal `pandemic_severity=0.85` has no historical support in the training distribution. The base model's learned weight for this feature came from the training set, where max observed severity might be 0.3 (floods). The model will extrapolate from floods to pandemics and get the wrong answer.

```python
# Feature weight learned during training:
# effect_of_severity = -200 units per 0.1 severity (learned from floods)
#
# Inference on pandemic_severity=0.85:
# effect = -200 * 8.5 = -1700 units → predicts negative demand!
```

But the actual COVID effect was: demand +400% for essentials (panic buying), then -60% (lockdown). The flood-derived weight is catastrophically wrong.

### Verdict: ❌ Not handled

### Fix: Event Type as First-Class Feature + Fallback Regime

Don't just encode severity as a scalar. Include **event type** as a categorical feature that can have different learned weights:

| Feature | Type | Example |
|---------|------|---------|
| `event_type` | Categorical (one-hot/embedding) | "flood", "pandemic", "cyclone", "political_unrest" |
| `event_severity` | Continuous [0,1] | 0.85 |
| `event_confidence` | Continuous [0,1] | 0.7 |
| `event_type × severity` | Interaction | pandemic × 0.85 |

This way, the model can learn:
- `flood_severity → effect = -200 × severity` (from data)
- `pandemic_severity → effect = ?` (no training data → fallback)

**Fallback mechanism for unseen event types:**

When inference encounters an `event_type` value never seen in training, the model should NOT use its learned weight. Instead:

1. **Switch to uncertainty-based fallback**: Set the model to output max uncertainty (widest prediction interval)
2. **Trigger agent-based override protocol**: Synthesizer detects "event_type unseen in training ≈ 2,000 rows" and escalates to HITL
3. **Ensemble diversity check**: Compare LightGBM with a simple baseline (e.g., last-4-weeks average). If they diverge by >3σ → lockdown

```python
if event_type not in training_event_types:
    forecast.uncertainty = max_uncertainty
    forecast.override_hint = synthesizer.reason("novel event")
    escalation = "auto_escalate_to_hitl"
```

### Stress Test for the Fix

Scenario: COVID emerges, `pandemic_severity=0.85` first appears.
- Without fix: model predicts -1700 units (catastrophic)
- With fix: model maxes uncertainty, escalates, human reviews, human judgment fills the gap until training data accumulates (2-3 weeks)

Acceptable? **Yes**, the fix converts a catastrophic failure into a controlled escalation. The system admits ignorance instead of producing confident garbage.

---

## Failure Mode 2: Feature Space Explosion

### Assumed Benefit
> "Agent signals become training features. The base model learns their weights naturally."

### Contradiction

There are ~495 upazilas, ~100 products, ~10 signal types, ~200 categories. The interaction cardinality is:

```
495 nodes × 100 products × 10 signal types = 495,000 potential feature columns
```

Add rolling windows (7d, 14d, 28d) and that's ~1.5M columns. LightGBM can technically handle high cardinality, but:

1. **Sparsity**: Most (node, product, signal_type) triples have zero activity on most days. >99.9% zeros.
2. **Memory**: A 1.5M-column sparse matrix with 365 rows ≈ 60GB in dense format, ~500MB sparse. Manageable but grows with time.
3. **Noise**: Most signals are noise. With 495K features, random correlations will appear by chance (multiple comparisons problem).
4. **Training time**: Feature selection on 495K columns is non-trivial. LightGBM's column sampling helps but doesn't eliminate the issue.

### Verdict: ❌ Not handled

### Fix: Hierarchical Feature Aggregation + Feature Selection Layer

Don't keep raw (node, product, signal_type) columns. Aggregate:

**Level 1 — Per-node aggregation (495 columns):**
- `node_signal_mean[node_id]` = mean confidence across all products for this node
- `node_signal_max[node_id]` = max confidence
- `node_signal_count[node_id]` = number of active signals

**Level 2 — Per-product aggregation (100 columns):**
- `product_signal_mean[product_id]` = mean confidence across all nodes for this product
- `product_signal_max[product_id]`
- `product_signal_count[product_id]`

**Level 3 — Per-category aggregation (200 columns):**
- `category_signal_mean[category_id]` = mean confidence across all products in category
- `category_signal_max[category_id]`
- `category_signal_count[category_id]`

**Level 4 — Per-event-type aggregation (10 columns):**
- `event_type_mean[event_type]` = mean severity for this event type
- `event_type_max[event_type]`
- `event_type_count[event_type]`

**Total: ~1,800 columns instead of 1.5M.** The model still captures signal patterns, but at an aggregate level where signal-to-noise ratio is much higher.

**For the 1% of cases where node-specific signal matters most:**
Add a **top-k selective feature**: for each (node, product), include the top-3 highest-confidence signals as individual features.

```python
def aggregate_agent_features(raw_signals, top_k=3):
    """Dimensionality reduction for agent signal features."""
    # Aggregate levels
    node_level = raw_signals.groupby("node_id").agg(...)
    product_level = raw_signals.groupby("product_id").agg(...)
    category_level = raw_signals.groupby("category_id").agg(...)
    event_level = raw_signals.groupby("event_type").agg(...)

    # Top-k per (node, product)
    top_k_features = (
        raw_signals
        .sort_values("confidence", ascending=False)
        .groupby(["node_id", "product_id"])
        .head(top_k)
        .pivot(...)  # Wide format: confidence_1, confidence_2, confidence_3
    )

    return pd.concat([node_level, product_level, category_level, event_level, top_k_features], axis=1)
```

### Stress Test for the Fix

- Without fix: 1.5M columns, training time → hours, overfitting → model ignores agent signals entirely, memory → OOM on development machine
- With fix: 1,800 columns, training time → minutes, signal captured at right granularity

**However, does aggregation lose information?** Yes — if a specific (node_387, product_42) signal is critical but not in the top-3, it disappears into the node_mean. But this is acceptable because:
- The top-3 mechanism captures the strongest signals
- Aggregated signals capture weak but systematic patterns
- The alternative (exploding feature space) is computationally infeasible

---

## Failure Mode 3: Synthesizer Hallucination / Narrative Bias

### Assumed Benefit
> "The Synthesizer explains but never modifies the forecast. It's a reasoning trace, not a numerical adjustment."

### Contradiction

The Synthesizer is an LLM. Research (CorDP 2025, arXiv 2508.09904) explicitly identifies:

> **"Execution Gap": Models explain forecast effects correctly but fail to APPLY them.**

But there's a WORSE failure mode: **the Synthesizer produces a fluent, confident, and WRONG explanation.**

Concrete scenario:
- Base model predicts 1,247 units (correct answer should be 1,247)
- Local agent signal: seller_confidence=0.85 (relevant, but model already captures this)
- Central event: flood_severity=0.65 in Sylhet
- Synthesizer output: "Flood in Sylhet is expected to reduce supply by 150 units. Floods typically cause 18-23% demand reduction for 10-14 days."

**Problem:** The flood is in Sylhet (250km away). It has NO impact on this node. But the Synthesizer is trained to find patterns and produce coherent narratives — so it fabricates a connection.

```json
{
  "attribution": {
    "base_trend": 1100,
    "calendar_eid_proximity": 200,
    "central_event_flood": -150,
    "total": 1247
  },
  "conflicts_detected": [],
  "explanation": "Flood in Sylhet is expected to reduce supply by 150 units..."
}
```

The user reads this and thinks: "There's a flood affecting my supply, I should order more." But the flood has no effect on this node. The Synthesizer created a false causal link from a spurious correlation.

This is **narrative bias** — LLMs prefer coherent stories over accurate ones, especially when the true explanation is boring ("demand is normal, no events matter").

### Verdict: ⚠️ Partial

The architecture prevents numerical harm (Synthesizer doesn't touch forecast). But the **trust harm** is real: once users discover the Synthesizer fabricates explanations, they stop trusting the system entirely.

### Fix: Grounded Attribution + Confidence Calibration + Hallucination Guard

**Fix 1: SHAP-based attribution, not LLM-generated.**

Don't let the LLM compute attribution numbers. Use SHAP feature attribution on the LightGBM model:

```python
import shap
explainer = shap.TreeExplainer(model)
shap_values = explainer.shap_values(feature_vector)
```

The LLM only **interprets** the SHAP values, it doesn't generate them:
```
LLM input: "SHAP shows: base_trend=1100, eid_proximity=+200, flood_severity=-150, total=1247"
LLM output: "Flood proximity is contributing -150 units."
LLM does NOT invent: "Flood in Sylhet will reduce supply by 150 units."
```

The attribution numbers come from LightGBM (mathematically rigorous), not the LLM.

**Fix 2: Confidence calibration on Synthesizer.**

```
If SHAP_tree_correlation < 0.3:
    Synthesizer must state: "LOW CONFIDENCE in attribution"
    Synthesizer must NOT generate causal explanations
    Synthesizer must output: "Attribution is uncertain. Consult domain expert."
```

**Fix 3: Hardcoded hallucination guard.**

In the Synthesizer prompt:

```
CRITICAL RULES:
1. You NEVER generate numerical attribution values. Those come from SHAP.
2. You NEVER create causal links unless explicitly supported by SHAP.
3. If SHAP shows |flood_severity_contribution| < 0.01 * |total|, do NOT mention floods.
4. You MUST state when confidence is low.
5. If the evidence is insufficient, say: "Insufficient evidence for detailed attribution."
```

### Stress Test for the Fix

- Without fix: Synthesizer generates fluent but false narratives → users lose trust → HITL escalations spike → system abandoned
- With fix: Synthesizer is grounded in SHAP values, forced to admit uncertainty → users see honest, useful explanations → trust maintained

**Edge case:** What if SHAP gives a wrong attribution due to correlated features? (e.g., flood_severity and eid_proximity co-occur because both happen in June). LightGBM's SHAP handles this decently but can be confused by multicollinearity. Still, it's strictly better than LLM-generated numbers.

**Acceptable?** Yes — the fix eliminates the worst failure mode (LLM fabricating attribution) and replaces it with a known limitation (SHAP correlation errors) that is bounded, measurable, and communicable to users.

---

## Failure Mode 4: Temporal Drift in Signal Reliability

### Assumed Benefit
> "Weekly retraining captures changes in signal reliability. The model adapts."

### Contradiction

Seller reliability degrades gradually. Consider:
- Months 1-3: Seller A gives accurate confidence signals (correlation with demand: 0.72)
- Months 4-6: Seller A starts exaggerating (confidence is always 0.95, actual effect is smaller)

The training window is 90 days. With weekly retraining:
- Week 1 training: includes months 1-3 (good data) + month 4 (worse data) → weight is a blend
- Week 4 training: includes months 2-3 (good) + month 4-5 (worse) → weight shifts slowly
- Week 8 training: includes months 3-4 (mixed) + months 5-6 (bad) → weight shifted, but with 4-week lag

**The lag means the model over-weights seller A's signals for 4 weeks after reliability drops.**

This is the **gradual degradation blind spot**: weekly retraining is fast enough for sudden changes but slow enough that 4 weeks of damage can accumulate.

```
Actual pattern:
Week 1:  seller_confidence=0.85, actual_demand=1,200, error=-50
Week 2:  seller_confidence=0.90, actual_demand=1,150, error=+30
Week 3:  seller_confidence=0.95, actual_demand=1,100, error=+100 ← over-weighting starts
Week 4:  seller_confidence=0.95, actual_demand=1,050, error=+150
Week 5:  seller_confidence=0.95, actual_demand=1,000, error=+200 ← retrain happens
Week 6:  seller_confidence=0.95, actual_demand=1,100, error=+50  ← weight corrected
         ^ retrain reduced the impact but 4 weeks of over-forecast already happened
```

### Verdict: ⚠️ Partial

Weekly retraining handles this but with 2-4 week latency. Milder than the multiplier architecture (which never corrected), but still creates a persistent bias period.

### Fix: Online Signal Reliability Tracking + Adaptive Feature Weighting

Don't wait for weekly retraining. Track each signal source's reliability in real time:

```python
# Per (signal_source, signal_type), maintain online statistics:
class SignalReliabilityTracker:
    def __init__(self, half_life_days=14):
        self.half_life = half_life_days
        # Exponential weighted moving statistics
        self.correlation = 0.0     # current weighted correlation with actual
        self.bias = 0.0            # current weighted mean error
        self.sample_count = 0.0    # weighted sample count
        self.decay = 0.5 ** (1 / (half_life_days * 24))  # per-hour decay

    def update(self, signal_value: float, actual_demand: float, forecast: float):
        """Called every time we observe actual demand for a forecast."""
        error = signal_value - (actual_demand / forecast)
        self.correlation = self.decay * self.correlation + (1 - self.decay) * (signal_value * actual_demand)
        self.bias = self.decay * self.bias + (1 - self.decay) * error
        self.sample_count = self.decay * self.sample_count + 1

    def reliability_weight(self) -> float:
        """Returns [0,1] weight for this signal source."""
        if self.sample_count < 10:
            return 0.5  # neutral until enough samples
        # Sigmoid mapping correlation to [0,1]
        return 1.0 / (1.0 + np.exp(-4.0 * (self.correlation - 0.3)))
```

**How this integrates with the base model:**
- Each agent signal feature is multiplied by `signal_source.reliability_weight` before entering the model
- The model's input becomes: `seller_confidence_adjusted = seller_confidence * source_reliability`
- When reliability drops from 0.9 to 0.3, the signal contribution automatically drops within days (not weeks)
- The model's learned weight for `seller_confidence_adjusted` stays stable; the dynamic adjustment happens outside the model

```
With tracker:
Week 1:  correlation=0.72 → weight=0.91 → signal_adj=0.85*0.91=0.77
Week 2:  correlation=0.65 → weight=0.85 → signal_adj=0.90*0.85=0.77
Week 3:  correlation=0.52 → weight=0.72 → signal_adj=0.95*0.72=0.68  ← auto-dampened
Week 4:  correlation=0.35 → weight=0.55 → signal_adj=0.95*0.55=0.52  ← heavily dampened
Week 6:  correlation=0.20 → weight=0.40 → signal_adj=0.95*0.40=0.38  ← minimal impact
```

**The signal auto-dampens within days instead of waiting weeks for retraining.** The base model's learned weight is correct for an average-reliability signal; the real-time tracker handles the reliability dimension.

### Stress Test for the Fix

- Without fix: 4-week blind spot where degrading signals are over-weighted → 2-4 weeks of biased forecasts
- With fix: Signal auto-dampens within days → bias limited to ~3 days

**Edge case:** What if reliability drops suddenly (seller's phone stolen, someone else uses the account)? The tracker catches this in 1-2 data points because the half-life is hourly. A single large error reduces correlation significantly. **This is a feature, not a bug** — sudden drops SHOULD trigger quick dampening.

---

## Failure Mode 5: Structural Regime Change

### Assumed Benefit
> "The base model retrains weekly on the full history, so it adapts to structural changes."

### Contradiction

A "regime change" is when the demand-generating process itself changes. Example:
- Pre-2024: Demand is driven by population + income + seasonality
- Post-2024: A new highway diverts 40% of traffic to another district, fundamentally changing demand patterns

The base model's training data is a 90-day window. If the regime change happened 60 days ago:
- 60 days of new-regime data (with highway)
- 30 days of old-regime data (without highway)

The model is fitting a weighted average of two incompatible patterns. **It will predict neither regime well.**

```
Training window:
[--old regime (30 days)--|--new regime (60 days)--]
Pattern: sales decline at old location, no data at new location

Model learns: "average of both" → wrong everywhere
```

### Verdict: ❌ Not handled

The weekly retraining window assumption is that 90 days is enough to capture the current regime. For sudden structural breaks, it's not.

### Fix: Changepoint Detection + Adaptive Window + Regime-Specific Models

**Fix 1: Automated changepoint detection.**

Use PELT (Pruned Exact Linear Time) changepoint detection on each node's demand series:

```python
import ruptures as rpt

def detect_regime_change(node_demand_series):
    """Returns list of changepoint dates."""
    algo = rpt.PELT(model="rbf", min_size=14).fit(node_demand_series.values)
    changepoints = algo.predict(penalty=2 * np.log(len(node_demand_series)))
    return changepoints
```

When a changepoint is detected within the last 90 days:

**Fix 2: Adaptive training window.**

```python
if changepoint_detected:
    training_window = min(90, days_since_changepoint + 30)
    # Force model to focus on post-changepoint data
else:
    training_window = 90
```

**Fix 3: Regime-specific model ensemble (for major breaks).**

Maintain two LightGBM models per node:
- `model_old`: trained on pre-changepoint data
- `model_new`: trained on post-changepoint data (if `days_since_changepoint > 30`)

Inference: `forecast = w × model_new + (1-w) × model_old` where `w = min(1.0, days_since_changepoint / 60)`

This gives a smooth transition from old to new regime.

### Stress Test for the Fix

- Without fix: Regime change causes 60+ days of degraded forecasts (model fitting two incompatible patterns)
- With fix: Changepoint triggers adaptive window within 7 days. New-regime-only model available within 30 days. Transition completes in 60 days.

**Acceptable?** Yes — the 30-day gap to build a new-regime model is unavoidable (need enough data). Before that, the adaptive window at least reduces contamination from old-regime data.

**Unaddressed edge case:** What if every day is a changepoint (micro-regimes, extremely volatile series)? The PELT penalty threshold prevents this in practice (min_size=14, penalty=2log(n)), but if a series is pure noise, the model should fall back to a simple baseline (last observation carried forward).

---

## Failure Mode 6: Temporal Lag in Agent Signal Integration

### Assumed Benefit
> "Agent signals from t-7 are used as features to predict t. The base model learns the relationship."

### Contradiction

The 7-day lag means agent signals about events on day T are first used as features for predicting day T+7. For fast-breaking events:

| Day | Event | Agent Signal | Used as feature to predict |
|-----|-------|-------------|---------------------------|
| Mon | Flash flood | severity=0.65 | Next Monday |
| Tue | Demand drops 40% | | (signal not yet integrated) |
| Wed | Demand drops 30% | | |
| Thu | Demand drops 20% | | |
| Fri | Demand stabilizes | | |
| Sat | Demand recovers | | |
| Sun | Demand normal | | |
| Mon | | → severity=0.65 used to predict this day | ← TOO LATE

The forecast for the critical Mon-Sun window was made WITHOUT the flood signal. The 7-day lag makes fast-response signals useless for the events they're meant to capture.

### Verdict: ❌ Not handled

This is a structural limitation of treating agent signals as training features. The lag is inherent — you can't use today's signal to predict today's demand, because you don't know today's signal at prediction time.

### Fix: Dual-Path Integration — Fast Path (Current-Day Signals) + Slow Path (Training Features)

Don't put all signals through the training feature path. Split:

**Slow Path (training features, lag-7):**
- Historical agent signals that the base model can learn patterns from
- "When seller_confidence=0.85 on week X, how does demand relate on week X+1?"
- Captures learned, stable relationships

**Fast Path (current-day adjustment):**
- Today's agent signals that haven't been learned yet
- Applied as an additive correction to today's forecast, using a simple rule-based or regression model
- NOT a multiplier — a bounded additive delta with explicit decay

```
final_t = base_forecast_t + fast_path_adjustment_t
```

**Fast path adjustment design:**

```python
def fast_path_adjustment(today_signals, base_forecast) -> float:
    """
    Bounded additive adjustment for same-day agent signals.
    Learns simple regression weights per signal type, updated online.
    """
    # Each signal type has a learned per-unit effect (updated daily via EWMA)
    adjustment = sum(
        signal_type_effect[s.type] * s.value
        for s in today_signals
    )
    # Bounds: never more than 30% of base forecast
    return np.clip(adjustment, -0.3 * base_forecast, 0.3 * base_forecast)
```

The `signal_type_effect` values are learned from the slow-path model:
```python
# After weekly retraining, extract the model's learned weight for each signal type:
# signal_type_effect[flood_severity] = model.feature_importance()["flood_severity"]
# This bridges the slow and fast paths: the fast path uses today's signal
# weighted by what the model LEARNED about that signal type's historical effect.
```

**Critical safety constraint:** The fast path must be additive (not multiplicative) and bounded. The bound exists because the fast path has NOT been validated — it's using today's signal with yesterday's learned weight, which may be wrong.

### Stress Test for the Fix

Flood scenario with dual-path:
```
Mon: flood_severity=0.65 detected
     base_forecast for Mon-Fri = 1,200 (no flood signal learned yet)
     fast_path: flood_severity_effect * 0.65 = -300 * 0.65 = -195
     final_forecast_Mon: 1,200 - 195 = 1,005  ← USEFUL
Tue: base_forecast for Tue-Fri = 1,200
     fast_path: same adjustment = -195
     final_forecast_Tue: 1,005
Mon next week (slow path now has flood_severity as a feature):
     flood severity was in training data! Slow path predicts 980 directly.
     fast_path_adjustment = 0 (no new signals)
     final: 980  ← matches reality better
```

The fast path bridges the 7-day gap. The slow path takes over once the model learns the pattern.

**Acceptable?** Yes — the fast path is a temporary crutch, not a permanent modification. As soon as the slow path incorporates the signal (next training cycle), the fast path contribution naturally goes to zero because the base model accounts for it.

---

## Failure Mode 7: Cold Start for Agent Signals

### Assumed Benefit
> "Agent signals provide early features for new nodes."

### Contradiction

A new node has:
- No transaction history → base model predicts from static features (node_type, district)
- No agent signals → no signal features to use
- The agent hasn't interacted with this node yet → no signal data

The architecture says "agent signals help cold start" but **agent signals don't exist for new nodes either.** This is circular — the node needs agent signals to get good forecasts, but the agent doesn't engage with the node until it has activity.

### Verdict: ❌ Not handled

Cold start is NOT improved by this architecture for truly new nodes (no seller engagement). It only helps for nodes that have been active long enough to generate agent signals.

### Fix: Knowledge Graph Transfer + Proxy Node Matching

**Fix 1: Cold-start signal estimation from similar nodes.**

```python
def estimate_cold_start_signals(new_node_id, kg_client, k=5):
    """
    Find k most similar nodes in the same district with same node_type.
    Use their historical agent signal distribution as priors.
    """
    similar_nodes = kg_client.query("""
        MATCH (n:SellerNode {district: $district, node_type: $node_type})
        WHERE n.id <> $new_node_id
        RETURN n.id
        LIMIT $k
    """)
    # Average their signal histories
    proxy_signals = aggregate_signals(similar_nodes)
    return proxy_signals
```

**Fix 2: LightFM RecSys as cold-start signal source.**

The RecSys model gives affinity scores for ALL (node, product) pairs, even for new nodes (via feature-based predictions). Use `recsys_affinity_score` as a **proxy agent signal**:

```python
features["agent_confidence_proxy"] = recsys_affinity_score(new_node, product)
```

This is not a real agent signal, but it's better than nothing. The base model learns: "for new nodes, recsys affinity is the best proxy for what an agent might say."

**Fix 3: Exponentially ramp agent signals as real data accumulates.**

```python
def blend_cold_start_signals(proxy_signal, real_signal, days_active):
    weight = min(1.0, days_active / 30)  # full transition at 30 days
    return weight * real_signal + (1 - weight) * proxy_signal
```

### Stress Test for the Fix

- Without fix: New node gets forecast from static features only → high uncertainty until transactions accumulate (30-90 days)
- With fix: RecSys affinity provides proxy signal immediately → forecast improved from day 1 → real agent signals start within days → full transition by day 30

**Edge case:** What if the new node is genuinely different from all existing nodes (e.g., new node_type that didn't exist before)? The proxy signals from similar nodes may be misleading. The `days_active` ramp limits this: after 30 days of real data, the proxy weight goes to zero regardless.

---

## Failure Mode 8: Synthesizer Becomes De Facto Forecast

### Assumed Benefit
> "The Synthesizer never changes the numerical forecast. It only explains."

### Contradiction

Human decision-makers are susceptible to **anchoring bias**. Even though the Synthesizer doesn't change the forecast, its reasoning trace can override the forecast in practice.

Scenario:
```
Dashboard shows:
  - Base forecast: 1,247 units
  - Synthesizer explanation:
    "Base model doesn't account for the 5 new restaurants opening next week.
     Local agent reports demand increase. Expected impact: +300 units."

User reads this and thinks: "The system says 1,247 but the reasoning says 1,547.
The reasoning makes sense. Let me submit an override request for 1,500."
```

**The Synthesizer's explanation becomes the de facto forecast** because humans trust narratives over numbers. The multiplier is reintroduced through the HITL escalation channel.

### Verdict: ⚠️ Partial

The architecture prevents this architecturally (Synthesizer doesn't touch the forecast), but it doesn't prevent **behavioral re-introduction** through the HITL channel.

### Fix: HITL Hard Limits + Counterfactual Explanation + Controlled Narrative

**Fix 1: HITL adjustments must be additive and bounded.**

When a human overrides via HITL:
```python
hitl_max = 0.2  # max 20% adjustment
final = base_forecast * (1 + min(hitl_max, max(-hitl_max, human_adjustment_pct)))
```

This prevents the Synthesizer's narrative from translating into unbounded human adjustments.

**Fix 2: Synthesizer must explicitly separate "known" from "speculative."**

```json
{
  "forecast_p50": 1247,
  "attribution": {
    "base_trend": 1100,
    "calendar": 200,
    "agent_signals": -53,
    "total": 1247
  },
  "known_effects": {
      "eid_proximity": "+200 (95% confidence, 5 years of historical data)"
  },
  "speculative_effects": {
      "new_restaurants": "Unquantified. No historical data. Monitor actual demand."
  }
}
```

If the Synthesizer says "unquantified — no historical data," the human can't anchor on a specific number. This breaks the narrative-to-override pipeline.

**Fix 3: Track HITL override rate per human.**

```python
if human.override_rate > 0.3:  # more than 30% of forecasts overridden
    human.requires_approval = True  # second approver needed
    alert("Overrides correlate with Synthesizer's speculative effects")
```

### Stress Test for the Fix

- Without fix: Synthesizer's confident narrative leads to 1,500-unit manual override → multiplier reintroduced → double echo, model collapse
- With fix: Synthesizer can't give specific numbers for speculative effects → no anchoring → overrides stay within 20% bound → model protected

**Acceptable?** Yes, but it requires discipline in prompt engineering. The Synthesizer must be trained to never give speculative numerical estimates. This is a prompt-level constraint, not an architectural one — which means it's fragile. **Consider adding an automated check**: after the Synthesizer outputs an explanation, scan for numerical estimates not in the SHAP attribution and reject/hard-edit the output.

---

## Failure Mode 9: Endogeneity / Self-Fulfilling Forecasts

### Assumed Benefit
> "The base model trains on historical data + agent signals. It doesn't know its own forecast affected the data."

### Contradiction

If the forecast influences seller behavior, and seller behavior influences demand, the system creates a **feedback loop**:

```
Forecast: "Demand will be 1,247 units"
       ↓
Seller sees: "System predicts 1,247. Let me order 1,300 to be safe."
       ↓
Seller orders 1,300
       ↓
Inventory shows 1,300 units were ordered
       ↓
Next training cycle: "When forecast was 1,247, orders were 1,300"
       ↓
Model learns: "forecast_1,247 → orders_1,300 → actual demand is 1,300"
       ↓
Next forecast: "Based on historical relationship, demand at this level → 1,350"
       ↓
Seller sees: "System predicts 1,350. Let me order 1,400 to be safe."
       ↓
...infinite escalation
```

This is **Goodhart's Law applied to forecasting**: once a forecast becomes an input to the behavior it's predicting, the relationship breaks down. The forecast inflates demand simply by being published.

### Verdict: ❌ Not handled

The architecture doesn't account for this at all. Agent signals are treated as exogenous, but they're partially endogenous — the forecast affects the agents.

### Fix: Instrumental Variable Approach + Causal Graph

**Fix 1: Use forecast as a control variable in the causal graph.**

The causal relationship is:
```
weather → demand
season → demand
forecast → seller_behavior → orders_observed
```

The model should predict `demand | do(forecast = some_counterfactual)`, not `demand | forecast = 1,247`. This requires understanding the causal structure.

**Practical approach:** Include the previous forecast as a feature, which lets the model learn the "forecast-inflation" effect:

```python
features["lagged_forecast"] = previous_forecast[t-1]

# Model learns:
# "When lagged_forecast was 1,247, orders tend to be 1,300 → control for it"
# "Actual demand (ghost-recovered) is ~980, 300 units are forecast-driven"
```

But this only works if you have ghost-demand recovery that can distinguish real demand from forecast-inflated orders. Without that, the model sees inflated orders as real demand and perpetuates the loop.

**Fix 2: Counterfactual forecasting.**

Maintain two simultaneous predictions:
1. `forecast_published`: what we show to sellers (includes forecast effects)
2. `forecast_true`: what demand would be WITHOUT forecast effects

```python
# Stage 1: Predict true demand (using only exogenous features)
forecast_true = model.predict(X_exogenous_only)

# Stage 2: Predict published forecast (exogenous + endogenous feedback)
#
# Published forecast = true demand + seller_inflation_effect
# Seller_inflation_effect = f(lagged_forecast, seller_sentiment)
forecast_published = forecast_true + inflation_correction_model.predict(
    X_exogenous + lagged_forecast_vector
)

# Show sellers: forecast_published
# Use internally: forecast_true (for inventory decisions)
```

This is the **decoupled forecasting** approach: show sellers the inflated number (which they expect), but use the de-biased number for actual inventory decisions.

**Fix 3: Policy constraint on published forecasts.**

Cap the forecast shown to sellers at `min(forecast_raw, 1.15 × last_4wk_avg)`. This prevents the infinite escalation loop. Sellers can still order more if they want, but the system doesn't drive inflation by publishing growing numbers.

### Stress Test for the Fix

- Without fix: Forecast inflates demand through seller behavior → infinite escalation → model learns its own inflation → retrain reinforces the bias → double echo (different mechanism but same outcome)
- With fix: Causal decoupling allows `forecast_true` to stay grounded while `forecast_published` matches seller expectations → no infinite escalation

**Acceptable?** Yes, but it's complex. The simplest immediate fix is the policy constraint (Fix 3) — cap published forecasts to prevent runaway inflation. The causal approach (Fix 1+2) is the long-term solution.

---

## Failure Mode 10: Residual Correction Model Leakage

### Assumed Benefit
> "Layer 2 residual correction predicts log(actual_base_model / actual_demand). Subtracted during inference to unbias the forecast."

### Contradiction

The residual correction model (Layer 2) is supposed to catch systematic bias. But what does it actually learn?

```python
# Training target:
y_residual = log(actual_demand / base_model_prediction)

# If base_model_prediction is consistently 10% low when seller_confidence=0.85:
# Residual model learns: "seller_confidence=0.85 → correction = +0.095 (10%)"
# This is a "multiplier" in all but name!
```

**This re-introduces the multiplier through the side door.** The residual correction model learns the exact same pattern that the multiplier architecture encoded explicitly: "when agent says X, adjust by Y." The only difference is it's trained instead of hand-coded, which means:
1. It still double-counts (base model + residual model both capture Eid)
2. It still creates explainability gaps ("why +10% correction? the residual model decided")
3. It still enables double echo if the residual model's output leaks into training targets

### Verdict: ❌ Not handled

The residual correction model is the multiplier in machine learning form.

### Fix: Layer 2 Must Be Purely Statistical, Not Feature-Driven

The residual correction should NOT use any features that the base model already uses. It should be a **simple statistical correction** based on holdout validation error, not a learned model:

```python
# CORRECT: Simple holdout-based bias correction
def residual_correction(node_id, product_id, base_forecast, holdout_errors):
    """
    Statistical (not learned) correction: just apply historical bias from holdout.
    """
    # Bias per (node_type, product_category) from holdout set
    bias = holdout_errors.get_bias(node_type=node_id.type,
                                    product_category=product.category)
    # Simple additive correction
    return base_forecast + bias.mean

# WRONG (re-introduces multiplier):
def residual_correction_feature_driven(node_id, product_id, base_forecast, features):
    residual_model = LightGBM()  # trained on residuals → learns agent signal weights
    return base_forecast + residual_model.predict(features)  # BACKDOOR MULTIPLIER
```

**If you really need a feature-driven correction,** use a linear model with strict regularization (L1 to zero out most features):

```python
from sklearn.linear_model import HuberRegressor

residual_model = HuberRegressor(alpha=0.1, max_iter=1000)
residual_model.fit(X_residual, y_residual)

# Only non-zero coefficients survive L1 regularization
active_features = np.sum(np.abs(residual_model.coef_) > 1e-6)
assert active_features <= 3  # at most 3 features can contribute

# This prevents the residual model from learning complex agent-signal interactions
```

### Stress Test for the Fix

- Without fix: Residual correction model learns "seller_confidence=0.85 → +10%" = implicit multiplier → all the same problems as the original architecture
- With fix: Residual correction is statistical only (holdout bias correction) or linear + heavily regularized → correction is bounded, interpretable, and can't learn complex patterns

**Acceptable?** Yes — with the constraint that the residual model contributes at most 3% correction (since the base model should be doing the heavy lifting). If the residual correction exceeds 3%, it's a sign the base model architecture is wrong, not a sign to turn up the residual model.

---

## Failure Mode 11: Bengali Language NER Quality

### Assumed Benefit
> "The Ingestion Agent extracts structured signals from Bengali and English text. The base model learns from the extracted signals."

### Contradiction

The quality of extracted signals depends entirely on NER quality. Bengali is a low-resource language for NER. Specific challenges:

1. **Code-switching**: Bengali sellers mix Bengali and English ("rice-এর দাম বাড়ছে" — "rice's price is increasing")
2. **Bilingual entity extraction**: "প্রতি kg ৫০ taka" — mix of Bengali, numerals, English words
3. **Dialect variation**: Sylheti, Chittagonian, Noakhailla — significantly different from Standard Bengali
4. **Phonetic spelling**: Users type Bengali using English keyboard (Banglish) — "rice ar dam barche" — no standard orthography
5. **Ambiguous quantities**: "অনেক বেশি" (many/much) vs "৫০০ কেজি" (500 kg) — vague vs precise

If NER quality is 70% F1 (optimistic for Bengali), then 30% of signals are wrong. The base model learns from garbage.

```
NER output (70% accuracy):
- "demand is high" → confidence=0.7 (correct)
- "no stock" → stockout_risk=0.8 (correct)
- "price is good" → confidence=0.6 (correct)
- "demand low" → confidence=0.7 (WRONG: should be 0.2)
- "need rice" → product=wheat (WRONG: should be rice)

Base model receives: 3 good signals + 2 bad signals = 60% signal accuracy
Model learns: "agent signals have 0.6 reliability → low weight → IGNORE agents"
```

**If agent signals are noisy enough, the base model learns to ignore them entirely.** This makes the whole agent pipeline useless.

### Verdict: ⚠️ Partial

The architecture doesn't address NER quality. It assumes agent signals are clean.

### Fix: Signal Quality Metric + Multi-Stage Confidence + Human-in-Loop Validation

**Fix 1: Per-signal confidence from the NER pipeline itself.**

Every signal should carry a `ner_confidence` score that reflects the NER system's certainty:

```json
{
  "signal_type": "seller_confidence",
  "value": 0.85,
  "ner_confidence": 0.45,
  "rationale": "Extracted from: 'damage barche' (Banglish: 'demand increasing'). Low confidence due to Banglish input."
}
```

Then: `effective_signal_value = signal_value × ner_confidence`

**Fix 2: Confusion-matrix-based debiasing.**

Track NER accuracy over time (validate against human-reviewed samples):

```python
class NERCalibrator:
    def __init__(self):
        # P(signal_correct | ner_confidence_bin)
        self.calibration_map = defaultdict(lambda: 0.5)

    def update(self, ner_confidence, was_correct):
        bin = round(ner_confidence * 10) / 10
        self.calibration_map[bin] = EWMA(self.calibration_map[bin], was_correct)

    def calibrate(self, signal_value, ner_confidence):
        return signal_value * self.calibration_map[round(ner_confidence * 10) / 10]
```

**Fix 3: Human review loop for low-confidence signals.**

When `ner_confidence < 0.5`:
- Signal goes to a human reviewer queue
- Human corrects or confirms the extracted entities
- Corrected signal enters the feature pipeline with higher confidence
- Human corrections become training data for the NER model

### Stress Test for the Fix

- Without fix: 30% NER error rate → base model learns to ignore agents → $agent_investment = $0 return
- With fix: NER confidence calibrates signal weights → noisy signals auto-dampen → base model sees weighted signals → still learns something from the 70% that are correct

**Acceptable?** Yes — with NER confidence calibration, noisy signals become "low-weight" rather than "wrong-weight." The base model can still extract value from the subset of high-confidence signals.

---

## Failure Mode 12: Computational Cost at Scale

### Assumed Benefit
> "The architecture fits on a single VPS (Oracle Cloud ARM, 4-8 cores)."

### Contradiction

Consider the daily Synthesizer workload:

```
495 upazilas × 100 products = 49,500 (node, product) pairs per day

If each Synthesizer call costs:
- LLM API: $0.0001 per call (Groq free tier, ~1K tokens)
- Latency: 2 seconds per call

Cost per day: 49,500 × $0.0001 = $4.95/day → $150/month
Time per day: 49,500 × 2s = 99,000s = 27.5 hours

→ Impossible to run daily on a single VPS
→ API cost exceeds budget
```

Even with batching (10 forecasts per call): $15/month, 2.75 hours. Still significant.

Now add:
- Local agent: runs on-demand, say 100 requests/day × $0.01/request = $1/day
- Central agent: runs every 4 hours × 6 calls/day × $0.02/call = $0.12/day
- KG agent: runs daily, $0.01/day
- Residual correction model: runs weekly, negligible (it's LightGBM, not LLM)

**Total LLM cost: ~$5-6/day → $150-180/month**

For a Bangladesh FMCG startup on a free VPS, this is prohibitive.

### Verdict: ⚠️ Partial

The architecture works on a technical level but may be economically infeasible at full scale.

### Fix: Tiered Synthesis + Selective Escalation + Local Small Models

**Fix 1: Tiered synthesis — only explain the exceptions.**

Don't explain every (node, product) pair every day. Only run the Synthesizer when:

```python
def should_synthesize(node_id, product_id, forecast, signals):
    """Returns True only when synthesis adds value."""
    if forecast.uncertainty > HIGH:  # High uncertainty → explain why
        return True
    if len(signals) > 0:  # Active signals → need to explain their impact
        return True
    if abs(forecast.change_vs_last_week) > 0.2:  # Big change → explain
        return True
    if forecast.p90 - forecast.p10 > 0.5 * forecast.p50:  # Wide interval
        return True
    return False  # Stable forecast, no signals → no explanation needed
```

At steady state, most forecasts are stable. Expect ~10-20% of (node, product) pairs to trigger synthesis. That's 5,000-10,000 calls/day → $0.50-1.00/day.

**Fix 2: Use a small local model for low-priority synthesis.**

For the 80% of cases where synthesis is useful but not critical:
- Use a 1B-3B parameter model running locally on CPU (e.g., Phi-3-mini, Qwen2.5-1.5B)
- Only use GPT-4-class models for high-stakes cases (HITL escalation, conflict detection)

This drops LLM cost to near-zero for routine explanations.

**Fix 3: Pre-compute explanation templates.**

For common patterns, don't call the LLM at all:

```python
TEMPLATES = {
    "eid_proximity": "Eid-ul-Fitr is {days} days away. Historical lift: {lift}%.",
    "ramadan": "Ramadan week {week}. Demand pattern: {pattern}.",
    "flood": "Flood alert in {district}. Historical impact: {impact_pct}% drop.",
    "seller_high_confidence": "Seller reports high demand. Historical reliability: {corr}.",
    "stable": "Forecast is stable. No significant changes or signals."
}
```

If the input matches a template pattern, use the template. Only go to LLM for novel combinations.

### Stress Test for the Fix

- Without fix: $150/month API cost, 27+ hours/day compute → system collapses on budget constraints
- With fix: $15-30/month API cost, 2-3 hours/day compute → feasible on VPS

**Acceptable?** Yes — the tiered approach drops costs by 80% while losing only the marginal value of explaining already-stable forecasts.

---

## Failure Mode 13: Agent Signal Censorship / Strategic Manipulation

### Assumed Benefit
> "Agent signals are honest observations about ground truth."

### Contradiction

Sellers have strategic incentives. A seller who wants more inventory can inflate demand signals. A seller who wants to reduce competition can suppress signals about competitors' stock.

**Concrete scenario:**
- Seller A wants 500 extra units of rice
- Seller A reports: confidence=0.95, demand_increase=1.5×, rationale="market is hot, neighbors are selling out"
- Base model sees signal, learned weight says +200 units
- Seller A gets 200 extra units
- But actual demand increase was 1.1× (modest). Seller A inflated.

Over time, sellers learn: "report high confidence → get more inventory." The agent signal system becomes a **strategic manipulation channel**, not an information channel.

### Verdict: ❌ Not handled

The architecture has guardrails (outlier cap, macro collision), but these are technical checks, not game-theoretic ones. They don't prevent strategic manipulation within the allowed range.

### Fix: Mechanism Design — Truthful Reporting as Dominant Strategy

This requires thinking like a game theorist, not an ML engineer.

**Fix 1: Scoring rule — penalize over-optimism.**

When actual demand is observed, compare against the seller's signal:

```python
def score_seller_signal(seller_id, signal, actual_demand):
    """
    Quadratic scoring rule: penalize deviation from actual.
    Sellers maximize score by reporting their true belief.
    """
    error = (signal.value - actual_demand)**2
    score = -error  # higher is better
    # Score is used to weight future signals from this seller
    seller.signal_reliability = EWMA(seller.signal_reliability, score)
    return score
```

Key insight: if sellers know their signals are scored against actuals, and their influence depends on their score, they have an incentive to report truthfully.

**Fix 2: Stochastic signal incorporation.**

Make the model's response to signals probabilistic:

```python
# Instead of: final = base + effect(signal)
# Use: final = base + random_choice([
#     (0.5, effect(signal)),           # 50% chance: use signal
#     (0.3, effect(signal) * 0.5),     # 30% chance: half-weight
#     (0.2, 0)                         # 20% chance: ignore
# ])

# Sellers can't predict whether their signal will be used at full weight.
# This reduces the incentive to manipulate, because manipulation isn't reliably rewarded.
```

**Fix 3: Cross-validation across sellers.**

```python
# If 3 sellers serve the same node and 2 report stable demand, 1 reports high demand:
# → the outlier is likely strategic manipulation
# → apply reduced weight to the outlier's signals
```

### Stress Test for the Fix

- Without fix: Strategic manipulation is a dominant strategy → signal quality degrades → base model learns to ignore signals → system collapse
- With fix: Scoring rule makes truth-telling the dominant strategy → signals stay informative → model keeps learning → system stable

**Acceptable?** Yes — mechanism design is the correct approach here. Technical guardrails (outlier caps) are necessary but not sufficient. You need game-theoretic incentives.

---

## Summary

| # | Failure Mode | Verdict | Key Fix |
|---|-------------|---------|---------|
| 1 | Black swan / unprecedented events | ❌ Not handled | Event type as categorical feature + uncertainty fallback |
| 2 | Feature space explosion | ❌ Not handled | Hierarchical aggregation + top-k selection |
| 3 | Synthesizer hallucination / narrative bias | ⚠️ Partial | SHAP-grounded attribution + confidence calibration + hallucination guard |
| 4 | Temporal drift in signal reliability | ⚠️ Partial | Online per-source reliability tracker with adaptive weighting |
| 5 | Structural regime change | ❌ Not handled | Changepoint detection + adaptive training window |
| 6 | Temporal lag in agent integration (7-day) | ❌ Not handled | Dual-path: fast (same-day bounded additive) + slow (training feature) |
| 7 | Cold start for agent signals | ❌ Not handled | Knowledge graph transfer + RecSys proxy signals |
| 8 | Synthesizer becomes de facto forecast | ⚠️ Partial | HITL hard limits + explicit known-vs-speculative separation |
| 9 | Endogeneity / self-fulfilling forecasts | ❌ Not handled | Causal decoupling + policy constraint on published forecasts |
| 10 | Residual correction model re-introduces multiplier | ❌ Not handled | Statistical-only correction (not feature-driven) or linear + L1 |
| 11 | Bengali NER quality | ⚠️ Partial | NER confidence calibration + human review loop |
| 12 | Computational cost at scale | ⚠️ Partial | Tiered synthesis + local small models + templates |
| 13 | Strategic manipulation by sellers | ❌ Not handled | Scoring rule mechanism design + stochastic incorporation |

### Which Architecture-Killing Failure Modes Exist?

A failure mode is "architecture-killing" if it can't be fixed within the architecture's constraints. All 13 have concrete fixes, but some are harder than others:

1. **Endogeneity (self-fulfilling forecasts)** — Requires causal modeling, which is a fundamental shift. **Hardest fix.**
2. **Temporal lag (7-day gap)** — Requires dual-path (fast + slow), which adds complexity but is feasible. **Moderate fix.**
3. **Strategic manipulation** — Requires mechanism design, which the ML team may not have expertise in. **Hard but offloaded fix.**
4. **Black swan** — Requires fallback regime that admits ignorance. **Simple fix but changes the system's behavior fundamentally (it says "I don't know" instead of guessing).**

### The Architecture Survives

The Separation of Concerns architecture survives the stress test. None of the 13 failure modes are architecture-killing. Every failure mode has a concrete fix that preserves the core principle: **agents operate in the evidence domain, the base model operates in the numerical domain, and they communicate through structured features.**

However, 7 of 13 modes require significant additional design work. The architecture as described in v2 is incomplete without these fixes.
