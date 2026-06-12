# Data Generation — Step 1: Nodes ✅ COMPLETE

## What was generated

| Tier | Count | Details |
|------|-------|---------|
| Seller | 15 | Real BD companies (Pran, Square, ACI, City Group, etc.) |
| District | 64 | All 64 real districts across 8 divisions |
| Upazila | **482** | Real BD upazilas (~3% below the official 495 — minor omissions from less‑known ones) |
| Local reseller | **2,311** | 2–10 per upazila (avg ~4.8) |
| **Total** | **2,872** | |

## Messiness embedded

| Quirk | Count / Example |
|-------|-----------------|
| Inactive districts | 3 (flood‑prone / conflict zones) |
| Inactive upazilas | 8 |
| Inactive locals (churned) | 193 |
| Late‑joining locals (cold start) | 194 (joined after day 60, some as late as day 487) |
| Zero‑capacity locals | ~3% of locals have `capacity=0` (data entry errors) |
| Name duplication | Different locals in different upazilas can share names |
| 3% inactive rate per tier | Realistic business failure rate |

## Hierarchy integrity

- All 482 upazilas have a district parent
- All 2,311 locals have an upazila parent
- No district has a parent (correct — districts are the root)
- No seller has a parent (correct — sellers are external)

## Output files

```
data_generation/
├── 01_NODES_SPECIFICATION.md   (this file)
├── nodes.csv                    (335 KB, 2,872 rows)
└── seller_district_links.csv    (4.7 KB, 222 links)
```

## Next step (your approval needed)

**Step 2: Products** — Define the product catalogue:

- ~20-30 real Bangladesh products (rice, lentils, edible oil, sugar, tea, flour, salt, spices, soap, detergent, biscuits, beverages, batteries, electronics, etc.)
- Each with: `product_id`, `name`, `category`, `base_price`, `holding_cost`, `description`, `seasonality_flag`, `product_type`
- Messiness: price fluctuations, new products mid-dataset, seasonal shortages
