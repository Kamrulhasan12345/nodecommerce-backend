# Technical Debt & ML Roadmap

This file tracks the necessary ML and pipeline improvements needed after the V1 baseline (API, Agents, ACO) is completed.

## 1. Forecasting: Dynamic Horizons & Auto-Regressive Inference
**Current State:** 
- The pipeline hardcodes a single jump (`date + timedelta(days=7)`).
- It only generates one forecast row per `(node, product)` pair.

**Future Plan:**
- Define operational horizons in `config.py` (e.g., `[1, 3, 7, 14, 28]`).
- Implement an **auto-regressive prediction loop**:
  1. Predict `t+1`.
  2. Use the `t+1` prediction to update the rolling `qty_lag_7d_mean`, `qty_lag_14d_mean`, etc., for `t+2`.
  3. Predict `t+2`, and repeat up to the maximum horizon.
- Write a continuous time-series block to the `demand_forecasts` table, so the API's `?horizon=X` parameter can aggregate an accurate window rather than relying on a single snapshot.

## 2. Feature Store: Target Variable (`qty_target`) Alignment
**Current State:**
- The pipeline uses the current `recovered_qty` as the target (`qty_target`) for the exact same date's features. This teaches the model to "nowcast" (predict today's demand using today's lags), not forecast.

**Future Plan:**
- **Shift the Target:** When preparing the training data in `feature_store/main.py` (or inside the forecasting data prep), we must `.shift(-1)` the `recovered_qty` relative to the chronological sequence of each `(node_id, product_id)`.
- If we build models for specific horizons (e.g., a "7-day model" vs "1-day model"), the target needs to be shifted by exactly that horizon: `df['qty_target'] = df.groupby(['node_id', 'product_id'])['recovered_qty'].shift(-horizon)`.

## 3. LightFM: Side-Information (Cold Start)
**Current State:**
- The RecSys uses pure interaction matrices (`node_id` × `product_id`).
- `matrix.py` has a stub for `build_feature_matrices()`.

**Future Plan:**
- Pull `category`, `base_price` from Layer 1 `products`.
- Pull `district`, `node_type`, `capacity` from Layer 1 `nodes`.
- Pass these as `item_features` and `user_features` into `LightFM.fit()` so new products/nodes without interaction history get mathematically valid affinity scores based on their attributes.
