# Investor Dashboard — Implementation Plan

## Goal
A stunning, real-time map of Bangladesh showing demand surplus/shortage per upazila,
with drill-down into per-seller inventory. Designed for a 3-minute investor pitch.

---

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│                  Browser (single HTML file)               │
│   React 18 + Leaflet + Chart.js (CDN, no build step)     │
│                                                          │
│   ┌─────────────────────────┐  ┌──────────────────────┐  │
│   │   Bangladesh Map         │  │  Side Panel           │  │
│   │   (495 upazilas colored  │  │  (upazila drill-down) │  │
│   │    by surplus/deficit)   │  │  → Seller inventory   │  │
│   └─────────────────────────┘  │  → Product filter      │  │
│                                └──────────────────────┘  │
└────────────────────────┬─────────────────────────────────┘
                         │ fetch()
                         ▼
┌──────────────────────────────────────────────────────────┐
│               FastAPI  v3  Dashboard  Endpoints           │
│                                                          │
│  GET /api/v1/dashboard/map?product_id=rice               │
│    → GeoJSON FeatureCollection: upazilas + surplus data  │
│                                                          │
│  GET /api/v1/dashboard/upazila/{id}/inventory            │
│    → Seller stock + sales_rate + forecast per product    │
│                                                          │
│  GET /api/v1/dashboard/products                          │
│    → Product list for filter dropdown                    │
└────────────────────────┬─────────────────────────────────┘
                         │ SQL
                         ▼
┌──────────────────────────────────────────────────────────┐
│                     PostgreSQL                             │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────────┐  │
│  │ DemandForecast│  │ InventoryState│  │ Nodes           │  │
│  │ upazila_id    │  │ node_id       │  │ node_id, name   │  │
│  │ product_id    │  │ product_id    │  │ district,       │  │
│  │ period        │  │ current_stock │  │ upazila_id      │  │
│  │ F_P50, F_P75  │  │ sales_rate    │  │ (one node per   │  │
│  │ agent_adj     │  │ last_updated  │  │  upazila)       │  │
│  │ active_events │  └──────────────┘  └────────────────┘  │
│  └──────────────┘                                         │
└──────────────────────────────────────────────────────────┘
```

---

## Phase 1 — Data: GeoJSON boundaries (1 hour)

### Source
- Use the `bangladesh-upazila.geojson` from OSM/Boundary data
- Contains 495 upazila polygons with `id` field matching our `upazila_id`
- Serve as a static file; bundled with the dashboard HTML

### Fallback if no GeoJSON file is available
- Store upazila centroid lat/lon in the `nodes` table (`location` column)
- Fall back to a circle-marker map (each upazila = dot) — less polished but works

### Data loading
- GeoJSON file hosted at `/static/bangladesh-upazila.geojson`
- Frontend loads it via `fetch()`, merges with API surplus data by `upazila_id`

---

## Phase 2 — Backend: New v3 dashboard endpoints (2 hours)

### File: `packages/api/src/api/routers/dashboard_v3.py`

### Endpoint 1: `GET /api/v1/dashboard/map?product_id=rice`

Returns GeoJSON FeatureCollection — each feature is a `nodes` row matched with
the latest `DemandForecast` for the given product.

**Response shape:**
```json
{
  "type": "FeatureCollection",
  "features": [
    {
      "type": "Feature",
      "geometry": null,
      "properties": {
        "upazila_id": "309395",
        "name": "Tangail Sadar",
        "district": "Tangail",
        "F_P50": 4850.0,
        "F_P75": 5820.0,
        "IW": 0.35,
        "current_stock": 3200.0,
        "surplus_deficit": -1650.0,
        "stockout_days": 5.3,
        "agent_adjustment": 0.12,
        "active_events": ["flood"],
        "is_cold_start": false,
        "model_version": "v3.1"
      }
    }
  ]
}
```

**SQL:**
```sql
SELECT n.upazila_id, n.name, n.district,
       df.F_P50, df.F_P75, df.IW, df.agent_adjustment,
       df.active_events, df.is_cold_start, df.model_version,
       inv.current_stock
FROM nodes n
LEFT JOIN (
    SELECT upazila_id, F_P50, F_P75, IW, agent_adjustment,
           active_events, is_cold_start, model_version,
           ROW_NUMBER() OVER (
               PARTITION BY upazila_id ORDER BY period DESC
           ) AS rn
    FROM demand_forecasts
    WHERE product_id = :product_id
) df ON n.upazila_id = df.upazila_id AND df.rn = 1
LEFT JOIN (
    SELECT node_id, SUM(current_stock) AS current_stock
    FROM inventory_state
    GROUP BY node_id
) inv ON n.node_id = inv.node_id
WHERE n.upazila_id IS NOT NULL
  AND n.is_active = true
ORDER BY n.name
```

### Endpoint 2: `GET /api/v1/dashboard/upazila/{upazila_id}/inventory?product_id=rice`

Returns all inventory entries for the upazila + latest forecast per product.

**Response shape:**
```json
{
  "upazila_id": "309395",
  "name": "Tangail Sadar",
  "district": "Tangail",
  "inventory": [
    {
      "product_id": "rice",
      "product_name": "Rice (coarse)",
      "current_stock": 1200.0,
      "safety_factor": 1.15,
      "sales_rate": 85.0,
      "F_P50": 1450.0,
      "F_P75": 1740.0,
      "stockout_days": 5.3,
      "stockout_risk": "high",
      "last_updated": "2026-06-10T08:00:00Z"
    }
  ],
  "summary": {
    "total_products": 5,
    "total_stock": 4150.0,
    "products_at_risk": 2,
    "total_F_P50": 4850.0,
    "overall_surplus_deficit": -700.0
  }
}
```

**SQL — inventory per product:**
```sql
SELECT inv.product_id, p.name AS product_name,
       inv.current_stock, p.safety_factor,
       inv.sales_rate, inv.last_updated,
       df.F_P50, df.F_P75
FROM inventory_state inv
JOIN products p ON inv.product_id = p.product_id
LEFT JOIN (
    SELECT product_id, F_P50, F_P75,
           ROW_NUMBER() OVER (
               PARTITION BY product_id ORDER BY period DESC
           ) AS rn
    FROM demand_forecasts
    WHERE upazila_id = :upazila_id
) df ON inv.product_id = df.product_id AND df.rn = 1
WHERE inv.node_id = :node_id
ORDER BY inv.product_id
```

### Endpoint 3: `GET /api/v1/dashboard/products`

Returns all products for the filter dropdown.

**Response:**
```json
{
  "products": [
    {"product_id": "rice", "name": "Rice (coarse)", "category": "staple"},
    {"product_id": "onion", "name": "Onion", "category": "vegetable"},
    {"product_id": "potato", "name": "Potato", "category": "vegetable"}
  ]
}
```

**SQL:** `SELECT product_id, name, category FROM products ORDER BY name`

---

## Phase 3 — Frontend: Single‑page React app (3 hours)

### File: `packages/api/static/dashboard.html`

### Stack (CDN, no build)
- **React 18** + **ReactDOM** — UI framework
- **Leaflet** — map rendering
- **Chart.js** — optional sparklines/trends
- All loaded from `unpkg.com` or `cdnjs`

### Layout

```
┌──────────────────────────────────────────────────────────────────┐
│  🔵 NodeCommerce  Dashboard    Product: [Rice ▼]     ⏱ 2h ago  │
├───────────────────────────────┬──────────────────────────────────┤
│                               │                                  │
│     ┌───── BANGLADESH ────┐   │  Tangail Sadar                   │
│     │    MAP (Leaflet)    │   │  ──────────────────────           │
│     │                     │   │  District: Tangail               │
│     │   ┌──┐  ┌──┐       │   │  Forecast P50:  4,850            │
│     │   │G1│  │R1│       │   │  Current stock: 3,200            │
│     │   └──┘  └──┘       │   │  Deficit:      -1,650 🔴         │
│     │       ┌──┐         │   │                                  │
│     │       │G2│         │   │  ┌──────────────────────────┐     │
│     │       └──┘         │   │  │ Product       Stock  F50 │     │
│     │                     │   │  ├──────────────────────────┤     │
│     │  Grey = no data     │   │  │ Rice         1,200  1,450│     │
│     │  Green = surplus    │   │  │ Onion          850    700│     │
│     │  Red = shortage     │   │  │ Potato       2,100  1,800│     │
│     │                     │   │  └──────────────────────────┘     │
│     └─────────────────────┘   │                                  │
│                               │  Active events: 🌊 flood         │
│                               │  Risk: 🔴 2 products at risk     │
└───────────────────────────────┴──────────────────────────────────┘
```

### Interaction flow

1. **Page loads** → fetch `/api/v1/dashboard/products` → populate dropdown
2. **Product selected** → fetch `/api/v1/dashboard/map?product_id=rice`
3. **Map renders** → Leaflet geoJSON layer with upazila polygons colored by `surplus_deficit`
4. **Click upazila** → fetch `/api/v1/dashboard/upazila/{id}/inventory` → side panel appears
5. **Change product** → re-fetch map + close side panel
6. **Click outside** → close side panel

### Color scale (choropleth)

```javascript
function getColor(surplus_deficit) {
    if (surplus_deficit === null) return '#BDBDBD';  // gray = no data
    if (surplus_deficit < -5000) return '#B71C1C';    // severe shortage
    if (surplus_deficit < -1000) return '#E53935';    // shortage
    if (surplus_deficit < 0)     return '#FFCDD2';    // mild shortage
    if (surplus_deficit < 1000)  return '#C8E6C9';    // mild surplus
    if (surplus_deficit < 5000)  return '#66BB6A';    // surplus
    return '#1B5E20';                                  // high surplus
}
```

### Legend

```
🔴 Severe shortage    🟡 Mild shortage    🟢 Surplus
⚫ No data
```

---

## Phase 4 — Deployment (30 minutes)

- FastAPI mounts `packages/api/static/` as `/static/`:
  ```python
  app.mount("/static", StaticFiles(directory="static"), name="static")
  ```
- Dashboard available at `/static/dashboard.html`
- Backend CORS already configured (existing FastAPI setup)
- Production: serve static via Nginx/CDN, FastAPI behind Gunicorn

---

## Implementation Order

| # | Task | File | Effort |
|---|------|------|--------|
| 1 | GeoJSON data source | `packages/api/static/bangladesh-upazila.geojson` | 1h |
| 2 | Dashboard v3 endpoints | `packages/api/src/api/routers/dashboard_v3.py` | 2h |
| 3 | Register router | `packages/api/src/api/main.py` | 5min |
| 4 | Frontend HTML | `packages/api/static/dashboard.html` | 3h |
| 5 | Polish + pitch script | — | 1h |
| 6 | Test with real data | `uv run uvicorn api.main:app` | 30min |

**Total: ~7.5 hours**

---

## Pitch Script (3 minutes)

| Time | Visual | Speaker |
|------|--------|---------|
| 0:00 | Dashboard loads | "This is our live demand-supply intelligence map for Bangladesh." |
| 0:10 | Map renders 495 upazilas | "Every upazila — all 495 — is colored by real-time inventory surplus or shortage." |
| 0:25 | Green = surplus, Red = shortage | "Green means stock exceeds forecast. Red means a shortage is coming." |
| 0:40 | Click Tangail Sadar | "Let's zoom into Tangail Sadar — a flood-prone district." |
| 0:55 | Side panel shows | "1,200 units of rice in stock. Forecast: 1,450. That's a 250-unit deficit." |
| 1:10 | Active events shown | "Our agents flagged an active flood event today — scraped from news and weather data." |
| 1:25 | Switch product to Onion | "Switch to onion. The map re-colors instantly. The inventory updates." |
| 1:40 | Show "2 products at risk" | "The system flags 2 products at risk of stockout in this upazila." |
| 1:55 | Zoom out | "Behind this: LightGBM trained on 2 years of transaction data, 94 features per upazila." |
| 2:10 | Show pipeline health | "Pipeline runs daily — self-improving forecasts with agent trust weighting." |
| 2:25 | Conclusion | "We predict demand before it happens. We route supply before shortages emerge. This is live." |
| 2:40 | Q&A | (Open floor) |

---

## Files to Create/Modify

| Action | Path | Purpose |
|--------|------|---------|
| **CREATE** | `packages/api/src/api/routers/dashboard_v3.py` | New v3 dashboard endpoints |
| **MODIFY** | `packages/api/src/api/main.py` | Register dashboard_v3 router |
| **CREATE** | `packages/api/static/` | Static assets directory |
| **CREATE** | `packages/api/static/dashboard.html` | Main dashboard page |
| **CREATE** | `packages/api/static/bangladesh-upazila.geojson` | Upazila boundary polygons |
| **CREATE** | `packages/api/static/app.js` | React + Leaflet code |
| **CREATE** | `packages/api/static/app.css` | Dashboard styles |

---

## Data Flow Summary

```
Pipeline (daily)
    │
    ├─ DemandForecast written (F_P50, F_P75 per upazila/product)
    ├─ InventoryState written (current_stock per node/product)
    └─ Nodes table has upazila names/districts
                     │
                     ▼
Dashboard API reads latest row per upazila
    │
    ├─ surplus_deficit = Σ(current_stock) - F_P50
    ├─ stockout_days = current_stock / sales_rate
    ├─ active_events = from DemandForecast.active_events (JSONB)
    └─ is_cold_start = demand_forecasts flag
                     │
                     ▼
Frontend merges with GeoJSON polygons → colored map
```
