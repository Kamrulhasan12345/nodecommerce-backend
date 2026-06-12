# Synthetic Bangladesh Data Generation

Goal: Generate 2 years (104 weeks) of realistic, **messy** Bangladesh demand data for the 3‑tier reseller network.

## Approach

We build layer by layer:

| Step | Layer | Description | File |
|------|-------|-------------|------|
| 1 | **Nodes** | Divisions, districts, upazilas, local resellers, sellers | `01_nodes.yaml` |
| 2 | **Products** | Real BD product catalogue with categories | `02_products.yaml` |
| 3 | **Customers** | End customers per upazila | `03_customers.yaml` |
| 4 | **Calendar & Events** | BD holidays, weather, disruptions, economic events | `04_events.yaml` |
| 5 | **Seasonal Patterns** | Per‑product demand curves tied to calendar | `05_seasonal_patterns.yaml` |
| 6 | **Reseller Behaviour** | Ordering patterns, over‑ordering, under‑ordering, gaming | `06_reseller_behaviour.yaml` |
| 7 | **Stockouts & Censoring** | When and why censoring occurs | `07_stockouts.yaml` |
| 8 | **Agent Signals** | Both structured and free‑text rationales | `08_agent_signals.yaml` |
| 9 | **Transactions** | Full ×‑hour ticks of sale + transfer txns | `09_transactions.yaml` |
| 10 | **External Events (KG)** | Central research agent findings → EKG nodes | `10_ekg_events.yaml` |
| 11 | **Generation Script** | Python script that composes all layers → CSVs | `11_generate.py` |

## Messiness principles

- **Missing data**: Some upazilas have gaps (flood weeks, hartal weeks where no data recorded)
- **Stockout censoring**: Sales drop to zero → demand is underestimated
- **Reseller gaming**: Some local resellers systematically over‑request
- **Inconsistent prices**: Price spikes during shortages, price wars during surplus
- **Late reporting**: Transfers logged days after actual movement
- **New nodes**: Some upazilas / products appear mid‑dataset (cold start)
- **Churn**: Some local resellers go out of business mid‑series
- **Duplicate / conflicting agent signals**: Two local resellers in same upazila report opposite conditions
- **LLM hallucination in events**: Some EKG events have low confidence or wrong affected regions
- **Lunar drift**: Eid dates shift yearly; new products appear around Eid

---

*(This folder will contain one file per layer as we build them together.)*
