# Problem Framing — Demand Forecasting for a 3-Tier Reseller Network

## The Business Model

We are a Bangladesh-wide e-commerce platform. We don't own inventory. We connect three tiers of independent resellers with suppliers (sellers).

### The actors

| Actor | What they do | How they make money | Count |
|-------|-------------|--------------------|-------|
| **Seller** | Produces or sources products. Contracts with us to supply at an agreed price. | Sells to district resellers at a markup over their cost | Unknown (suppliers) |
| **District reseller** | Buys in bulk from sellers. Distributes to upazila resellers in their district. | Buys low from seller, sells higher to upazila | 64 (one per district) |
| **Upazila reseller** | Buys from their district reseller. Distributes to local resellers in their upazila. | Buys from district, sells higher to local | 495 (one per upazila) |
| **Local reseller** | Buys from their upazila reseller. Sells to end customers. | Buys from upazila, sells to customer | Many per upazila |
| **End customer** | Orders products on our platform. Gets delivery from the nearest local reseller. | N/A — they pay for goods | Millions |
| **Us (the platform)** | We contract with sellers for supply. We forecast demand across the network. We route stock through the hierarchy. We take a platform fee. | Platform fee on each transaction | 1 |

### Stock flow

```
[Seller] ──→ [District reseller (64)] ──→ [Upazila reseller (495)] ──→ [Local reseller (many)] ──→ [Customer]
   ↑              ↑                            ↑                           ↑
sells to      buys from seller,            buys from district,         buys from upazila,
            sells to upazila             sells to local             sells to customer
```

**Rules:**
- Stock flows only one direction: down the hierarchy
- No trading between nodes at the same tier (district cannot sell to another district, upazila cannot sell to another upazila, local cannot sell to another local)
- Each reseller is an independent business partner, not an employee
- Each tier marks up the price — everyone makes margin

### Surplus and deficit: everything flows through district

When a local reseller has surplus and another local reseller has deficit, **the stock route goes through district** — even if both are in the same upazila.

```
Surplus: [Local A] → [Upazila] → [District]
Deficit: [District] → [Upazila] → [Local B]
```

Why not just redistribute within the upazila? Two reasons:
1. **District-centric logistics** — the district has the trucks, warehouse space, and logistics infrastructure to handle bulk redistribution. Many products are bulk items, and it's more efficient to manage at district level.
2. **Consolidation** — surplus returns to district where it can be reallocated to any deficit upazila, not just the one it came from. This gives more flexibility.

Even for returns/excess, "local everything slowly goes to district, from there to other places."

This means the **request flow** (upward) and **stock flow** (downward) are separate:

```
REQUEST FLOW (upward):
[Local] demands/requests → [Upazila] aggregates → [District] contracts with sellers

STOCK FLOW (downward):
[Seller] → [District] → [Upazila] → [Local]
```

### The scope of our forecasting

We forecast demand **only at the upazila level** (495 nodes). Not district level. Not local level.

- The upazila forecast determines how much each upazila needs for the next period
- This aggregates up to tell the district how much to procure from sellers
- This disaggregates down (via agents) to guide each local reseller's stock level
- The district handles logistics; the upazila is the forecasting unit

### How we make money

We don't own the products. We don't take inventory risk. We provide:
- **Demand forecasting** — tells sellers how much to produce, tells resellers what to stock
- **Routing coordination** — organizes the hierarchical flow so products arrive where they're needed
- **Platform & trust** — customers trust our platform because we ensure product quality, transparent pricing, and reliable delivery through the reseller network
- **Payment & logistics** — we handle the transaction layer

Our revenue = platform fee on each transaction along the chain.

### The cost advantage

Without this system, every customer order ships individually from a central warehouse → long distance, high per-item shipping cost.

With this system:
1. Sellers ship in bulk to district (1 truckload, ৳0.5/kg)
2. District ships in bulk to upazila (1 truckload per upazila, ৳0.5/kg)
3. Upazila distributes to local resellers (short distance, low cost)
4. Local reseller delivers to customer (last mile, ৳15/parcel)

The per-item shipping cost drops dramatically because the long-distance leg is bulk, and the last-mile leg is short. Customers get products faster and cheaper.

---

## The Decision the Forecast Informs

### Single forecasting unit: the upazila

We forecast only at the upazila level (495 nodes). All decisions flow from this:

1. **Total procurement**: Sum of all upazila forecasts = total quantity to contract with sellers
2. **District-level allocation**: Each district gets the sum of its constituent upazila forecasts from sellers
3. **Upazila-level stocking**: Each upazila gets its forecasted quantity from its district
4. **Local-level guidance**: Each local reseller gets a recommended share of their upazila's forecast (handled by local agent)

### What drives the forecast

The forecast for upazila U, product P, period T is driven by:

**Top-down (from the platform):**
- Historical demand patterns
- National events (Eid, cyclone, Ramadan)
- Product trends and seasonality

**Bottom-up (from local resellers):**
- Stock requests flowing upward: local resellers request stock through an LLM agent
- These requests aggregate at the upazila level and inform the upazila forecast
- Many local resellers send requests daily — not just occasional signals

### The trade-off

| Outcome | What happens |
|---------|-------------|
| **Shortage** (under-forecast / under-allocate) | A reseller runs out of stock. Customers in that area can't buy. They go to a competitor. Reseller loses revenue. We lose platform fees. Trust erodes. |
| **Surplus** (over-forecast / over-allocate) | A reseller has excess stock. It flows back to district and gets rerouted to deficit areas next cycle. Capital is tied up temporarily, but no waste. |

Per the user: "shortage is kinda bad." The penalty is asymmetric — shortage hurts more than surplus.

---

## The Object: What We're Forecasting

### Target variable

For each (upazila, product, time period):

> **Upazila demand** = the total quantity of a product that local resellers in that upazila will need to sell to end customers during that period, assuming stock is available.

This is NOT:
- District-level demand (we don't forecast at district level — district is a logistics hub)
- Local reseller demand individually (they're aggregated into the upazila forecast)
- Raw sales data (censored by stockouts — if a local reseller ran out, we see artificially low demand for the upazila)

It IS the **total need across all local resellers in an upazila**, which determines how much stock the upazila receives from district.

### The practical cycle

1. **Upazila-level demand forecasting** (our job) — predicts total demand per upazila for next period
2. **Platform contracts with sellers** for the aggregate quantity (sum of all upazila forecasts)
3. **Sellers deliver** to district resellers
4. **District allocates** to upazila resellers based on forecast
5. **Local reseller agent** (we design this) helps each local reseller:
   - See their recommended stock level (their share of upazila forecast)
   - Request stock upward (flows: Local → Upazila → District)
   - Report surplus (flows: Local → Upazila → District → elsewhere)
6. **Local resellers sell** to end customers
7. **Forecast updates for the next period** incorporating local reseller request patterns

### Why upazila-level only?

- District: logistics hub, not a demand node. Products pass through but aren't "consumed" there.
- Local: too many, too granular, too thin data. Aggregating to upazila gives enough signal density.
- Upazila: right balance. 495 nodes is manageable. Each has enough resellers to show stable demand patterns. Each is distinct enough to need its own forecast.

---

## The Local Reseller Agent (What We Need to Design)

### Why an agent?

Each local reseller is an independent business owner. They know their customers and their local market, but they don't have visibility into:
- The upazila-wide demand forecast
- Other local resellers' stock levels
- Upcoming national events that affect demand
- Historical patterns of their own demand

The agent bridges this gap. It helps the local reseller make better stock decisions.

### What the agent does

The local reseller agent is an LLM-powered system that:

**1. Guides stock requests (upward)**

The local reseller tells the agent "I need more rice." The agent:
- Checks their current stock level
- Checks their recent sales rate
- Checks the upazila forecast for the next period
- Recommends a quantity: "Based on your sales of 50kg/day and the Eid surge forecast, you should request 350kg for next week"
- The reseller approves or adjusts → request flows up: Local → Upazila → District

**2. Reports surplus (upward)**

The local reseller tells the agent "I have too much rice." The agent:
- Checks their current stock vs forecast vs expiry
- Recommends returning X kg
- Surplus report flows up: Local → Upazila → District
- District reallocates to another upazila that needs it

**3. Contextual guidance**

The agent proactively informs the local reseller:
- "Demand for rice is expected to spike 40% next week due to Eid in your area"
- "Your rice sales have been growing 10% month-over-month — consider increasing your standing order"
- "The upazila forecast for next period shows 5,000kg total. Your typical share is 8%. That's 400kg. Your current stock is 100kg. You should request ~300kg."

**4. Aggregation and consistency checking**

The agent doesn't just serve one local reseller in isolation. It sees (anonymized) patterns across the upazila:
- If 15 out of 20 local resellers in the upazila are all requesting 20% more rice, that's a genuine demand signal
- If only 1 out of 20 is requesting a 200% increase, that's likely individual noise

### Request flow architecture

```
[Local Reseller] ←→ [Local Agent] → request → [Upazila System]
                                                    ↓
                                            aggregates all local requests
                                                    ↓
                                         compares vs upazila forecast
                                         if requests > forecast: flag for district
                                         if requests < forecast: check for surplus
                                                    ↓
                                        [District System] → procures from sellers
```

### What the agent does NOT do

- It does NOT forecast (that's the upazila-level model's job)
- It does NOT route stock (the hierarchical flow does that)
- It does NOT set prices (resellers set their own margins)
- It does NOT replace the reseller's judgment (the reseller approves every request)

The agent is a **decision-support layer** that connects the local reseller's ground-truth knowledge with the system's data-driven forecast.

---

---

## Signal Sources

### 1. Historical transaction data
- What upazila resellers have bought from their district (historical upazila-level demand)
- What local resellers have bought from their upazila (can be aggregated up)
- What end customers have bought from local resellers (if captured through the platform)
- Censored by stockouts — if a reseller ran out, we see artificially low downstream demand

### 2. Local reseller agent signals (bottom-up, structured)
- Local resellers request stock through the LLM agent. The agent produces structured outputs:
  - `{local_id, product_id, requested_qty, current_stock, sales_rate, confidence, rationale}`
- Many such requests daily from many local resellers across 495 upazilas
- These aggregate at the upazila level: "total requests for rice in Savar this week = 3,200kg"
- The agent also validates requests against forecasts before they flow upward — flagging outliers
- Valuable real-time signal. Noisy (resellers may inflate), but the agent adds a consistency layer

### 3. Central research signals (top-down)
- National events that affect demand patterns:
  - **Holidays**: Eid (two per year, lunar), Pahela Baishakh (April 14), Ramadan
  - **Weather**: Cyclones, floods (very common in Bangladesh), heat waves
  - **Economic**: Price changes, supply disruptions, festivals
- Gathered from: BD news, BMD (Bangladesh Meteorological Department) API, BBS reports
- These are infrequent but high-impact — a cyclone can double rice demand in affected upazilas

### 4. RecSys / product affinity signals
- Patterns: "upazilas with high rice demand also have high oil demand," "Dhaka upazilas prefer brand X, Chittagong prefers brand Y"
- Helps cross-predict demand for related products
- Helps cold-start (new products, new upazilas with thin history)

---

## The Upazila Understanding Requirement

We need to understand each upazila as a distinct market because:

**Each upazila has its own demand personality:**
- Some upazilas spike 3× during Eid; others only 1.5×
- Some upazilas over-index on rice; others on dried fish or electronics
- Some upazilas are growing fast; others are stable or declining

**The upazila reseller is an independent business:**
- Their ordering behavior matters — do they order early or late? Do they over-order or under-order?
- Their reliability as a signal source varies — some are accurate reporters, others consistently inflate
- Their customer base is unique — urban upazilas have different demand patterns than rural ones

**The forecast must be explainable per upazila:**
- The district reseller and upazila reseller both need to trust the allocation. "You're getting 500kg because: baseline 300kg + Eid +150kg + your local resellers' requests +50kg" is actionable and verifiable.
- When the forecast is wrong, we need to trace which assumption failed — was the baseline wrong? Did we miss a local event? Did a reseller's signal mislead us?

**Output per upazila should be decomposable:**
```
upazila_forecast = district_baseline_share
                 + upazila_deviation (why this upazila differs from district avg)
                 + holiday_effect
                 + event_effect
                 + local_reseller_signal_effect
                 + recsys_affinity_effect
```
Each component traceable to a source.

---

## System Boundaries

### In scope
- Demand forecasting for each node in the 3-tier network
- Aggregation: local → upazila → district → total (for seller contracting)
- Allocation guidance: how much should each downstream node get?
- Signal ingestion: local reseller requests (bottom-up), central research (top-down)
- Quantile forecasts (p10/p50/p90) — because shortage penalty ≠ surplus penalty
- The forecast must work with thin data (some upazilas are new, some products are new)

### Future scope (not yet)
- P2P trading between nodes (currently prohibited — hierarchical only)
- Automated pricing (currently determined by reseller margins)
- Seller-side forecasting (predicting seller production capacity)

### What the forecast does NOT do
- It doesn't tell sellers what to produce (that's their business)
- It doesn't set prices (resellers set their own margins)
- It doesn't fulfill orders (the hierarchical flow does)
- It doesn't replace local reseller judgment (their requests are inputs, not outputs)

---

## Actors and Incentives

| Actor | Role | Incentive | Signal they produce |
|-------|------|-----------|--------------------|
| End customer | Buys from local reseller | Fast delivery, low price | Purchase history (clean) |
| Local reseller | Sells to customers, requests stock via agent | Never stock out, maximize sales | Agent-validated stock requests (structured) |
| Local reseller agent | Guides stock requests, validates vs forecast, aggregates upward | Accurate requests, minimal noise | Structured `{local_id, product, qty, stock, confidence}` |
| Upazila reseller | Sells to local, buys from district | Match supply to local demand | Receives aggregated local requests; can add their own signal |
| District reseller | Sells to upazila, buys from seller | Smooth flow, minimize surplus | Allocation decisions, procurement orders |
| Seller | Supplies products to district | Predictable orders, fair price | Production capacity data |
| Platform (us) | Forecasts upazila demand, coordinates flow, takes fee | Maximize transactions, minimize stockouts | Upazila-level forecast |

---

## Success Criteria

The system works when:

1. **Stockout rate < 5%** — at least 95% of periods, resellers at all tiers have sufficient stock

2. **Surplus reroute cost is manageable** — surplus at one node can be redirected to a deficit node in the next cycle without significant loss

3. **Forecast beats baseline** — more accurate than: (a) same period last year, (b) simple moving average, (c) equal distribution across nodes at the same tier

4. **Per-upazila understanding** — for any upazila, we can decompose the forecast: "why this number?" with clear attribution to baseline, holiday, event, local signals, and recsys signals

5. **Local reseller signals improve the forecast** — nodes whose resellers actively send signals have lower stockout rates than nodes whose resellers don't

6. **Freshness** — the forecast incorporates a significant event (cyclone warning, large reseller request cluster) within the same day, not days later

---

## Constraints

| Constraint | Implication |
|------------|-------------|
| **No inventory ownership** | We don't take financial risk from surplus, but we lose platform revenue from shortages |
| **Hierarchical flow only** | No cross-node rebalancing at same tier — allocation must be right the first time |
| **Thin data** | Many upazilas and local resellers have short histories — cold start is the norm |
| **Infrastructure** | VPS (Oracle ARM / Hetzner), no GPU, Docker Compose |
| **Latency** | Same-day signals must update forecasts within minutes, not hours |
| **Language** | Bengali voice messages from local resellers, English news for central research |
| **LLM cost** | Free tier only (Groq, llama-3.1-8b-instant) |
| **Scale** | 64 districts × 495 upazilas × many local resellers × ~100 products |

---

## The Core Problem Statement

> **Given** a 3-tier reseller network (64 districts, 495 upazilas, many local resellers) through which products flow hierarchically from sellers to end customers — with the rule that all surplus/deficit flows through district (even within the same upazila),
>
> And **given** four signal sources: historical upazila-level transactions (censored by stockouts), local reseller requests submitted through an LLM agent (structured, many per day, sanity-checked), central research (weather, holidays, news), and product affinity patterns,
>
> **Predict** the quantity of each product that each upazila needs over the next period (week/month),
>
> **Such that** (a) the platform can contract with sellers for the right total quantity, (b) district can allocate correctly to each upazila, (c) the local reseller agent can guide each local reseller's stock requests against their share of the upazila forecast, and (d) stockouts are minimized at every tier,
>
> **While** producing decomposable, explainable forecasts per upazila so that resellers trust the allocation and can verify it against their local reality,
>
> **And** the local reseller agent uses the forecast to validate requests — flagging outliers, detecting genuine demand surges from clusters of requests, and guiding surplus back upward through the hierarchy,
>
> **And** updating the forecast within the same day when a significant signal (cyclone, cluster of reseller requests) arrives,
>
> **Without** falling into the stockout-censoring trap (where past shortages produce artificially low demand estimates, leading to systematic under-allocation of stock to that upazila).
