"""v3 Architecture Dry-Run Simulation

Tests all core algorithms from the v3 design against edge cases.
No external databases required — everything is in-memory numpy/pandas.

Tests:
  1. Censored demand EM imputation
  2. Agent signal pipeline (bias, outliers, aggregation)
  3. EventHistory reference effect computation
  4. LLM scale factor bounds (edge cases)
  5. Feature row assembly (warm/cool/cold/frozen)
  6. Cold-start simulation via similarity
  7. Feedback loop (accuracy, signal bias, velocity)
  8. SHAP decomposition verification
  9. Feature leakage temporal guard
 10. Batch forecast generation over 49,500 targets
"""

import math
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

rng = np.random.default_rng(42)

PASS = 0
FAIL = 0
TOTAL = 0

def check(name: str, condition: bool, detail: str = ""):
    global PASS, FAIL, TOTAL
    TOTAL += 1
    if condition:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name}  -- {detail}")


# ═══════════════════════════════════════════════════════════════
# TEST 1: Censored Demand EM Imputation
# ═══════════════════════════════════════════════════════════════

print("\n" + "=" * 60)
print("TEST 1: Censored Demand EM Imputation")
print("=" * 60)

def em_impute(observed: np.ndarray, censored: np.ndarray, censoring_point: float,
              max_iter: int = 50, tol: float = 1e-4) -> tuple[np.ndarray, float, float]:
    """EM algorithm for right-censored log-normal demand."""
    # Initial estimates from uncensored data
    uncensored = observed[~censored]
    if len(uncensored) == 0:
        return observed, 1.0, 1.0
    mu = np.log(uncensored[uncensored > 0]).mean() if len(uncensored) > 0 else 1.0
    sigma = np.log(uncensored[uncensored > 0]).std() if len(uncensored) > 1 else 1.0
    sigma = max(sigma, 0.1)

    corrected = observed.copy()
    for iteration in range(max_iter):
        mu_old, sigma_old = mu, sigma
        # E-step: impute censored observations
        for i in range(len(observed)):
            if censored[i]:
                log_c = np.log(max(censoring_point, 1.0))
                z = (log_c - mu) / sigma
                # E[log(Y) | Y > c] = mu + sigma * phi(z) / (1 - Phi(z))
                if z < -10:
                    corrected[i] = np.exp(log_c) * 1.1  # far below mean, just above censor point
                elif z > 10:
                    corrected[i] = observed[i]  # very high censor point, not really censored
                else:
                    phi_z = np.exp(-0.5 * z**2) / np.sqrt(2 * np.pi)
                    Phi_z = 0.5 * (1 + math.erf(z / math.sqrt(2)))
                    denom = 1.0 - Phi_z
                    if denom < 1e-10:
                        denom = 1e-10
                    e_log_y = mu + sigma * phi_z / denom
                    corrected[i] = np.exp(min(e_log_y, 50.0))  # cap extreme imputations
        # M-step: re-estimate mu, sigma
        log_vals = np.log(corrected[corrected > 0])
        if len(log_vals) == 0:
            break
        mu = log_vals.mean()
        sigma = max(log_vals.std(), 0.1)
        if abs(mu - mu_old) < tol and abs(sigma - sigma_old) < tol:
            break

    return corrected, mu, sigma

# Case 1a: Normal demand, no censoring
true_demand = rng.lognormal(mean=4.5, sigma=0.4, size=100)
observed = true_demand.copy()
censored = np.zeros(100, dtype=bool)
corrected, mu, sigma = em_impute(observed, censored, 0)
check("No censoring → corrected ≈ observed",
      np.corrcoef(observed, corrected)[0, 1] > 0.99)

# Case 1b: Heavy censoring (stockout at 50th percentile)
censor_point = np.percentile(true_demand, 50)
observed_heavy = np.minimum(true_demand, censor_point)
censored_heavy = (true_demand >= 0.98 * censor_point)
corrected_heavy, mu2, sigma2 = em_impute(observed_heavy, censored_heavy, censor_point)
check("50% censoring → corrected mean closer to true than observed mean",
      abs(corrected_heavy.mean() - true_demand.mean()) < abs(observed_heavy.mean() - true_demand.mean()))

# Case 1c: Extreme censoring (stockout at 20th percentile)
censor_low = np.percentile(true_demand, 20)
observed_ext = np.minimum(true_demand, censor_low)
censored_ext = (true_demand >= 0.98 * censor_low)
corrected_ext, mu3, sigma3 = em_impute(observed_ext, censored_ext, censor_low)
check("80% censoring → EM still recovers (within 2x of true mean)",
      corrected_ext.mean() < true_demand.mean() * 2)

# Case 1d: All observations censored (complete stockout)
observed_all = np.full(100, censor_point)
censored_all = np.ones(100, dtype=bool)
corrected_all, mu4, sigma4 = em_impute(observed_all, censored_all, censor_point)
check("100% censored → returns fallback (no crash)",
      True)  # No crash is the test

# Case 1e: Zero demand observations
observed_zero = np.array([0.0] * 50 + list(true_demand[50:]))
censored_zero = np.array([True] * 50 + [False] * 50)
try:
    corrected_zero, mu5, sigma5 = em_impute(observed_zero, censored_zero, censor_point)
    check("Zero censored observations → handles log(0) gracefully",
          not np.isnan(corrected_zero).any() and not np.isinf(corrected_zero).any())
except Exception as e:
    check("Zero censored observations → handles log(0) gracefully", False, str(e))


# ═══════════════════════════════════════════════════════════════
# TEST 2: Agent Signal Pipeline
# ═══════════════════════════════════════════════════════════════

print("\n" + "=" * 60)
print("TEST 2: Agent Signal Pipeline")
print("=" * 60)

@dataclass
class Reseller:
    id: str
    signal_bias: float = 0.0

@dataclass
class Signal:
    reseller: Reseller
    requested_qty: float
    surplus_qty: float
    current_stock: float
    sales_rate_per_day: float
    confidence: str  # high, medium, low

CONF_MAP = {"high": 1.0, "medium": 0.7, "low": 0.4}

def bias_correct_request(raw_qty: float, bias: float) -> float:
    return max(0, raw_qty / (1 + bias))

def update_signal_bias(requested_qty: float, actual_needed: float, old_bias: float, beta: float = 0.2):
    if actual_needed <= 0:
        return old_bias
    log_ratio = min(max(math.log(requested_qty / actual_needed), -1.0), 1.0)
    old_bias_log = math.log(1 + max(old_bias, -0.5))
    new_bias_log = beta * log_ratio + (1 - beta) * old_bias_log
    return math.exp(new_bias_log) - 1

def aggregate_agent_features(signals: list[Signal], n_total_resellers: int,
                              historical_baseline: float = 1000.0,
                              forecast_p50: float = 5000.0) -> dict[str, Any]:
    """Full agent feature aggregation pipeline (§5.5)."""
    if len(signals) == 0:
        return {k: 0.0 for k in [
            "participation_rate", "n_signals", "requested_qty_total",
            "requested_qty_mean", "requested_qty_cv", "surplus_qty_total",
            "surplus_reporters", "mean_days_of_cover", "fraction_below_3day",
            "fraction_stockout", "mean_confidence",
            "surge_ratio", "surge_coherence"
        ]}

    corrected_qty = [bias_correct_request(s.requested_qty, s.reseller.signal_bias) for s in signals]
    days_of_cover = [s.current_stock / max(s.sales_rate_per_day, 0.01) for s in signals]

    # Outlier exclusion (3×IQR)
    q1, q3 = np.percentile(corrected_qty, [25, 75])
    iqr = q3 - q1
    lower = q1 - 3.0 * iqr
    upper = q3 + 3.0 * iqr
    median_share = forecast_p50 / n_total_resellers
    abs_upper = 4.0 * median_share

    filtered = []
    for i, q in enumerate(corrected_qty):
        if lower <= q <= upper and q <= abs_upper:
            filtered.append((signals[i], q, days_of_cover[i]))

    n_filtered = len(filtered)
    if n_filtered == 0:
        return {k: 0.0 for k in [
            "participation_rate", "n_signals", "requested_qty_total",
            "requested_qty_mean", "requested_qty_cv", "surplus_qty_total",
            "surplus_reporters", "mean_days_of_cover", "fraction_below_3day",
            "fraction_stockout", "mean_confidence",
            "surge_ratio", "surge_coherence"
        ]}

    filt_signals = [f[0] for f in filtered]
    filt_qtys = np.array([f[1] for f in filtered])
    filt_days = np.array([f[2] for f in filtered])

    total_corrected = filt_qtys.sum()
    participation = n_filtered / n_total_resellers
    extrapolated = total_corrected / max(participation, 0.01)
    surge_ratio = extrapolated / max(historical_baseline, 1.0)

    cv = float(filt_qtys.std() / max(filt_qtys.mean(), 1.0))
    coherence = 1.0 - min(cv, 1.0)
    mean_conf = float(np.mean([CONF_MAP[s.confidence] for s in filt_signals]))
    frac_below_3 = float(np.mean(filt_days < 3))
    frac_stockout = float(np.mean(filt_days < 0.5))

    return {
        "participation_rate": round(participation, 4),
        "n_signals": n_filtered,
        "requested_qty_total": round(extrapolated, 1),
        "requested_qty_mean": round(float(filt_qtys.mean()), 1),
        "requested_qty_cv": round(cv, 3),
        "surplus_qty_total": round(sum(s.surplus_qty for s in filt_signals), 1),
        "surplus_reporters": sum(1 for s in filt_signals if s.surplus_qty > 0),
        "mean_days_of_cover": round(float(filt_days.mean()), 2),
        "fraction_below_3day": round(frac_below_3, 3),
        "fraction_stockout": round(frac_stockout, 3),
        "mean_confidence": round(mean_conf, 3),
        "surge_ratio": round(surge_ratio, 3),
        "surge_coherence": round(coherence, 3),
    }

# Case 2a: Normal agent signals
resellers = [Reseller(id=f"R{i:03d}", signal_bias=0) for i in range(30)]
normal_signals = [
    Signal(r, requested_qty=float(rng.uniform(80, 150)), surplus_qty=0.0,
           current_stock=float(rng.uniform(2, 10)), sales_rate_per_day=float(rng.uniform(2, 5)),
           confidence=rng.choice(["high", "high", "medium", "medium", "low"]))
    for r in resellers[:20]
]
feat = aggregate_agent_features(normal_signals, 30, historical_baseline=3000)
check("Normal signals → participation ~0.67",
      abs(feat["participation_rate"] - 20/30) < 0.01)
check("Normal signals → surge_ratio is reasonable",
      0.5 < feat["surge_ratio"] < 3.0)
check("Normal signals → mean_days_of_cover is positive",
      feat["mean_days_of_cover"] > 0)

# Case 2b: One outlier inflated request
inflated_signals = normal_signals.copy()
inflated_reseller = Reseller(id="R_SPIKE", signal_bias=0.0)
inflated_signals.append(
    Signal(inflated_reseller, requested_qty=10000.0, surplus_qty=0,
           current_stock=100, sales_rate_per_day=1, confidence="high"))
feat_inflated = aggregate_agent_features(inflated_signals, 30, historical_baseline=3000)
check("One outlier → excluded by IQR filter",
      abs(feat_inflated["requested_qty_total"] - feat["requested_qty_total"]) < 50)
check("One outlier → n_signals same as original",
      feat_inflated["n_signals"] == feat["n_signals"])

# Case 2c: All stockouts (all days_of_cover < 0.5)
stockout_signals = [
    Signal(r, requested_qty=150.0, surplus_qty=0.0,
           current_stock=0.0, sales_rate_per_day=5.0, confidence="high")
    for r in resellers[:20]
]
feat_stockout = aggregate_agent_features(stockout_signals, 30, historical_baseline=3000)
check("All stockouts → fraction_stockout = 1.0",
      feat_stockout["fraction_stockout"] == 1.0)
check("All stockouts → fraction_below_3day = 1.0",
      feat_stockout["fraction_below_3day"] == 1.0)
check("All stockouts → mean_days_of_cover near 0",
      feat_stockout["mean_days_of_cover"] < 0.1)

# Case 2d: Low participation (2 out of 100 resellers)
low_signals = [
    Signal(resellers[0], requested_qty=100, surplus_qty=0,
           current_stock=5, sales_rate_per_day=2, confidence="medium"),
    Signal(resellers[1], requested_qty=120, surplus_qty=0,
           current_stock=3, sales_rate_per_day=2, confidence="high"),
]
feat_low = aggregate_agent_features(low_signals, 100, historical_baseline=5000)
check("Low participation (2%) → participation_rate = 0.02",
      abs(feat_low["participation_rate"] - 0.02) < 0.001)
check("Low participation → extrapolated total is large (2→100)",
      feat_low["requested_qty_total"] > 3000)

# Case 2e: Mixed patterns (surge + surplus in same upazila)
mixed_signals = [
    Signal(resellers[i], requested_qty=200.0, surplus_qty=0.0,
           current_stock=1.0, sales_rate_per_day=5.0, confidence="high")
    for i in range(15)
] + [
    Signal(resellers[15+i], requested_qty=50.0, surplus_qty=30.0,
           current_stock=15.0, sales_rate_per_day=2.0, confidence="high")
    for i in range(5)
]
feat_mixed = aggregate_agent_features(mixed_signals, 30, historical_baseline=2000)
check("Mixed signals → surplus_reporters > 0",
      feat_mixed["surplus_reporters"] > 0)
check("Mixed signals → cv is elevated (bimodal)",
      feat_mixed["requested_qty_cv"] > 0.2)

# Case 2f: Signal bias update
old_bias = 0.12
new_bias = update_signal_bias(100, 80, old_bias, beta=0.2)
check("Bias update: over-request → bias increases",
      new_bias > old_bias)
new_bias2 = update_signal_bias(80, 100, old_bias, beta=0.2)
check("Bias update: under-request → bias decreases",
      new_bias2 < old_bias)
new_bias3 = update_signal_bias(10, 1000, old_bias, beta=0.2)
check("Bias update: extreme under-request clamped (-1.0 ≤ log_ratio ≤ 1.0)",
      new_bias3 > -0.5)  # log(10/1000) = -4.6, clamped to -1.0, exp(-1*0.2+...) ≈ 0

# ═══════════════════════════════════════════════════════════════
# TEST 3: EventHistory Reference Computation
# ═══════════════════════════════════════════════════════════════

print("\n" + "=" * 60)
print("TEST 3: EventHistory Reference Computation")
print("=" * 60)

@dataclass
class HistoricalEvent:
    id: str
    start_date: str
    effects: dict
    lead_lag_profile: dict
    effect_variance: dict
    tier_modifiers: dict
    n_upazilas_observed: int
    data_quality: float

def compute_reference_effects(events: list[HistoricalEvent], category: str,
                              upazila_tier: str, current_year: int = 2025):
    if len(events) == 0:
        return {"mean_log_effect": 0.0, "std_log_effect": 1.0, "lead_lag_profile": {}, "tier_modifier": 1.0}

    # Weight by quality and recency
    weights = []
    effects = []
    for ev in events:
        year = int(ev.start_date[:4])
        years_ago = max(current_year - year, 0)
        recency = math.exp(-0.2 * years_ago)
        quality = ev.data_quality
        w = recency * quality
        weights.append(w)
        effects.append(ev.effects.get(category, 0.0))

    w_sum = sum(weights)
    if w_sum == 0:
        weights = [1.0 / len(events)] * len(events)
    else:
        weights = [w / w_sum for w in weights]

    mean_effect = sum(w * e for w, e in zip(weights, effects))
    variance = sum(w * (e - mean_effect) ** 2 for w, e in zip(weights, effects))
    std_effect = math.sqrt(variance) if variance > 0 else 0.1

    # Lead/lag profile
    all_lags = set()
    for ev in events:
        all_lags |= set(ev.lead_lag_profile.get(category, {}).keys())
    profile = {}
    for lag in all_lags:
        vals = [ev.lead_lag_profile.get(category, {}).get(lag, 0.0) for ev in events]
        profile[lag] = sum(w * v for w, v in zip(weights, vals))

    # Tier modifier
    mods = [ev.tier_modifiers.get(upazila_tier, {}).get(category, 1.0) for ev in events]
    tier_mod = sum(w * m for w, m in zip(weights, mods))

    return {"mean_log_effect": mean_effect, "std_log_effect": std_effect,
            "lead_lag_profile": profile, "tier_modifier": tier_mod}

# Case 3a: Multiple historical events for same subtype
events_heavy = [
    HistoricalEvent("HE-EID-2023", "2023-06-28",
        {"staple_grain": 0.37, "fresh_meat": 1.39},
        {"staple_grain": {"+3": 0.12, "+2": 0.21, "+1": 0.35},
         "fresh_meat": {"+3": 0.20, "+2": 0.60, "+1": 1.20}},
        {"staple_grain": 0.04, "fresh_meat": 0.18},
        {"urban": {"fresh_meat": 1.2}, "rural": {"staple_grain": 1.1}},
        487, 0.94),
    HistoricalEvent("HE-EID-2024", "2024-06-16",
        {"staple_grain": 0.41, "fresh_meat": 1.35},
        {"staple_grain": {"+3": 0.14, "+2": 0.23, "+1": 0.38},
         "fresh_meat": {"+3": 0.22, "+2": 0.58, "+1": 1.18}},
        {"staple_grain": 0.035, "fresh_meat": 0.20},
        {"urban": {"fresh_meat": 1.25}, "rural": {"staple_grain": 1.05}},
        492, 0.96),
]

ref = compute_reference_effects(events_heavy, "staple_grain", "rural")
check("Reference effects → mean in expected range 0.3-0.5",
      0.3 < ref["mean_log_effect"] < 0.5)
check("Reference effects → tier_modifier ≈ 1.08 (rural × staple_grain)",
      1.05 < ref["tier_modifier"] < 1.10)
check("Reference effects → lead_lag +2 ≈ 0.22",
      0.20 < ref["lead_lag_profile"].get("+2", 0) < 0.25)

# Case 3b: Single event
ref_single = compute_reference_effects([events_heavy[0]], "fresh_meat", "urban")
check("Single event → mean matches exactly",
      abs(ref_single["mean_log_effect"] - 1.39) < 0.001)
check("Single event → tier_modifier = 1.2 (urban × fresh_meat)",
      abs(ref_single["tier_modifier"] - 1.2) < 0.001)

# Case 3c: Empty historical events (edge case)
ref_empty = compute_reference_effects([], "staple_grain", "rural")
# THIS IS THE CRITICAL FLAW: empty returns std_log_effect = 1.0
max_effect = events_heavy[0].effects.get("staple_grain", 0.37)
# The LLM prompt computes: allowed_range = [1.0 - 1.5*std/|mean|, 1.0 + 1.5*std/|mean|]
mean_ref = ref_empty["mean_log_effect"]
std_ref = ref_empty["std_log_effect"]
lower_bound = 1.0 - 1.5 * std_ref / max(abs(mean_ref), 0.01)
upper_bound = 1.0 + 1.5 * std_ref / max(abs(mean_ref), 0.01)
check("Empty refs → mean=0, std=1 (safe for code, dangerous for LLM prompt)",
      mean_ref == 0.0 and std_ref == 1.0)
check("Empty refs → LLM bounds are [1.0 - 150, 1.0 + 150]",
      lower_bound < -100 and upper_bound > 100)

# Case 3d: Mixed quality events (one excellent, one poor)
mixed_events = [
    HistoricalEvent("HE-GOOD", "2025-01-01",
        {"staple_grain": 0.30}, {"staple_grain": {"0": 0.30}},
        {"staple_grain": 0.01}, {"urban": {"staple_grain": 1.0}},
        490, 0.98),
    HistoricalEvent("HE-BAD", "2020-01-01",
        {"staple_grain": 0.50}, {"staple_grain": {"0": 0.50}},
        {"staple_grain": 0.01}, {"urban": {"staple_grain": 1.2}},
        10, 0.40),
]
ref_mixed = compute_reference_effects(mixed_events, "staple_grain", "urban")
check("Mixed quality → weighted average closer to good event (0.30) than bad (0.50)",
      ref_mixed["mean_log_effect"] < 0.40)

# ═══════════════════════════════════════════════════════════════
# TEST 4: LLM Scale Factor Bounds (CURRENTLY FLAWED)
# ═══════════════════════════════════════════════════════════════

print("\n" + "=" * 60)
print("TEST 4: LLM Scale Factor Bounds — Edge Cases")
print("=" * 60)

def allowed_range(mean_log_effect: float, std_log_effect: float):
    """The range computation from the LLM prompt (§4.4)."""
    denom = max(abs(mean_log_effect), 0.01)
    low = 1.0 - 1.5 * std_log_effect / denom
    high = 1.0 + 1.5 * std_log_effect / denom
    return low, high

# Normal case: mean=0.37, std=0.082
l, h = allowed_range(0.37, 0.082)
check("Normal event → bounds inclusive",
      l < 1.0 < h and h - l < 1.0)

# Empty history case: mean=0.0, std=1.0
l, h = allowed_range(0.0, 1.0)
check("EMPTY REFS → bounds explode!",
      h - l > 200, f"range = [{l:.0f}, {h:.0f}] (expect ~300)")

# Large effect: mean=1.386 (fresh_meat Eid uplift)
l, h = allowed_range(1.386, 0.18)
check("Large effect → bounds narrow and centered ~1",
      h - l < 0.5 and 0.5 < l < 1.5)

# Negative effect: mean=-0.2 (demand suppression)
l, h = allowed_range(-0.2, 0.05)
check("Negative effect → bounds inclusive of 1.0",
      l < 1.0 < h)

# Very small effect: mean=0.01, std=0.01
l, h = allowed_range(0.01, 0.01)
check("Near-zero effect → bounds tight (mean ≈ std)",
      l <= 1.0 <= h and h - l < 5)

# UNBOUNDED CASE: mean=0.0001 (near zero from averaging tiny effects)
l, h = allowed_range(0.0001, 0.5)
check("Near-zero mean (0.0001) → bounds also explode",
      h - l > 100, f"range = [{l:.0f}, {h:.0f}]")

# ═══════════════════════════════════════════════════════════════
# TEST 5: Feature Row Assembly (Warm vs Cold Start)
# ═══════════════════════════════════════════════════════════════

print("\n" + "=" * 60)
print("TEST 5: Feature Row Assembly — Warm vs Cold Start")
print("=" * 60)

def build_feature_row(upazila_id: str, product_id: str, period: int,
                       ts_lags: dict, upazila_attrs: dict, product_attrs: dict,
                       graph_features: dict, event_features: dict,
                       obs_count: int) -> dict:
    """Assemble a full 94-feature row (no f_agent_* — post-model adjustment)."""
    row = {}
    # Time series (13 features)
    for k, v in ts_lags.items():
        row[f"f_ts_{k}"] = v
    row["f_ts_obs_count"] = obs_count
    # Upazila (13 features)
    for k, v in upazila_attrs.items():
        row[f"f_upz_{k}"] = v
    row["f_upz_seasonality_ratio"] = 1.0 + 0.5 * math.sin(2 * math.pi * period / 52)
    row["f_upz_cluster_id"] = upazila_attrs.get("cluster_id", 0)
    # Product (4 features)
    for k, v in product_attrs.items():
        row[f"f_prd_{k}"] = v
    # Graph (4 features)
    for k, v in graph_features.items():
        row[f"f_graph_{k}"] = v
    # Events (5 holiday subtypes × 6 features each)
    for k, v in event_features.items():
        row[f"f_holiday_{k}"] = v
    # Calendar (5 features)
    row["f_cal_week_of_year"] = period % 52
    row["f_cal_month"] = (period % 52) // 4 + 1
    row["f_cal_quarter"] = (period % 52) // 13 + 1
    row["f_cal_is_monsoon"] = 1 if 6 <= (period % 52) // 4 + 1 <= 10 else 0
    row["f_cal_is_cyclone_season"] = 1 if 5 <= (period % 52) // 4 + 1 <= 11 else 0
    return row

# Warm upazila (obs_count = 104)
warm_row = build_feature_row("U001", "P001", 27,
    ts_lags={"lag_1": 1200, "lag_2": 1180, "lag_4": 1150, "lag_8": 1100,
             "lag_12": 1050, "lag_52": 1000, "roll_mean_4": 1175, "roll_mean_12": 1100,
             "roll_std_4": 80, "roll_std_12": 100, "yoy_ratio": 1.15, "trend_slope": 5.2},
    upazila_attrs={"demand_index": 1.2, "urban_score": 0.45, "log_population": 11.5,
                   "log_income": 9.8, "connectivity": 0.7, "cluster_id": 2},
    product_attrs={"log_price": 4.1, "price_change_pct": 0.02, "is_perishable": 0, "shelf_life_days": 365},
    graph_features={"mean_di_district_nbrs": 1.1, "mean_demand_corr": 0.4,
                    "top_co_demand_corr": 0.6, "co_demand_velocity": 800},
    event_features={"eid_adha_effect": 0.37, "eid_adha_lead_lag": 0.21,
                    "eid_adha_weeks_to_start": 2, "eid_adha_weeks_since_end": 0,
                    "eid_adha_uncertainty": 0.08, "eid_adha_impact_poss": 1.0},
    obs_count=104)
check(f"Warm row → has {len(warm_row)} features (spec: 94, mock: subset)",
      len(warm_row) >= 35)
check("Warm row → obs_count = 104",
      warm_row["f_ts_obs_count"] == 104)
check("Warm row → holiday features present",
      warm_row.get("f_holiday_eid_adha_effect", 0) > 0)

# Cold upazila (obs_count = 0) — ts features imputed
cold_row = build_feature_row("U-NEW", "P001", 27,
    ts_lags={"lag_1": 800, "lag_2": 800, "lag_4": 800, "lag_8": 800,
             "lag_12": 800, "lag_52": 800, "roll_mean_4": 800, "roll_mean_12": 800,
             "roll_std_4": 240, "roll_std_12": 240, "yoy_ratio": 1.0, "trend_slope": 0.0},
    upazila_attrs={"demand_index": 0.8, "urban_score": 0.2, "log_population": 10.5,
                   "log_income": 9.2, "connectivity": 0.3, "cluster_id": 5},
    product_attrs={"log_price": 4.1, "price_change_pct": 0.02, "is_perishable": 0, "shelf_life_days": 365},
    graph_features={"mean_di_district_nbrs": 0.9, "mean_demand_corr": 0.3,
                    "top_co_demand_corr": 0.4, "co_demand_velocity": 500},
    event_features={"eid_adha_effect": 0.37, "eid_adha_lead_lag": 0.21,
                    "eid_adha_weeks_to_start": 2, "eid_adha_weeks_since_end": 0,
                    "eid_adha_uncertainty": 0.08, "eid_adha_impact_poss": 1.0},
    obs_count=0)
check("Cold row → obs_count = 0",
      cold_row["f_ts_obs_count"] == 0)
check("Cold row → holiday features still work",
      cold_row.get("f_holiday_eid_adha_effect", 0) > 0)
# Agent signals are applied as post-model adjustment (trust_score starts at 0.5 for cold)

# No-event row (all event features zero)
no_event_row = build_feature_row("U001", "P001", 27,
    ts_lags={"lag_1": 1200, "lag_2": 1180, "lag_4": 1150, "lag_8": 1100,
             "lag_12": 1050, "lag_52": 1000, "roll_mean_4": 1175, "roll_mean_12": 1100,
             "roll_std_4": 80, "roll_std_12": 100, "yoy_ratio": 1.15, "trend_slope": 5.2},
    upazila_attrs={"demand_index": 1.2, "urban_score": 0.45, "log_population": 11.5,
                   "log_income": 9.8, "connectivity": 0.7, "cluster_id": 2},
    product_attrs={"log_price": 4.1, "price_change_pct": 0.02, "is_perishable": 0, "shelf_life_days": 365},
    graph_features={"mean_di_district_nbrs": 1.1, "mean_demand_corr": 0.4,
                    "top_co_demand_corr": 0.6, "co_demand_velocity": 800},
    event_features={},  # no active events
    obs_count=104)
check("No-event row → no f_holiday_* keys",
      not any(k.startswith("f_holiday") for k in no_event_row))
check("No-event row → all other groups present",
      any(k.startswith("f_ts_") for k in no_event_row))


# ═══════════════════════════════════════════════════════════════
# TEST 6: Cold-Start Similarity Imputation
# ═══════════════════════════════════════════════════════════════

print("\n" + "=" * 60)
print("TEST 6: Cold-Start FAISS-like Similarity Imputation")
print("=" * 60)

# Mock FAISS index (in-memory cosine similarity)
class MockFAISS:
    def __init__(self, embeddings: dict[str, np.ndarray]):
        self.embeddings = embeddings
        self.ids = list(embeddings.keys())

    def search(self, target_id: str, k: int = 10) -> list[tuple[str, float]]:
        if target_id not in self.embeddings:
            return []
        z_t = self.embeddings[target_id]
        sims = []
        for uid, z in self.embeddings.items():
            if uid == target_id:
                continue
            sim = float(np.dot(z_t, z) / (np.linalg.norm(z_t) * np.linalg.norm(z) + 1e-10))
            sims.append((uid, sim))
        sims.sort(key=lambda x: -x[1])
        return sims[:k]

# Build mock embeddings
upazila_data = {}
for i in range(50):
    uid = f"U{i:03d}"
    pop = rng.uniform(50000, 500000)
    urban = rng.uniform(0.1, 0.9)
    di = rng.uniform(0.5, 2.0)
    phi = np.array([di, urban, math.log(pop), rng.uniform(0.1, 1.0)])
    upazila_data[uid] = {"phi": phi, "demand_index": di, "population": pop,
                          "urban_score": urban, "obs_count": rng.integers(52, 200)}

faiss = MockFAISS({uid: d["phi"] for uid, d in upazila_data.items()})

def cold_start_impute(target_id: str, product_id: str, period: int,
                       faiss_index, upazila_data: dict) -> dict:
    """Simulate cold-start ts feature imputation (§15)."""
    similarities = faiss_index.search(target_id, k=10)
    if not similarities:
        return {"f_ts_lag_1": 500, "f_ts_obs_count": 0,
                "f_ts_roll_mean_4": 500, "f_ts_roll_std_4": 150}

    # Filter to warm upazilas with product history
    candidates = []
    for uid, sim in similarities:
        obs = upazila_data.get(uid, {}).get("obs_count", 0)
        if obs >= 10:
            candidates.append((sim, uid))
        if len(candidates) >= 5:
            break

    if not candidates:
        return {"f_ts_lag_1": 500, "f_ts_obs_count": 0,
                "f_ts_roll_mean_4": 500, "f_ts_roll_std_4": 150}

    weights = np.array([c[0] for c in candidates])
    weights = weights / weights.sum()

    imputed_velocity = 0.0
    for w, (_, uid) in enumerate(candidates):
        uw = weights[w]
        d = upazila_data[uid]
        # Scale by demand_index and population
        target_di = upazila_data.get(target_id, {}).get("demand_index", 1.0)
        target_pop = upazila_data.get(target_id, {}).get("population", 100000)
        base_velocity = 400 + rng.uniform(-50, 50)  # mock
        scaled = base_velocity * (target_di / d["demand_index"]) * (target_pop / d["population"])
        imputed_velocity += uw * scaled

    return {
        "f_ts_lag_1": imputed_velocity * 1.02,
        "f_ts_lag_2": imputed_velocity * 1.01,
        "f_ts_lag_4": imputed_velocity * 1.00,
        "f_ts_lag_8": imputed_velocity * 0.98,
        "f_ts_lag_12": imputed_velocity * 0.95,
        "f_ts_lag_52": imputed_velocity,
        "f_ts_roll_mean_4": imputed_velocity,
        "f_ts_roll_mean_12": imputed_velocity,
        "f_ts_roll_std_4": imputed_velocity * 0.3,
        "f_ts_roll_std_12": imputed_velocity * 0.3,
        "f_ts_yoy_ratio": 1.0,
        "f_ts_trend_slope": 0.0,
        "f_ts_obs_count": 0,
    }

# Add cold upazila (not in FAISS index)
cold_id = "U-NEW-COLD"
upazila_data[cold_id] = {"phi": np.array([0.8, 0.2, 10.5, 0.3]),
                          "demand_index": 0.8, "population": 80000,
                          "urban_score": 0.2, "obs_count": 0}
# This upazila IS in the index now (it was added before search)
faiss.embeddings[cold_id] = upazila_data[cold_id]["phi"]

cold_ts = cold_start_impute(cold_id, "P001", 27, faiss, upazila_data)
check("Cold start → ts features imputed (not NaN/zero)",
      (cold_ts["f_ts_lag_1"] > 0 and cold_ts["f_ts_obs_count"] == 0))
check("Cold start → roll_std = 0.3 × roll_mean (assumed CV)",
      abs(cold_ts["f_ts_roll_std_4"] / cold_ts["f_ts_roll_mean_4"] - 0.3) < 0.01)
check("Cold start → lags decrease going back (nearby > older)",
      cold_ts["f_ts_lag_1"] > cold_ts["f_ts_lag_12"])

# Cold upazila NOT in index (added mid-quarter, before FAISS rebuild)
orphan_id = "U-ORPHAN"
orphan_ts = cold_start_impute(orphan_id, "P001", 27, faiss, upazila_data)
check("Orphan (not in FAISS) → falls back to category prior (not NaN)",
      orphan_ts["f_ts_lag_1"] > 0 and orphan_ts["f_ts_obs_count"] == 0)

# ═══════════════════════════════════════════════════════════════
# TEST 7: Feedback Loop
# ═══════════════════════════════════════════════════════════════

print("\n" + "=" * 60)
print("TEST 7: Feedback Loop")
print("=" * 60)

# Accuracy tracking
def compute_agent_accuracy(estimated: float, actual: float) -> float:
    if estimated <= 0 or actual <= 0:
        return 0.5
    error = min(abs(estimated - actual) / actual, 1.0)
    return 1.0 - error

check("Accuracy: perfect estimate → 1.0",
      compute_agent_accuracy(1000, 1000) == 1.0)
check("Accuracy: off by 50% → 0.5",
      abs(compute_agent_accuracy(1500, 1000) - 0.5) < 0.01)
check("Accuracy: off by >100% → 0.0",
      compute_agent_accuracy(5000, 1000) == 0.0)
check("Accuracy: zero actual → 0.5 (neutral)",
      compute_agent_accuracy(1000, 0) == 0.5)

# Reliability update (EMA)
def update_reliability(old: float, accuracy: float, beta: float = 0.2) -> float:
    return beta * accuracy + (1 - beta) * old

rel = update_reliability(0.81, 0.90, 0.2)
check("Reliability: accurate period → improves",
      rel > 0.81)
rel2 = update_reliability(0.81, 0.30, 0.2)
check("Reliability: inaccurate period → declines",
      rel2 < 0.81)

# STOCKED_AT velocity update (Welford online)
def update_velocity(velocity_mean: float, velocity_M2: float, n: int,
                    d_actual: float, beta: float = 2/(8+1)):
    new_mean = beta * d_actual + (1 - beta) * velocity_mean
    delta = d_actual - velocity_mean
    new_n = n + 1
    new_M2 = velocity_M2 + delta * (d_actual - new_mean)
    cv = math.sqrt(new_M2 / max(new_n - 1, 1)) / max(new_mean, 1.0) if new_n > 1 else 0
    return new_mean, new_M2, new_n, cv

vm, vm2, vn, vcv = update_velocity(1000, 100000, 50, 1200)
check("Velocity: converges toward new observation",
      vm > 1000 and vm < 1200)
check("Velocity: CV is computed without crash",
      vcv > 0)

# ═══════════════════════════════════════════════════════════════
# TEST 8: SHAP Decomposition Verification
# ═══════════════════════════════════════════════════════════════

print("\n" + "=" * 60)
print("TEST 8: SHAP Decomposition (Mock)")
print("=" * 60)

def mock_shap_decompose(shap_values: dict[str, float]) -> dict[str, float]:
    """Group SHAP values by feature prefix."""
    groups = defaultdict(float)
    for fname, val in shap_values.items():
        if fname.startswith("f_ts_"):
            groups["ts"] += val
        elif fname.startswith("f_upz_"):
            groups["upazila"] += val
        elif fname.startswith("f_holiday_"):
            groups["holiday"] += val
        elif fname.startswith("f_weather_") or fname.startswith("f_supply_") \
                or fname.startswith("f_economic_") or fname.startswith("f_social_"):
            groups["event"] += val
        # f_agent_* removed — post-model adjustment
        elif fname.startswith("f_graph_"):
            groups["affinity"] += val
        elif fname.startswith("f_cal_"):
            groups["calendar"] += val
        elif fname.startswith("f_prd_"):
            groups["product"] += val
    return groups

# Mock a full prediction
baseline = 2240.0
shap_inputs = {
    "f_ts_lag_1": 200, "f_ts_lag_2": 170, "f_ts_roll_mean_4": 0,  # etc → sum ~370
    "f_upz_demand_index": 180, "f_upz_urban_score": 50,  # → sum ~230
    "f_holiday_eid_adha_effect": 100, "f_holiday_eid_adha_lead_lag": 80,  # → sum ~180
    # f_agent_* removed — now post-model adjustment
    "f_graph_mean_di_district_nbrs": -100, "f_graph_top_co_demand_corr": -60,  # → sum ~-160
    "f_cal_month": 0, "f_prd_log_price": 0,
}
groups = mock_shap_decompose(shap_inputs)
total = baseline + sum(groups.values())
check("SHAP decomposition → groups sum to total",
      abs(total - (2240 + 370 + 230 + 180 + (-160))) < 1)

# Check that additivity holds (SHAP guarantee)
prediction = total
reconstructed = baseline + groups["ts"] + groups["upazila"] + groups["holiday"] \
               + groups.get("event", 0) + groups["affinity"] \
               + groups.get("calendar", 0) + groups.get("product", 0)
check("SHAP additivity → reconstructed = prediction",
      abs(reconstructed - prediction) < 0.001)


# ═══════════════════════════════════════════════════════════════
# TEST 9: Feature Leakage Temporal Guard
# ═══════════════════════════════════════════════════════════════

print("\n" + "=" * 60)
print("TEST 9: Feature Leakage Temporal Guard")
print("=" * 60)

def build_training_row(feature_store: dict, period_T: int) -> dict:
    """Build a training row for period T. Agent signals are post-model (not in row)."""
    row = {}
    row["f_ts_lag_1"] = feature_store.get(period_T - 1, {}).get("demand", 0)
    return row

# Simulate feature store
fs = {}
for t in range(1, 12):
    fs[t] = {"surge_ratio": 1.0 + t * 0.05, "demand": 1000 + t * 10}

row_t10 = build_training_row(fs, 10)
check("No LEAKAGE: training rows do not contain agent signals",
      "f_agent_surge_ratio" not in row_t10,
      "Agent signals are post-model, not in feature store")
check("No LEAKAGE: ts features use T-1 demand, not T",
      row_t10["f_ts_lag_1"] == fs[9]["demand"])

# ═══════════════════════════════════════════════════════════════
# TEST 10: Batch Forecast Generation (Scale Test)
# ═══════════════════════════════════════════════════════════════

print("\n" + "=" * 60)
print("TEST 10: Batch Forecast Generation — 49,500 Target Scale")
print("=" * 60)

def generate_mock_forecast(features: dict, agent_adj: float = 0.0) -> dict:
    """Mock LightGBM prediction + post-model agent adjustment."""
    p50 = 2000.0
    p50 += features.get("f_ts_lag_1", 1000) * 0.5
    p50 += features.get("f_ts_trend_slope", 0) * 8.0
    p50 += features.get("f_upz_demand_index", 1.0) * 300
    p50 += features.get("f_holiday_eid_adha_effect", 0) * 2000
    p50 = max(p50, 10.0)  # no negative demand
    p50 += agent_adj  # post-model trust-weighted adjustment
    cv = float(features.get("f_prd_cv_error", 0.25))
    obs = int(features.get("f_ts_obs_count", 52))
    penalty = max(0, 1 - obs / 52)
    p75 = p50 * (1 + cv * (1 + penalty))
    p90 = p50 * (1 + 1.5 * cv * (1 + penalty))
    iw = (p90 - p50) / max(p50, 1.0)
    return {"F_P50": p50, "F_P75": p75, "F_P90": p90, "IW": iw}

# Generate 49,500 feature rows
n_upazilas = 495
n_products = 20
n_periods = 5  # 5 periods to simulate 5 days

product_cv = {f"P{i:03d}": rng.uniform(0.15, 0.50) for i in range(n_products)}
forecasts = []
cold_count = 0
warm_count = 0
cool_count = 0

for upazila_idx in range(n_upazilas):
    uid = f"U{upazila_idx:04d}"
    # Mix of warm/cool/cold
    if upazila_idx < 400:
        obs_count = rng.integers(52, 200)
        warm_count += 1
    elif upazila_idx < 470:
        obs_count = rng.integers(10, 51)
        cool_count += 1
    else:
        obs_count = 0
        cold_count += 1

    for prod_idx in range(n_products):
        pid = f"P{prod_idx:03d}"
        for period in range(1, n_periods + 1):
            features = {
                "f_ts_lag_1": max(0, 1000 + rng.normal(0, 100)),
                "f_ts_trend_slope": rng.uniform(-5, 10),
                "f_upz_demand_index": rng.uniform(0.5, 2.0),
                "f_holiday_eid_adha_effect": rng.choice([0, 0.37, 0.0]),
                "f_ts_obs_count": obs_count,
                "f_prd_cv_error": product_cv[pid],
            }
            agent_adj = rng.uniform(-50, 150)  # mock post-model adjustment
            fc = generate_mock_forecast(features, agent_adj=agent_adj)
            fc["upazila_id"] = uid
            fc["product_id"] = pid
            fc["period"] = period
            forecasts.append(fc)

fcast_df = pd.DataFrame(forecasts)
p50_mean = fcast_df["F_P50"].mean()
p75_mean = fcast_df["F_P75"].mean()
p90_mean = fcast_df["F_P90"].mean()
iw_mean = fcast_df["IW"].mean()

check(f"Scale: {len(forecasts):,} forecasts generated without crash",
      len(forecasts) == n_upazilas * n_products * n_periods)
check("Scale: P75 > P50 for all rows",
      (fcast_df["F_P75"] >= fcast_df["F_P50"]).all())
check("Scale: P90 > P75 for all rows",
      (fcast_df["F_P90"] >= fcast_df["F_P75"]).all())
check("Scale: P50 > 0 for all rows",
      (fcast_df["F_P50"] > 0).all())
check(f"Scale: warm={warm_count}, cool={cool_count}, cold={cold_count} upazilas",
      warm_count + cool_count + cold_count == n_upazilas)

# Cold-start penalty check
cold_fcasts = fcast_df[fcast_df["upazila_id"].str.startswith("U04")]  # cold upazilas (idx 470+)
warm_fcasts = fcast_df[fcast_df["upazila_id"].str.startswith("U00")]  # warm (idx 0-99)
check("Cold-start → interval width > warm interval width (penalty active)",
      cold_fcasts["IW"].mean() > warm_fcasts["IW"].mean())
check("Cold-start → P75/P50 ratio > warm ratio (wider intervals)",
      (cold_fcasts["F_P75"] / cold_fcasts["F_P50"]).mean() >
      (warm_fcasts["F_P75"] / warm_fcasts["F_P50"]).mean())


# ═══════════════════════════════════════════════════════════════
# SUMMARY
# ═══════════════════════════════════════════════════════════════

print("\n" + "=" * 60)
print(f"SUMMARY: {PASS}/{TOTAL} passed, {FAIL} failed")
print("=" * 60)

if FAIL > 0:
    print("\n⚠  FAILURES detected — review above for fixes needed")
    sys.exit(1)
else:
    print("\n✓ All tests passed")
