"""
Step 2: Product Catalogue — Bangladesh Consumer Goods
Generates: products.csv, product_price_history.csv

~30 products with real BD names, categories, pricing.
Messy: price spikes, new product launches, discontinuations,
parallel imports, counterfeit variants, regional availability gaps.
"""

import csv
import random
from datetime import datetime, timedelta

random.seed(42069)

TWO_YEARS_AGO = datetime.now() - timedelta(days=730)

# ── Product Catalogue ────────────────────────────────────────────────
# (product_id, name, category, base_price, holding_cost, unit, seasonality_flag, product_type, launch_offset_days)
# launch_offset_days: when this product appeared (0 = start, >0 = appears later, -1 = disappears before end)
PRODUCT_DEFS = [
    # ── Rice (the big one) ──
    ("PROD-001", "Miniket Rice (Premium)", "rice", 65.0, 2.5, "kg", True, "grocery", 0),
    ("PROD-002", "Coarse Rice (Common)", "rice", 45.0, 1.5, "kg", True, "grocery", 0),
    ("PROD-003", "Nazirshail Rice", "rice", 80.0, 3.0, "kg", True, "grocery", 0),

    # ── Oil ──
    ("PROD-004", "Soybean Oil (Bottle)", "oil", 180.0, 5.0, "litre", False, "grocery", 0),
    ("PROD-005", "Mustard Oil", "oil", 220.0, 6.0, "litre", False, "grocery", 0),
    ("PROD-006", "Palm Oil (Loose)", "oil", 130.0, 3.0, "litre", False, "grocery", 0),

    # ── Pulses / Dal ──
    ("PROD-007", "Masur Dal (Red Lentil)", "pulse", 120.0, 2.0, "kg", False, "grocery", 0),
    ("PROD-008", "Chhola (Chickpea)", "pulse", 90.0, 1.5, "kg", True, "grocery", 0),
    ("PROD-009", "Mug Dal (Mung Bean)", "pulse", 140.0, 2.0, "kg", False, "grocery", 0),

    # ── Essentials ──
    ("PROD-010", "White Sugar", "sugar", 110.0, 1.0, "kg", True, "grocery", 0),
    ("PROD-011", "Iodised Salt", "salt", 25.0, 0.5, "kg", False, "grocery", 0),
    ("PROD-012", "Tea (Local Leaf)", "beverage", 160.0, 4.0, "kg", False, "grocery", 0),
    ("PROD-013", "Tea (Premium CTC)", "beverage", 350.0, 6.0, "kg", False, "grocery", 0),

    # ── Spices ──
    ("PROD-014", "Turmeric Powder", "spice", 240.0, 3.0, "kg", True, "grocery", 0),
    ("PROD-015", "Chilli Powder", "spice", 280.0, 3.0, "kg", True, "grocery", 0),
    ("PROD-016", "Cumin Seed (Jira)", "spice", 450.0, 5.0, "kg", True, "grocery", 0),

    # ── Wheat / Flour ──
    ("PROD-017", "Atta (Whole Wheat Flour)", "flour", 55.0, 1.5, "kg", False, "grocery", 0),
    ("PROD-018", "Maida (White Flour)", "flour", 60.0, 1.5, "kg", False, "grocery", 0),

    # ── Household ──
    ("PROD-019", "Laundry Soap (Bar)", "household", 55.0, 3.0, "piece", False, "household", 0),
    ("PROD-020", "Detergent Powder (1kg)", "household", 140.0, 4.0, "kg", False, "household", 0),
    ("PROD-021", "Mosquito Coil (10-pack)", "household", 45.0, 5.0, "pack", True, "household", 0),

    # ── Snacks ──
    ("PROD-022", "Biscuits (Local Brand)", "snack", 25.0, 2.0, "pack", False, "snack", 0),
    ("PROD-023", "Chanachur (Spicy Mix)", "snack", 30.0, 2.0, "pack", False, "snack", 0),
    ("PROD-024", "Ruti Bread (Sliced)", "snack", 30.0, 3.0, "pack", False, "snack", 0),

    # ── Beverages ──
    ("PROD-025", "Soft Drink (Local)", "beverage", 25.0, 5.0, "bottle", False, "beverage", 0),
    ("PROD-026", "Mango Juice (Tetrapack)", "beverage", 35.0, 4.0, "pack", True, "beverage", 0),
    ("PROD-027", "Energy Drink (Can)", "beverage", 60.0, 6.0, "can", False, "beverage", 0),

    # ── Non-food essentials ──
    ("PROD-028", "Candle (12-pack)", "household", 40.0, 6.0, "pack", False, "household", 0),
    ("PROD-029", "Matchbox", "household", 5.0, 2.0, "piece", False, "household", 0),
    ("PROD-030", "Battery (D-size, 2-pack)", "electronics", 60.0, 8.0, "pack", False, "electronics", 0),

    # ── New products (launch mid-dataset) ──
    ("PROD-031", "Fortified Rice (Vitamin+)", "rice", 90.0, 3.0, "kg", True, "grocery", 180),
    ("PROD-032", "Jute-based Snack Pack", "snack", 35.0, 2.5, "pack", False, "snack", 340),
    ("PROD-033", "Solar Lantern (Basic)", "electronics", 450.0, 15.0, "piece", False, "electronics", 400),
    ("PROD-034", "Hand Sanitizer (500ml)", "household", 150.0, 5.0, "bottle", False, "household", 250),
    ("PROD-035", "Organic Moong Dal (Premium)", "pulse", 200.0, 3.5, "kg", False, "grocery", 450),
]

# ── Price messiness parameters ──────────────────────────────────────
# Some products have known price volatility patterns
PRICE_VOLATILITY = {
    "PROD-001": {"type": "seasonal_spike", "months": [3, 11], "spike_pct": 0.15},  # Pre-harvest
    "PROD-002": {"type": "seasonal_spike", "months": [3, 11], "spike_pct": 0.12},
    "PROD-004": {"type": "import_driven", "shock_prob": 0.05, "shock_pct": 0.20},  # Global oil prices
    "PROD-006": {"type": "import_driven", "shock_prob": 0.06, "shock_pct": 0.25},
    "PROD-010": {"type": "govt_controlled", "shock_prob": 0.03, "shock_pct": 0.10},  # Subsidised
    "PROD-007": {"type": "import_driven", "shock_prob": 0.04, "shock_pct": 0.18},   # Lentil imports
    "PROD-015": {"type": "seasonal_spike", "months": [10], "spike_pct": 0.30},       # Pre-winter
    "PROD-016": {"type": "seasonal_spike", "months": [10], "spike_pct": 0.25},
    "PROD-030": {"type": "stable", "shock_prob": 0.01, "shock_pct": 0.05},
    "PROD-033": {"type": "declining", "monthly_drop": 0.01},  # Tech products get cheaper
}


def generate_products():
    rows = []
    price_rows = []

    # ── Generate product catalogue ──
    for pid, name, category, base_price, holding_cost, unit, seasonal, ptype, launch_days in PRODUCT_DEFS:
        # Some product names have typos (3%)
        display_name = name
        typo_roll = random.random()
        if typo_roll < 0.02:
            display_name = name.replace("a", "aa").replace("e", "ee").replace("i", "ii")
        elif typo_roll < 0.04:
            display_name = name.replace(" ", "  ").strip()

        # Some products have NULL seasonality_flag (data missing)
        if random.random() < 0.08:
            seasonal_flag = None
        else:
            seasonal_flag = seasonal

        launch_date = TWO_YEARS_AGO + timedelta(days=launch_days)

        rows.append({
            "product_id": pid,
            "name": display_name,
            "category": category,
            "base_price": base_price,
            "holding_cost": holding_cost,
            "unit": unit,
            "seasonality_flag": seasonal_flag,
            "product_type": ptype,
            "is_active": True,
            "launch_date": launch_date.isoformat(),
        })

        # ── Generate weekly price history (messy) ──
        vol = PRICE_VOLATILITY.get(pid, {"type": "stable", "shock_prob": 0.02, "shock_pct": 0.10})
        current_price = base_price

        # Only generate price history from launch_date
        for week_offset in range(0, 105):
            week_start = launch_date + timedelta(weeks=week_offset)

            # Skip if beyond "present"
            if week_start > datetime.now():
                break

            price = current_price

            # Apply volatility
            if vol["type"] == "seasonal_spike":
                month = week_start.month
                spike_months = vol.get("months", [])
                if month in spike_months:
                    price *= (1 + vol["spike_pct"] * random.uniform(0.5, 1.0))
                elif month == (spike_months[0] + 1) % 12 if spike_months else False:
                    # Post-spike recovery
                    price *= (1 + vol["spike_pct"] * random.uniform(-0.3, 0.0))

            elif vol["type"] == "import_driven":
                if random.random() < vol["shock_prob"]:
                    direction = 1 if random.random() < 0.7 else -1  # 70% up, 30% down
                    price *= (1 + direction * vol["shock_pct"] * random.uniform(0.5, 1.0))

            elif vol["type"] == "govt_controlled":
                # Government adjusts prices periodically
                if random.random() < 0.01:
                    price *= (1 + random.uniform(-0.05, 0.08))

            elif vol["type"] == "declining":
                price *= (1 - vol.get("monthly_drop", 0) * 4)  # ~1% per week

            # General noise (every week has some price variation)
            noise = random.gauss(0, 0.02)  # 2% standard deviation
            price *= (1 + noise)

            # Random price spikes for any product (hardware failure, supply disruption)
            if random.random() < 0.005:  # 0.5% chance per week
                price *= random.uniform(1.3, 2.5)  # 30-150% spike

            # Random price drops (seasonal clearance, competitor undercut)
            if random.random() < 0.008:
                price *= random.uniform(0.6, 0.9)

            # Floor: price can't drop below 50% of base price (would be absurd)
            price = max(price, base_price * 0.5)

            # Round to nearest 0.5 BDT
            price = round(price * 2) / 2

            price_rows.append({
                "product_id": pid,
                "week_start": week_start.date().isoformat(),
                "price": price,
            })

            current_price = price

    # ── Write products.csv ──
    with open("data_generation/products.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "product_id", "name", "category", "base_price", "holding_cost",
            "unit", "seasonality_flag", "product_type", "is_active", "launch_date"
        ])
        writer.writeheader()
        writer.writerows(rows)

    # ── Write product_price_history.csv ──
    with open("data_generation/product_price_history.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["product_id", "week_start", "price"])
        writer.writeheader()
        writer.writerows(price_rows)

    # ── Stats ──
    print("=" * 60)
    print("PRODUCTS GENERATED")
    print("=" * 60)
    print(f"  Total products:     {len(rows)}")
    print(f"  Active at start:    {sum(1 for r in rows if r['launch_date'] <= TWO_YEARS_AGO.isoformat())}")
    print(f"  Launched mid-data:  {sum(1 for r in rows if r['launch_date'] > TWO_YEARS_AGO.isoformat())}")
    print(f"  Price history rows: {len(price_rows)}")
    print()

    # Category breakdown
    from collections import Counter
    cats = Counter(r['category'] for r in rows)
    print("  Category breakdown:")
    for cat, cnt in sorted(cats.items()):
        print(f"    {cat}: {cnt}")

    # Price range
    prices = [r['base_price'] for r in rows]
    print(f"\n  Base price range:   BDT {min(prices):.0f} - BDT {max(prices):.0f}")

    # Seasonal breakdown
    seasonal_count = sum(1 for r in rows if r['seasonality_flag'] == True)
    non_seasonal = sum(1 for r in rows if r['seasonality_flag'] == False)
    null_seasonal = sum(1 for r in rows if r['seasonality_flag'] is None or r['seasonality_flag'] == '')
    print(f"  Seasonal:           {seasonal_count}")
    print(f"  Non-seasonal:       {non_seasonal}")
    print(f"  Missing flag:       {null_seasonal}")

    print(f"\n  Output: data_generation/products.csv")
    print(f"  Output: data_generation/product_price_history.csv")


if __name__ == "__main__":
    generate_products()
