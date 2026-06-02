# ML Agent Prompt: Demand Forecasting Pipeline Design

Design a demand forecasting pipeline from scratch. No prior implementation exists — this is a greenfield design based on the business context and raw data described below. Do not reference any existing code, models, or architecture.

---

## Business Context

A Bangladesh-wide digital marketplace connecting local sellers (wholesalers, retailers, distributors, warehouses) across the country. The marketplace matches supply with demand through a multi-agent orchestration system.

**Scale:**
- 64 districts, ~495 upazilas/subdistricts
- Thousands of seller nodes (1–20 per upazila)
- 10,000+ SKUs across categories: grain, vegetable, fish, meat, dairy, oil, other
- Node types: wholesaler, retailer, distributor, warehouse

**Bangladesh-specific dynamics the model must handle automatically (no hardcoded features):**
- Lunar calendar events that shift ~11 days yearly (affect demand significantly)
- Harvest cycles and monsoon seasons affecting supply
- Regional flood/cyclone disruptions
- The model should learn these patterns from data, not from manually engineered feature flags

**Infrastructure:**
- GPU available for training and inference
- Docker Compose on Linux VPS
- Python ecosystem

**This forecast feeds into a multi-agent orchestration system:**
- Local agents request adjustments based on ground-truth signals
- A central research agent detects macro events and proposes multipliers
- The forecast acts as the baseline that these agents can adjust
- An LLM-powered matching/routing system uses the forecast to allocate supply
- The model must be robust to the "double echo" problem: if LLM agents influence demand and the model trains on agent-influenced data, the model may learn to predict the agents' adjustments rather than real demand. The pipeline design must break this feedback loop.

---

## Raw Data Available

All data resides in a PostgreSQL database. Below is the schema of every raw table available.

### `transactions`
Historical sales record.
| Column | Type | Description |
|---|---|---|
| txn_id | String (PK) | Unique transaction ID |
| seller_node_id | String (FK→nodes) | Selling node |
| buyer_node_id | String (FK→nodes, nullable) | Buying node (if known) |
| product_id | String (FK→products) | SKU sold |
| quantity | Float | Quantity sold |
| unit_price | Float | Price per unit at time of sale |
| txn_date | DateTime | When the sale occurred |

### `behavioral_events`
User browsing and interaction data from the digital marketplace platform.
| Column | Type | Description |
|---|---|---|
| event_id | String (PK) | Unique event ID |
| user_id | String | User who performed the action |
| node_id | String (FK→nodes) | Node the user was interacting with |
| product_id | String (FK→products) | Product involved |
| action | String | Action type (view, search, add_to_cart, request_quote, etc.) |
| event_date | DateTime | When the event occurred |

### `nodes`
Every seller node across Bangladesh.
| Column | Type | Description |
|---|---|---|
| node_id | String (PK) | Unique node identifier |
| name | String | Display name |
| node_type | String | wholesaler / retailer / distributor / warehouse |
| city | String (nullable) | City name |
| district | String (nullable) | District name |
| location | String (nullable) | Geometry/coordinates |
| capacity | Float (nullable) | Storage or throughput capacity |

### `products`
Every SKU available on the platform.
| Column | Type | Description |
|---|---|---|
| product_id | String (PK) | Unique SKU ID |
| name | String | Product name |
| category | String (nullable) | Product category |
| base_price | Float | Typical base price |
| holding_cost | Float | Cost to hold per unit |

### `delivery_costs`
Logistics cost matrix between nodes.
| Column | Type | Description |
|---|---|---|
| from_node_id | String (FK→nodes) | Origin node |
| to_node_id | String (FK→nodes) | Destination node |
| cost_per_unit | Float | Cost to ship one unit |
| avg_days | Float | Average delivery days |
| distance_km | Float | Distance between nodes |

### `inventory_state`
Periodic inventory snapshots per node per SKU.
| Column | Type | Description |
|---|---|---|
| node_id | String (FK→nodes) | Node identifier |
| product_id | String (FK→products) | SKU identifier |
| current_stock | Float | Quantity in stock |
| last_updated | DateTime | Snapshot timestamp |

### `external_events`
Scraped news and event data about external factors affecting demand/supply.
| Column | Type | Description |
|---|---|---|
| event_id | String (PK) | Unique event ID |
| source_url | String (nullable) | URL of source |
| title | String | Event title |
| content | String | Full text content |
| event_type | String | Type (flood, cyclone, price_shock, festival, etc.) |
| affected_nodes | JSON (nullable) | Array of affected node IDs (if known) |
| start_date | DateTime (nullable) | When the event starts |
| end_date | DateTime (nullable) | When the event ends |

---

## Output Required

For every `(node_id, product_id, forecast_date)` triple, produce one number:

**`p90_demand_forecast: Float`** — The P90 (90th percentile) demand quantity for that node-SKU on that date, for a configurable horizon (1–14 days ahead).

---

## Key Challenges to Solve

1. **Sparsity** — Most node-SKU pairs have zero or very few historical transactions. Many are sell-occasionally, not sell-every-day. The model must handle intermittent demand without collapsing to zero.

2. **Cold start** — New nodes join the platform and new SKUs are listed constantly with zero history. The model must produce a reasonable forecast from node-level and product-level meta-features alone.

3. **Personalization per node** — Each of the ~495 upazilas and thousands of nodes has unique demand patterns based on local demographics, competing sellers, purchasing power, and cultural preferences. One-size-fits-all district-level forecasts are too coarse; the model must capture node-level individuality while sharing statistical strength across nodes.

4. **Bangladesh-wide single model** — Despite personalization, this is one model serving the entire country. Per-node models don't scale to thousands of nodes with sparse data. The architecture must share information across nodes while producing node-specific outputs.

5. **Double echo problem** — The multi-agent system produces LLM-generated signals (local seller requests, central event multipliers) that downstream agents use to adjust forecasts. If these adjusted forecasts become training data, the model learns to predict the agents' behavior instead of real demand. The pipeline must prevent this feedback loop. Consider solutions like: training on pre-adjustment data only, using agent adjustments as separate exogenous inputs that the model doesn't try to replicate, or maintaining a pristine holdout set that never receives agent adjustments.

6. **Lunar calendar seasonality** — Ramadan, Eid, and other Islamic calendar events shift ~11 days earlier each year relative to the Gregorian calendar. The model must learn this shifting seasonality pattern, not memorize fixed dates. Common approaches (fixed date features, hardcoded holiday flags) break under this shift.

7. **External shock incorporation** — Floods, cyclones, and price shocks dramatically affect demand. Raw text from `external_events` could help. GraphRAG or other retrieval-augmented approaches over the knowledge graph (nodes, products, events) may be relevant.

8. **Geographic coherence** — Demand in nearby upazilas and within the same district should be consistent. A node in central Dhaka and one in rural Sylhet should not receive the same forecast. The model must encode geographic structure.

---

## What to Deliver

Design the full pipeline with specifics:

1. **Feature engineering** — What features do you extract from the raw tables above? How do you encode time, geography, product relationships, and behavioral signals? How do you handle the lunar calendar shift without hardcoded dates?

2. **Model architecture** — What specific model architecture do you choose? Why is it right for this problem (Bangladesh-wide, thousands of nodes, sparse, GPU-capable, personally per node)? Be specific about algorithms, not generic descriptions. Consider: hierarchical models, probabilistic models, transformer-based time series, graph neural networks, transfer learning / meta-learning for cold start, etc.

3. **Double echo mitigation** — How does the pipeline prevent the model from learning agent-influenced patterns? Where in the training pipeline do you break the feedback loop?

4. **Sparsity & cold start handling** — How does the model produce meaningful forecasts for node-SKU pairs with few or zero transactions? How does it share information across similar nodes and products?

5. **Uncertainty quantification** — How do you produce a P90 forecast with calibrated uncertainty? How do you know when the model is too uncertain and should fall back?

6. **GraphRAG & external signals** — How, if at all, would you incorporate the external events text and the graph structure (node proximity, product relationships) into the forecasting pipeline?

7. **Training & inference pipeline** — How do you train (frequency, data splits, validation strategy)? How do you serve daily forecasts at scale within hours on GPU? What's the fallback when the model refuses or produces unreliable output?

8. **Trade-offs** — What approaches did you consider and reject? Why is your design right for THIS specific set of constraints (Bangladesh FMCG, GPU-capable, multi-agent orchestration, personalization at scale)?
