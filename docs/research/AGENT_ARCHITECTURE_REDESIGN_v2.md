# Agent-Forecast Interaction Redesign v2 — Separation of Concerns

Generated: 2026-06-02
Status: Architecture Proposal (research-backed)

---

## Table of Contents

1. [Why the Multiplier Architecture Is Wrong](#1-why-the-multiplier-architecture-is-wrong)
2. [The Correct Pattern: Separation of Concerns](#2-the-correct-pattern-separation-of-concerns)
3. [Proposed Architecture for Bangladesh](#3-proposed-architecture-for-bangladesh)
4. [Agent Roles and Boundaries](#4-agent-roles-and-boundaries)
5. [Training Pipeline (Anti-Double-Echo)](#5-training-pipeline-anti-double-echo)
6. [Explainability: Every Forecast Has a Decomposition](#6-explainability-every-forecast-has-a-decomposition)
7. [Comparison: Old vs New](#7-comparison-old-vs-new)
8. [Migration Path](#8-migration-path)
9. [References from Research](#9-references-from-research)

---

## 1. Why the Multiplier Architecture Is Wrong

### Flaw: Both Base Model and LLM Independently Detect the Same Signals

**Current pattern:**
```
base_forecast = LightGBM.predict(features)   # captures Eid from calendar features
agent_multiplier = LLM.predict("is Eid near?") # ALSO captures Eid from news
final = base_forecast * agent_multiplier       # DOUBLE COUNTS
```

Eid example with concrete numbers:
- Base model sees `hijri_month_sin=0.95, hijri_month_cos=0.31, days_until_ramadan=5` → predicts 1,300 units (already includes +200 for Eid seasonality)
- Local agent reads "Eid is coming, demand will rise" → applies 1.5× multiplier
- Final: 1,300 × 1.5 = 1,950 units. Should be ~1,500.
- **Over-forecast by 30%** because both models detected the same phenomenon independently.

### Flaw: Training on Agent-Adjusted Targets Causes Double Echo

```
Cycle 1: train on real demand → predict 1,300
Cycle 1: agent multiplies → final = 1,950
Cycle 2: train on 1,950 (agent-inflated) → predict even higher
Cycle 2: agent multiplies AGAIN → final = 2,925
Cycle 3: collapse begins
```

The research literature (Shumailov et al., Nature 2024; arXiv 2311.16822) confirms this is **irreversible model collapse**.

### Flaw: No Explainability

- Why 1.5× and not 1.3×? Inscrutable.
- Was it the news article, the seller chat, or the calendar? You can't tell.
- Was the multiplier correcting a real gap or double-counting? You can't tell.

### Flaw: Agent as "Override" Rather Than "Information Source"

A multiplier is a **command**: "override the forecast by this factor." It does not add information — it asserts a correction. The base model has no opportunity to learn whether the agent's signals are reliable, because the agent's output bypasses the learning process entirely.

---

## 2. The Correct Pattern: Separation of Concerns

### Core Principle

The literature converges on a single pattern across ~20 papers (2024–2026):

> **LLM agents operate in the evidence/feature domain.  
> The base model operates in the numeric forecasting domain.  
> They communicate through structured, interpretable, learned channels.**

| Component | Domain | What It Does |
|-----------|--------|-------------|
| LLM Agents | Evidence | Reads news, chats, graphs → outputs structured facts |
| Base Model | Numerical | Learns from all features (including agent facts) → predicts demand |
| Synthesizer | Reasoning | Reviews evidence + forecast → explains, flags conflicts |

### Research Evidence

**EventCast** (arXiv 2602.07695, deployed March 2025, 4 countries):
- LLM processes unstructured business data (campaigns, holidays, seller incentives) → outputs **interpretable textual summaries**
- Summaries fused with historical features via dual-tower architecture
- LLM never generates or modifies numerical forecasts
- 86.9% MAE / 97.7% MSE improvement over non-event baseline
- 57.0% MAE / 83.3% MSE reduction vs best industrial baseline during event periods

**Nexus** (arXiv 2605.14389, 2026):
- Multi-agent: Macro agent (broad trends) + Micro agent (step-by-step) + Synthesizer
- Produces explicit reasoning traces for every forecast
- Beats TimesFM-2.5 and strong LLM baselines
- All numerical prediction done by synthesis, not agent override

**LLMForecaster** (Amazon/Berkeley, arXiv 2412.02525):
- Trained to predict `log(actual / base_forecast)` — a **residual correction model**
- Base model stays frozen; LLM only corrects where the base model's error has a predictable pattern
- Statistically significant wQL improvements across 5 holiday product sets
- Key insight: "predict the error, not the value"

**CorDP** (arXiv 2508.09904, 2025 — tested across Qwen, Llama, Gemini, GPT, Claude):
- LLM receives base model's probabilistic forecast + textual context
- Outputs corrections ONLY where context provides NEW information not in the base model
- 25-50% relative CRPS improvement
- Explicitly identifies "Execution Gap": models explain forecast effects correctly but fail to APPLY them

**TSOrchestra** (2025, state-of-the-art on GIFT-Eval):
- LLM as **intelligent judge** over ensemble weights, not a forecaster
- SHAP-based causal explanations for every weighting decision
- R1-style fine-tuning teaches LLM to interpret weights as causal statements
- "The LLM's job is to decide WHICH model to trust, not to predict the number"

**FLAIRR-TS** (EMNLP 2025):
- Forecaster Agent + Refiner Agent + Retrieval Agent at test time
- Refinement is in the **prompt space**, never in model weights or forecast values
- All intermediate steps are human-readable

---

## 3. Proposed Architecture for Bangladesh

### Overview

```
┌──────────────────────────────────────────────────────────────────────────┐
│                      INFERENCE PIPELINE (Daily)                          │
│                                                                          │
│  ┌──────────────┐  ┌───────────────┐  ┌──────────────┐  ┌─────────────┐ │
│  │ Local Agent  │  │ Central Agent │  │  KG Agent    │  │ Synthesizer │ │
│  │ (on request) │  │ (every 4h)    │  │ (daily)      │  │ (each node) │ │
│  │              │  │               │  │              │  │             │ │
│  │ seller chat  │  │ news scrape   │  │ read Neo4j   │  │ review ALL  │ │
│  │ → structured │  │ → structured  │  │ → graph feats│  │ evidence    │ │
│  │   signals    │  │   events      │  │   (neighbor, │  │ → explain   │ │
│  └──────┬───────┘  └───────┬───────┘  │   affinity,  │  │ → flag      │ │
│         │                  │          │   cascade)   │  │   conflicts │ │
│         │                  │          └──────┬───────┘  └──────┬──────┘ │
│         ▼                  ▼                  ▼                 ▼       │
│  ┌──────────────────────────────────────────────────────────────────┐   │
│  │                    FEATURE VECTOR (all structured)               │   │
│  │  [lags, calendar, SHOS, seller_confidence, flood_severity,       │   │
│  │   neighbor_trend, event_proximity, affinity_score, ...]          │   │
│  └──────────────────────────────┬───────────────────────────────────┘   │
│                                 ▼                                      │
│  ┌──────────────────────────────────────────────────────────────────┐   │
│  │  BASE FORECASTER (LightGBM, frozen weights during inference)     │   │
│  │  → p10, p50, p90 demand forecast                                 │   │
│  │  → Gaussian process variance estimate for uncertainty            │   │
│  └──────────────────────────────┬───────────────────────────────────┘   │
│                                 ▼                                      │
│  ┌──────────────────────────────────────────────────────────────────┐   │
│  │  RESIDUAL CORRECTION MODEL (separate LightGBM, optional)         │   │
│  │  → Predicts E[agent_adjustment | context]                        │   │
│  │  → Subtracted to unbias the forecast                             │   │
│  └──────────────────────────────┬───────────────────────────────────┘   │
│                                 ▼                                      │
│  ┌──────────────────────────────────────────────────────────────────┐   │
│  │  FINAL FORECAST                                                   │   │
│  │  = base_forecast + residual_correction (additive, not mult.)      │   │
│  │  + attribution breakdown from Synthesizer                         │   │
│  └──────────────────────────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────────────────────────┘
```

### Component Details

#### 3.1 Base Forecaster (LightGBM, single-stage + SHOS)

**Training data:** ONLY pre-agent transactional data. Agent signals NEVER contaminate training targets.

**Feature groups:**

| Group | Features | Source |
|-------|----------|--------|
| Transaction lags | lag_1, lag_7, lag_14, lag_28, lag_56 | FeatureStore |
| Rolling stats | mean/std over 7d, 14d, 28d windows | FeatureStore |
| SHOS features | alpha_occurrence, alpha_size, intermittency, CV | SHOS algorithm |
| Dual calendar | hijri_month_sin/cos, greg_month_sin/cos, proximity signals for Ramadan/Eid/Pahela Baishakh/harvest | `hijridate` library |
| Graph features | avg_neighbor_affinity, neighbor_trend_7d, nearest_hub_distance, affinity_rank_in_district | Neo4j queries |
| Agent signals | seller_confidence (lagged), flood_severity (lagged), event_proximity (lagged) | Stored from previous agent runs |
| Static | node_type, district, category, base_price, holding_cost | Nodes/Products tables |

**Training target:** Real demand quantity (never agent-adjusted).

**Output:** p10/p50/p90 via quantile loss. The p90 is the safety-stock forecast.

#### 3.2 Local Seller Agent (Information Extraction, Not Adjustment)

**Trigger:** Seller request via chat, form, or voice (Bengali first, English supported).

**Input:**
- Raw message text/audio
- Node context from Neo4j SKG (seller profile, past intents, neighbor network)

**Process (LangGraph ReAct loop with MCP tools):**
```
1. Parse intent from message (NER in Bengali via multilingual model)
2. BFS subgraph extraction from Neo4j SKG (seller node → neighbors → products → affinities)
3. Rerank subgraph by RecSys affinity × recency weight
4. Query tools: check_inventory, query_recsys, get_shelf_status, get_competitor_price
5. Assemble structured evidence
6. Guardrails: spam filter, outlier cap, macro-collision check against EKG
```

**Output (structured JSON, NOT a multiplier):**
```json
{
  "seller_node_id": "node_1234",
  "product_id": "prod_5678",
  "timestamp": "2026-06-02T10:30:00Z",
  "signals": [
    {
      "signal_type": "seller_confidence",
      "value": 0.85,
      "rationale": "Seller reports 3 nearby competitors out of stock"
    },
    {
      "signal_type": "stockout_risk",
      "value": 0.7,
      "rationale": "Current stock covers 4 days, next delivery in 10 days"
    },
    {
      "signal_type": "demand_increase_request",
      "value_absolute": 500,
      "value_pct_of_forecast": 0.417,
      "unit": "kg",
      "current_inventory": 1200,
      "current_forecast": 1200,
      "rationale": "Seller requests +500 kg of rice. 3 nearby competitors out of stock."
    }
  ],
  "supporting_evidence": [
    "Neighbor node_1235 also reports low stock of prod_5678",
    "RecSys affinity score: 0.82 (high)",
    "Competitor price increased 12% last week"
  ],
  "guardrail_results": {
    "passed": true,
    "outlier_checked": false,
    "macro_collision_checked": true,
    "cap_applied": null
  }
}
```

**Key design principle:** This output becomes a **feature row** in the next training cycle. The base model learns: "when `seller_confidence=0.85` and `stockout_risk=0.7` co-occur alongside a `demand_increase_request` of +500 kg, the actual demand tends to be elevated." This is a learned correlation from raw observational data, not a hard override. The agent never outputs multipliers — it extracts structured facts; the model learns their relationships.

#### 3.3 Central Research Agent (Event Knowledge Extraction, Not Adjustment)

**Trigger:** Cron (every 4h) + spike retrigger webhook.

**Input:**
- News sources (Prothom Alo, Daily Star, BBS — via RSS/API)
- Weather data (BD Meteorological Department)
- Social signals (monitored channels)
- Neo4j EKG for context

**Process (LangGraph ReAct loop with dual memory):**
```
1. STM: Redis session buffer (recent findings)
2. LTM: Postgres `central_findings` + Neo4j EKG
3. Spike detection: z-score ±3σ on aggregated demand signal
4. ReAct loop: search → reason → gather more evidence → conclude
5. Write structured event records to EKG
```

**Output (structured JSON event records):**
```json
{
  "event_id": "evt_flood_20260601",
  "event_type": "flood",
  "severity": 0.65,
  "confidence": 0.72,
  "source_urls": ["https://...", "https://..."],
  "start_date": "2026-06-01",
  "end_date": "2026-06-14",
  "affected_nodes": ["node_2001", "node_2002", "node_2003"],
  "affected_districts": ["sylhet", "sunamganj"],
  "affected_product_categories": ["rice", "vegetable"],
  "rationale": "Flash floods in Sylhet division. 3 upazilas affected. 
    Historical impact: 20-40% demand drop, 7-14 day recovery.",
  "spike_detected": false
}
```

**How the base model uses this:** The event record gets encoded as features for each affected (node, product, date):
- `event_type_flood` = 1 for affected nodes, 0 otherwise (categorical)
- `flood_severity` = 0.65 for affected nodes, 0 otherwise
- `event_type_flood_x_severity` = 0.65 for affected nodes, 0 otherwise (interaction)
- `days_since_event_start` = 2 (for today)
- `event_confidence` = 0.72
- The base model learns: "when `event_type_flood=1` and `flood_severity > 0.5` and `days_since_event_start < 7`, demand drops by X%" — from real data, not agent assertion.

#### 3.4 Knowledge Graph Agent (Graph Feature Extraction)

**Trigger:** Daily, after forecasting pipeline.

**Input:** Neo4j SKG + EKG.

**Output (fed to feature engineering):**

| Feature | Description | Query |
|---------|-------------|-------|
| `neighbor_demand_trend_7d` | Avg 7d demand change across NEIGHBOR nodes | `MATCH (n)-[:NEIGHBOR]-(neigh) RETURN avg(neigh.demand_change_7d)` |
| `affinity_rank_in_district` | RecSys rank percentile within district | `MATCH (n)-[:AFFINITY]->(p) RETURN percentile_rank(score)` |
| `supply_distance_to_hub` | Shortest path distance to nearest warehouse | GDS shortest path |
| `event_impact_score` | Aggregated EKG event severity × proximity | `MATCH (e)-[:AFFECTS]->(r)<-[:IN]-(n) RETURN max(e.severity * impact_weight)` |
| `intent_signal_count` | Number of active HAS_INTENT edges from neighbors | `MATCH (n)-[:NEIGHBOR]-(neigh)-[:HAS_INTENT]->(i) WHERE i.valid` |

These are **structural features** based on the graph topology, not agent opinions. They change slowly and reliably.

#### 3.5 Synthesizer Agent (Reasoning, Not Numerical)

**Trigger:** After base forecast is computed for each node-product-date.

**Input:**
- Base forecast (p10/p50/p90 from LightGBM)
- All agent signals for this (node, product, date)
- Graph features
- Historical accuracy of this (node, product) pair

**Process (LLM reasoning over structured inputs):**

```
Input: structured context (not raw time series)

1. Identify conflicts:
   - "Local agent says demand UP (score=0.85)
    but central event says flood (severity=0.65)
    → these signal in OPPOSITE directions → flag"
   
2. Assess confidence:
   - "Base model has 12% MAPE for this node-product
    → MODERATE confidence"
   - "Seller confidence signal has been reliable historically (correlation=0.72)
    → TRUST local signal"

3. Generate attribution:
   - Decompose forecast into base + calendar + agent + graph contributions
```

**Output (NOT a new forecast, but a reasoning trace):**
```json
{
  "forecast_p50": 1247,
  "forecast_p90": 1870,
  "attribution": {
    "base_trend": 1100,
    "calendar_eid_proximity": 200,
    "local_seller_signal": 100,
    "central_event_flood": -150,
    "graph_neighbor_trend": -3,
    "total": 1247
  },
  "confidence": "MODERATE",
  "conflicts_detected": [
    {
      "between": ["local_seller_signal", "central_event_flood"],
      "description": "Seller expects demand increase but flood event indicates decrease"
    }
  ],
  "recommendation": "proceed",
  "escalation_needed": false,
  "explanation": "Base model shows steady trend. Eid proximity adds +200 as expected.
    Local seller reports strong demand (+100), but flood upstream may reduce supply (-150).
    Conflicting signals suggest MODERATE confidence. No HITL escalation needed."
}
```

**Critical constraint:** The Synthesizer **does not change the numerical forecast**. It explains, attributes, flags conflicts, and recommends HITL escalation. The numerical forecast stays anchored to the base model's output.

---

## 4. Agent Roles and Boundaries

### Strict Separation of Concerns

| Agent | Domain | Touches Forecast? | Touches Features? | Touches Evidence? |
|-------|--------|-------------------|-------------------|-------------------|
| Ingestion | NLP | No | No | Yes (raw message → structured) |
| Local Seller | Knowledge | No | Yes (outputs structured signals) | Yes (reads Neo4j) |
| Central Research | Knowledge | No | Yes (outputs structured events) | Yes (reads news, EKG) |
| KG Feature | Graph | No | Yes (outputs graph features) | Yes (reads Neo4j) |
| Base Forecaster | Numerical | Yes (generates forecast) | Yes (consumes ALL features) | No |
| Residual Corrector | Numerical | Yes (adjusts forecast) | No | No |
| Synthesizer | Reasoning | No (explains only) | No | Yes (reviews all) |
| Router | Orchestration | No | No | Yes (reads confidence) |
| ACO Execution | Logistics | No | No | Yes (reads forecast) |

### Agent Communication Protocol

All agents communicate through **Postgres tables** (structured records), not through modified forecast values:

```
Ingestion Agent → local_signals table
Central Agent → central_findings, central_multipliers tables
KG Agent → (reads Neo4j, writes nothing — features computed in pipeline)
Base Forecaster → demand_forecasts table (p10/p50/p90)
Synthesizer → forecast_explanations table (attribution + reasoning)
Router → hitl_escalations table (if needed)
ACO Execution → fulfillment_queue table
```

This means:
- Every agent's output is **persistent, auditable, and replayable**
- No agent can modify another agent's output
- The full reasoning chain can be reconstructed from database records
- Historical agent outputs become **training features** for the base model (with real-demand targets)

---

## 5. Training Pipeline (Anti-Double-Echo)

### The Critical Rule

> **The base model NEVER trains on agent-adjusted targets.**

### Training Data Construction

```
FOR each training date:
  
  1. Features (X):
     - All numerical features (lags, calendar, SHOS)
     - All graph features (neighbor trends, affinity scores)
     - All agent signals FROM THE PAST (seller_confidence, event_severity, etc.)
       → These are lagged: use agent signals from t-7 for predicting t
       → This gives the model time to observe agent behavior before the target
  
  2. Target (y):
     - REAL demand quantity at date t
     - NEVER agent-adjusted
     - NEVER multiplied
     - If stockout detected → use ghost-demand-recovered qty (from IsolationForest + EM)
  
  3. Model learns:
     - "When seller_confidence was 0.85 last week, demand this week tends to be +12%"
     - "When flood_severity=0.65, demand drops 20% for 14 days"
     - These are CORRELATIONS learned from historical data, not agent assertions
```

### Three-Layer Defense Against Double Echo

```
Layer 1: Pristine Training Set
  - Base model trains on pre-agent data only
  - Agent signals are treated as TRAINING FEATURES, not target modifications
  - Target = real demand (never contaminated)

Layer 2: Residual Correction Model (Optional)
  - If agent signals are systematically biasing production forecasts:
  - Train separate LightGBM: predict(log(actual_base_model / actual_demand))
  - This captures agent "over-enthusiasm" patterns
  - Subtract residual_correction during inference
  - This is LLMForecaster / CorDP pattern

Layer 3: Counterfactual Holdout
  - 10% of nodes never receive agent adjustments
  - Monthly: compare forecast accuracy on holdout vs agent-influenced nodes
  - If holdout accuracy DEGRADES → Agent signals are contaminating → trigger alert
  - If holdout accuracy STAYS → Agent signals are genuinely informative → all clear
```

### Training Frequency

| Component | Frequency | Notes |
|-----------|-----------|-------|
| Base model full retrain | Weekly | With latest data + lagged agent signals |
| SHOS parameters | Weekly | EWMA alpha values per series |
| LightFM RecSys | Weekly | Node-product affinity scores |
| Residual correction model | Monthly | Only if double-echo monitor triggers |
| Graph features | Daily | Read from Neo4j (structural, changes slowly) |

---

## 6. Explainability: Every Forecast Has a Decomposition

### What the User Sees

```
Forecast for  →  Savar Bazar / Rice (5kg) on 2026-06-15

╔══════════════════════════════════════════════════════════════════╗
║  P50 Forecast: 1,247 units    P90 Forecast: 1,870 units         ║
║                                                                ║
║  CONTRIBUTION BREAKDOWN:                                        ║
║  ┌──────────────────────────────────────────────────────────┐   ║
║  │ Base trend (historical average)        1,100 units       │   ║
║  │ Calendar: Eid proximity (+18 days)       +200 units      │   ║
║  │ Local signal: seller_confidence=0.85     +100 units      │   ║
║  │ Central event: flood in Sylhet           -150 units      │   ║
║  │ Graph: neighbor trend                    -3 units        │   ║
║  ├──────────────────────────────────────────────────────────┤   ║
║  │ TOTAL                                    1,247 units    │   ║
║  └──────────────────────────────────────────────────────────┘   ║
║                                                                ║
║  CONFIDENCE: MODERATE                                           ║
║  ⚠ Conflicting signals detected:                                ║
║    - Local agent expects INCREASE (seller confidence: 0.85)     ║
║    - Central event expects DECREASE (flood severity: 0.65)      ║
║    → Manual review recommended if this exceeds threshold.       ║
║                                                                ║
║  EVIDENCE CHAIN:                                                ║
║  1. Seller request (2026-06-01): "demand increasing,            ║
║     need more rice stock"                                       ║
║     → confidence: 0.85, checked against historical accuracy     ║
║  2. News article (2026-06-01): "Flash floods in Sylhet"         ║
║     → severity: 0.65, confidence: 0.72                          ║
║     → 3 upazilas affected, 7-14 day recovery expected           ║
║  3. Historical flood impact (learning from data):               ║
║     → Previous floods caused 18-23% demand reduction            ║
║     for 10-14 days in affected districts                        ║
║  4. Graph: Savar is 180km from Sylhet, neighbor nodes          ║
║     show -3% trend → limited direct impact                      ║
║  5. Conclusion: Local demand increase likely, but supply        ║
║     chain disruption may reduce availability                    ║
╚══════════════════════════════════════════════════════════════════╝
```

### How Attribution Is Computed

**Not from a single model — from decomposition:**

1. **Base trend**: Run model with ALL features → full forecast. Run model with ONLY time-series features → base trend. Difference = contribution of non-temporal features.

2. **Calendar effect**: Run model with dual-calendar features set to their default/mean values. Full forecast − this = calendar contribution.

3. **Agent signal contributions**: Run model with each agent signal set to 0. Full forecast − this = each agent's contribution.

4. **Graph contribution**: Run model with graph features set to default (no neighbor, neutral affinity). Full forecast − this = graph contribution.

This is **SHAP-style feature attribution** applied at inference time. It's computationally feasible because LightGBM inference is O(log depth) per tree.

---

## 7. Comparison: Old vs New

| Aspect | Old Architecture (Multiplier) | New Architecture (Separation) |
|--------|------------------------------|------------------------------|
| Agent output | `multiplier = 0.5–3.0` | Structured signal vector (confidence, risk, request) |
| Forecast integration | `final = base × multiplier` | Agent signals are FEATURES → base model learns from them |
| Base model target | Real demand (sometimes contaminated by agent) | Pristine real demand ALWAYS |
| Double echo risk | High (inevitable) | Zero (by construction) |
| Double counting | High (both detect Eid) | Zero (base handles seasonality; agents add only NEW info) |
| Explainability | None | Full attribution breakdown per forecast |
| Agent training | Fine-tune on adjusted forecasts | No training; outputs are structured features |
| Historical audit | Can't tell what agents changed | Full evidence chain in database |
| HITL escalation | Can't detect conflicts | Synthesizer flags conflicting signals |
| Cold start | Multiplier doesn't help | Agent signals provide early features for new nodes |
| Migration | N/A — replace entirely | Phase in: add features, remove multiplier gradually |

---

## 8. Migration Path

### Phase 1: Instrument (Week 1)
- Add Synthesizer agent alongside existing multiplier (read-only)
- Begin recording structured agent outputs to database
- Start building attribution breakdowns (no user-facing, just for validation)
- No behavioral change to forecasts yet

### Phase 2: Feature-ize Agent Signals (Week 2-3)
- Add agent signal features to base model training (lagged)
- Verify: does the base model's accuracy improve when agent signals are included as features?
- Compare: forecasts WITH agent features vs WITHOUT agent features
- If accuracy improves → agent signals are genuinely informative. Proceed.
- If accuracy degrades → agent signals are noise. Fix signal quality before proceeding.

### Phase 3: Phase Out Multiplier (Week 3-4)
- Change Synthesizer from read-only to read-advise
- Run BOTH old pipeline (with multiplier) and new pipeline (without multiplier)
- Compare on counterfactual holdout (10% of nodes)
- When new pipeline consistently matches or beats old pipeline → switch

### Phase 4: Post-Migration Cleanup (Week 4+)
- Remove multiplier code paths
- Retrain base model on FULL pristine data (including agent signals as features)
- Deploy Synthesizer explanations to user-facing dashboard
- Set up double-echo monitoring with counterfactual holdout

---

## 9. References from Research

### Agent-Augmented Forecasting (Separation of Concerns)
1. EventCast (2025). "Hybrid Demand Forecasting in E-Commerce with LLM-Based Event Knowledge." arXiv 2602.07695. Deployed March 2025, 4 countries. — *Dual-tower: LLM extracts event knowledge, separate numerical model forecasts.*
2. Nexus (2026). "An Agentic Framework for Time Series Forecasting." arXiv 2605.14389. — *Macro + Micro + Synthesizer agents with explicit reasoning traces.*
3. LLMForecaster (2024). Amazon, arXiv 2412.02525. — *Predicts log(actual/forecast) as residual correction. Frozen base model.*

### Forecast Correction (Not Generation)
4. CorDP (2025). "Direct Prompting for Forecast Correction." arXiv 2508.09904. — *25-50% CRPS improvement. LLM corrects where base model misses context.*
5. FLAIRR-TS (2025). EMNLP Findings. — *Iterative prompt refinement at test time. Human-readable all steps.*

### LLM as Orchestrator (Not Forecaster)
6. TSOrchestra (2025). ICLR/EMNLP. — *LLM as intelligent judge over ensemble weights. SHAP-based causal explanations.*
7. TimeCopilot (2025). — *First open-source agentic TSF framework. LLM orchestrates pipeline, never forecasts directly.*
8. TimeSeriesScientist (2025). arXiv 2510.01538. — *Curator + Planner + Forecaster + Reporter agents. White-box forecasting.*

### Evidence-Based Reasoning (Not Numerical)
9. TS-Agent (2025). arXiv 2510.07432. — *LLM strictly for evidence-based reasoning. All numerical work done by analytical tools.*
10. Helicase (2026). arXiv 2605.26835. — *Autonomous KG construction for supply chain discovery. Per-fact uncertainty.*

### Model Collapse / Double Echo (Why Multipliers Fail)
11. Shumailov et al. (2024). "AI models collapse when trained on recursively generated data." Nature, 631, 755-759.
12. Self-Consuming Training Loops (2023). arXiv 2311.16822. — *Accumulation prevents collapse, replacement causes it.*

### Supply Chain Graph ML
13. SupplyGraph (2024). Wasi et al. arXiv 2401.15299. — *Benchmark from leading BD FMCG company. GAT beats MLP for demand forecasting.*
14. Causal GAT-LSTM (2026). J. Intelligent Manufacturing. — *12.27% RMSE reduction via causal regularization.*
15. GraphDeepAR (2024). arXiv 2401.13096. — *GNN encoder + DeepAR decoder. Probabilistic forecasts.*
