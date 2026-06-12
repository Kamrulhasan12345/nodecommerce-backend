"""Seed demo data for v2 architecture — 64 districts, ~495 upazilas, real hierarchy."""

import asyncio
import random
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from core.db import get_session
from core.models.layer1_raw import (
    Customer,
    DeliveryCost,
    InventoryState,
    Node,
    Product,
    Transaction,
)
from core.models.layer2_forecasting import (
    DemandForecast,
    FeatureStore,
    RecsysScore,
)
from core.models.layer4_agentic import SellerRequest
from core.neo4j_client import close_neo4j_driver, get_neo4j_driver

_DISTRICTS = [
    "DHAKA", "FARIDPUR", "GAZIPUR", "GOPALGANJ", "KISHOREGANJ",
    "MADARIPUR", "MANIKGANJ", "MUNSHIGANJ", "NARAYANGANJ", "NARSINGDI",
    "CHATTOGRAM", "BRAHMANBARIA", "CUMILLA", "CHANDPUR", "LAKSHMIPUR",
    "NOAKHALI", "FENI", "KHAGRACHHARI", "RANGAMATI", "BANDARBAN",
    "RAJSHAHI", "BOGURA", "JOYPURHAT", "NAOGAON", "NATORE",
    "CHAPAI", "PABNA", "SIRAJGANJ", "RANGPUR", "DINAJPUR",
    "KURIGRAM", "LALMONIRHAT", "NILPHAMARI", "PANCHAGARH", "THAKURGAON",
    "SYLHET", "HABIGANJ", "MAULVIBAZAR", "SUNAMGANJ", "BARISAL",
    "BHOLA", "JHALOKATI", "PATUAKHALI", "PIROJPUR", "BARGUNA",
    "KHULNA", "BAGERHAT", "CHUADANGA", "JESSORE", "JHENAIDAH",
    "KUSHTIA", "MAGURA", "MEHERPUR", "NARAIL", "SATKHIRA",
    "MYMENSINGH", "JAMALPUR", "NETROKONA", "SHERPUR", "TANGAIL",
]

_PRODUCTS = [
    {"product_id": "RICE-001", "name": "Miniket Rice", "category": "grain", "base_price": 55.0, "holding_cost": 0.5},
    {"product_id": "RICE-002", "name": "Nazirshail Rice", "category": "grain", "base_price": 60.0, "holding_cost": 0.5},
    {"product_id": "WHEAT-001", "name": "Wheat Flour", "category": "grain", "base_price": 35.0, "holding_cost": 0.4},
    {"product_id": "POTATO-001", "name": "Potato (Local)", "category": "vegetable", "base_price": 25.0, "holding_cost": 0.8},
    {"product_id": "ONION-001", "name": "Onion (Local)", "category": "vegetable", "base_price": 45.0, "holding_cost": 0.6},
    {"product_id": "FISH-001", "name": "Rui (Rohu)", "category": "fish", "base_price": 250.0, "holding_cost": 2.0},
    {"product_id": "FISH-002", "name": "Hilsha", "category": "fish", "base_price": 800.0, "holding_cost": 2.5},
    {"product_id": "MEAT-001", "name": "Beef", "category": "meat", "base_price": 700.0, "holding_cost": 3.0},
    {"product_id": "MEAT-002", "name": "Chicken (Broiler)", "category": "meat", "base_price": 180.0, "holding_cost": 1.5},
    {"product_id": "EGG-001", "name": "Eggs (Farm)", "category": "dairy", "base_price": 12.0, "holding_cost": 0.1},
    {"product_id": "OIL-001", "name": "Soybean Oil", "category": "oil", "base_price": 160.0, "holding_cost": 0.3},
    {"product_id": "SUGAR-001", "name": "Refined Sugar", "category": "other", "base_price": 120.0, "holding_cost": 0.2},
    {"product_id": "SALT-001", "name": "Iodized Salt", "category": "other", "base_price": 35.0, "holding_cost": 0.1},
]

_UPZILAS_PER_DISTRICT = {
    "DHAKA": 5, "FARIDPUR": 9, "GAZIPUR": 7, "GOPALGANJ": 5, "KISHOREGANJ": 13,
    "MADARIPUR": 5, "MANIKGANJ": 7, "MUNSHIGANJ": 6, "NARAYANGANJ": 5, "NARSINGDI": 6,
    "CHATTOGRAM": 14, "BRAHMANBARIA": 9, "CUMILLA": 16, "CHANDPUR": 8, "LAKSHMIPUR": 5,
    "NOAKHALI": 9, "FENI": 6, "KHAGRACHHARI": 9, "RANGAMATI": 10, "BANDARBAN": 7,
    "RAJSHAHI": 13, "BOGURA": 12, "JOYPURHAT": 5, "NAOGAON": 11, "NATORE": 7,
    "CHAPAI": 5, "PABNA": 10, "SIRAJGANJ": 9, "RANGPUR": 8, "DINAJPUR": 13,
    "KURIGRAM": 10, "LALMONIRHAT": 5, "NILPHAMARI": 6, "PANCHAGARH": 5, "THAKURGAON": 5,
    "SYLHET": 12, "HABIGANJ": 9, "MAULVIBAZAR": 7, "SUNAMGANJ": 11, "BARISAL": 10,
    "BHOLA": 7, "JHALOKATI": 4, "PATUAKHALI": 7, "PIROJPUR": 6, "BARGUNA": 5,
    "KHULNA": 9, "BAGERHAT": 9, "CHUADANGA": 4, "JESSORE": 8, "JHENAIDAH": 6,
    "KUSHTIA": 6, "MAGURA": 4, "MEHERPUR": 3, "NARAIL": 3, "SATKHIRA": 7,
    "MYMENSINGH": 12, "JAMALPUR": 7, "NETROKONA": 10, "SHERPUR": 5, "TANGAIL": 12,
}
_LOCAL_PER_UPAZILA = 3  # 3 resellers per upazila
_CUSTOMER_PER_UPAZILA = 10
_COLD_START_UPAZILAS: set[str] = set()
_BIASED_AGENT_NODES: set[str] = set()
_STOCKOUT_CENSORED_UPAZILAS: set[str] = set()


def _gen_node_id(prefix: str, idx: int) -> str:
    return f"{prefix}-{idx:04d}"


def _build_nodes() -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    node_counter: dict[str, int] = {}
    district_map: dict[str, str] = {}
    upazila_map: dict[str, str] = {}

    for dist in _DISTRICTS:
        node_counter[dist] = 0
        did = _gen_node_id(f"DST-{dist}", 0)
        district_map[dist] = did
        nodes.append({
            "node_id": did,
            "name": f"{dist.title()} District Office",
            "tier": "district",
            "parent_node_id": None,
            "district_id": did,
            "upazila_id": None,
            "city": dist.title(),
            "location": None,
            "capacity": 0,
            "is_active": True,
            "metadata": None,
        })

    for dist in _DISTRICTS:
        n_up = _UPZILAS_PER_DISTRICT[dist]
        did = district_map[dist]
        for i in range(n_up):
            node_counter[dist] += 1
            uid = _gen_node_id(f"UZ-{dist}", i)
            upazila_name = f"{dist.title()} Upazila #{i+1}"
            upazila_map[(dist, i)] = uid
            nodes.append({
                "node_id": uid,
                "name": upazila_name,
                "tier": "upazila",
                "parent_node_id": did,
                "district_id": did,
                "upazila_id": uid,
                "city": dist.title(),
                "location": None,
                "capacity": random.randint(500, 5000),
                "is_active": True,
                "metadata": None,
            })

    # Mark cold-start upazilas (5 of them)
    all_upazila_ids = [n["node_id"] for n in nodes if n["tier"] == "upazila"]
    random.shuffle(all_upazila_ids)
    for uid in all_upazila_ids[:5]:
        _COLD_START_UPAZILAS.add(uid)

    # Mark stockout-censored upazilas (10 of them, none cold-start)
    remaining = [uid for uid in all_upazila_ids if uid not in _COLD_START_UPAZILAS]
    random.shuffle(remaining)
    for uid in remaining[:10]:
        _STOCKOUT_CENSORED_UPAZILAS.add(uid)

    for dist in _DISTRICTS:
        n_up = _UPZILAS_PER_DISTRICT[dist]
        for i in range(n_up):
            uid = upazila_map[(dist, i)]
            added_bias = False
            for j in range(_LOCAL_PER_UPAZILA):
                node_counter[dist] += 1
                lid = _gen_node_id(f"LR-{dist}", node_counter[dist])
                local_name = f"{dist.title()} Reseller #{j+1} (UZ#{i+1})"
                nodes.append({
                    "node_id": lid,
                    "name": local_name,
                    "tier": "local",
                    "parent_node_id": uid,
                    "district_id": did,
                    "upazila_id": uid,
                    "city": dist.title(),
                    "location": None,
                    "capacity": random.randint(50, 500),
                    "is_active": True,
                    "metadata": None,
                })
                if not added_bias and random.random() < 0.1:
                    _BIASED_AGENT_NODES.add(lid)
                    added_bias = True

    return nodes


async def seed_all():
    random.seed(42)
    today = date.today()
    print("Building node hierarchy...")
    nodes = _build_nodes()
    n_upazila = len([n for n in nodes if n["tier"] == "upazila"])
    n_local = len([n for n in nodes if n["tier"] == "local"])
    print(f"  {len(_DISTRICTS)} districts, {n_upazila} upazilas, {n_local} local resellers ({len(nodes)} total)")

    async with get_session() as session:
        for n in nodes:
            session.add(Node(**n))
        for p in _PRODUCTS:
            session.add(Product(**p))
        await session.commit()
    print(f"  Nodes committed: {len(nodes)}, Products: {len(_PRODUCTS)}")

    upazila_ids = [n["node_id"] for n in nodes if n["tier"] == "upazila"]
    local_ids = [n["node_id"] for n in nodes if n["tier"] == "local"]

    print("Creating customers...")
    cust_count = 0
    customer_ids_by_upazila: dict[str, list[str]] = {}
    async with get_session() as session:
        for uid in upazila_ids:
            customer_ids_by_upazila[uid] = []
            for _ in range(_CUSTOMER_PER_UPAZILA):
                cid = str(uuid.uuid4())
                customer_ids_by_upazila[uid].append(cid)
                node = await session.get(Node, uid)
                did = node.district_id if node else uid
                session.add(Customer(
                    customer_id=cid,
                    upazila_id=uid,
                    district_id=did,
                    signup_date=datetime.now(UTC) - timedelta(days=random.randint(30, 365)),
                    status="active",
                    address_raw=f"Address for customer {cid[:8]}",
                    created_at=datetime.now(UTC),
                ))
                cust_count += 1
        await session.commit()
    print(f"  Customers: {cust_count}")

    print("Seeding transactions with order_type...")
    nodes_with_customers = [(nid, cids) for nid, cids in customer_ids_by_upazila.items()]

    local_to_upazila = {}
    for n in nodes:
        if n["tier"] == "local":
            local_to_upazila[n["node_id"]] = n["upazila_id"]

    txn_count = 0
    for day in range(90):
        txn_date = today - timedelta(days=day)
        async with get_session() as session:
            for lid in local_ids[:50]:
                uid = local_to_upazila.get(lid)
                cids = customer_ids_by_upazila.get(uid, [])
                if not cids:
                    continue
                for p in _PRODUCTS[:6]:
                    if random.random() < 0.3:
                        qty = random.randint(1, 100)
                        price = p["base_price"] * (1 + random.uniform(-0.1, 0.1))
                        is_sale = random.random() < 0.7
                        session.add(Transaction(
                            txn_id=str(uuid.uuid4()),
                            order_type="sale" if is_sale else "transfer",
                            from_node_id=lid,
                            to_node_id=None if is_sale else random.choice(local_ids),
                            customer_id=random.choice(cids) if is_sale else None,
                            product_id=p["product_id"],
                            quantity=qty,
                            unit_price=round(price, 2),
                            txn_date=datetime.combine(txn_date, datetime.min.time()),
                        ))
                        txn_count += 1
            await session.commit()
    print(f"  Transactions: {txn_count}")

    print("Creating inventory states...")
    inv_count = 0
    async with get_session() as session:
        for lid in local_ids:
            for p in _PRODUCTS:
                stock = random.randint(0, 500)
                session.add(InventoryState(
                    node_id=lid,
                    product_id=p["product_id"],
                    current_stock=stock,
                    stockout_flag=stock == 0,
                    last_updated=datetime.now(UTC),
                ))
                inv_count += 1
        await session.commit()
    print(f"  Inventory states: {inv_count}")

    print("Creating delivery costs...")
    dc_count = 0
    async with get_session() as session:
        sample_upazilas = upazila_ids[:30]
        for uid1 in sample_upazilas:
            for uid2 in sample_upazilas:
                if uid1 != uid2 and random.random() < 0.3:
                    cost = random.uniform(5, 50)
                    session.add(DeliveryCost(
                        from_node_id=uid1,
                        to_node_id=uid2,
                        cost_per_unit=round(cost, 2),
                        avg_days=round(cost / 10, 1),
                        distance_km=round(cost * 2, 1),
                    ))
                    dc_count += 1
        await session.commit()
    print(f"  Delivery costs: {dc_count}")

    print("Creating demand forecasts with quantile + SHAP fields...")
    fc_count = 0
    async with get_session() as session:
        for lid in local_ids[:50]:
            for p in _PRODUCTS:
                for h in range(7):
                    base_qty = random.uniform(10, 200)
                    sf = random.uniform(1.0, 1.3)
                    cv_adj = base_qty * sf
                    agent_adj = random.uniform(-0.3, 0.3) * cv_adj
                    f90 = round(max(cv_adj + agent_adj, 0), 2)
                    f75 = round(f90 * random.uniform(0.85, 0.95), 2)
                    f50 = round(f75 * random.uniform(0.85, 0.95), 2)
                    session.add(DemandForecast(
                        upazila_id=lid,
                        product_id=p["product_id"],
                        period=today + timedelta(days=h),
                        horizon_days=h + 1,
                        created_at=datetime.now(UTC),
                        F_P50=f50,
                        F_P75=f75,
                        F_P90=f90,
                        IW=round((f90 - f50) / max(f50, 1), 4),
                        delta_baseline=round(base_qty, 2),
                        delta_ts=round(random.uniform(-5, 5), 2),
                        delta_upazila=round(random.uniform(-3, 3), 2),
                        delta_holiday=round(random.uniform(-2, 2), 2),
                        delta_event=round(random.uniform(-2, 2), 2),
                        delta_affinity=round(random.uniform(-1, 1), 2),
                        delta_calendar=round(random.uniform(-1, 1), 2),
                        agent_adjustment=round(agent_adj, 2),
                        obs_count=random.randint(5, 100),
                        reconciled=False,
                    ))
                    fc_count += 1
        await session.commit()
    print(f"  Demand forecasts: {fc_count}")

    print("Creating feature store with typed v3 columns...")
    fs_count = 0
    async with get_session() as session:
        for lid in local_ids[:30]:
            for p in _PRODUCTS[:8]:
                for day in range(30):
                    d = today - timedelta(days=day)
                    session.add(FeatureStore(
                        upazila_id=lid,
                        product_id=p["product_id"],
                        period=d,
                        f_ts_lag_1=round(random.random() * 100, 2),
                        f_ts_lag_2=round(random.random() * 90, 2),
                        f_ts_lag_4=round(random.random() * 110, 2),
                        f_ts_lag_8=round(random.random() * 100, 2),
                        f_ts_lag_12=round(random.random() * 95, 2),
                        f_ts_lag_52=round(random.random() * 80, 2),
                        f_ts_roll_mean_4=round(random.random() * 90, 2),
                        f_ts_roll_mean_12=round(random.random() * 85, 2),
                        f_ts_roll_std_4=round(random.random() * 15, 2),
                        f_ts_roll_std_12=round(random.random() * 12, 2),
                        f_ts_yoy_ratio=round(random.uniform(0.8, 1.2), 4),
                        f_ts_trend_slope=round(random.uniform(-0.5, 0.5), 4),
                        f_ts_obs_count=random.randint(10, 100),
                        f_upz_demand_index=round(random.uniform(0.5, 1.5), 4),
                        f_upz_urban_score=round(random.uniform(0, 1), 4),
                        f_upz_log_population=round(random.uniform(10, 16), 2),
                        f_upz_log_income=round(random.uniform(9, 13), 2),
                        f_upz_connectivity=round(random.uniform(0, 1), 4),
                        f_upz_seasonality_ratio=round(random.uniform(0.8, 1.2), 4),
                        f_upz_cluster_id=random.randint(1, 5),
                        f_prd_log_price=round(random.uniform(2, 5), 2),
                        f_prd_price_change_pct=round(random.uniform(-5, 5), 2),
                        f_prd_is_perishable=random.randint(0, 1),
                        f_prd_shelf_life_days=random.randint(1, 90),
                        f_graph_mean_di_district_nbrs=round(random.uniform(0, 10), 2),
                        f_graph_mean_demand_corr=round(random.uniform(-0.5, 0.8), 4),
                        f_graph_top_co_demand_corr=round(random.uniform(-0.3, 0.9), 4),
                        f_graph_co_demand_velocity=round(random.uniform(0, 10), 2),
                        f_cal_week_of_year=d.isocalendar()[1],
                        f_cal_month=d.month,
                        f_cal_quarter=(d.month - 1) // 3 + 1,
                        f_cal_is_monsoon=1 if 6 <= d.month <= 10 else 0,
                        f_cal_is_cyclone_season=1 if 4 <= d.month <= 6 or 10 <= d.month <= 11 else 0,
                        f_affinity_score=round(random.uniform(0, 1), 4),
                    ))
                    fs_count += 1
        await session.commit()
    print(f"  Feature store rows: {fs_count}")

    print("Creating RecSys scores...")
    rs_count = 0
    async with get_session() as session:
        for lid in local_ids:
            for p in _PRODUCTS:
                session.add(RecsysScore(
                    node_id=lid,
                    product_id=p["product_id"],
                    score_date=today,
                    affinity_score=round(random.uniform(0, 1), 4),
                ))
                rs_count += 1
        await session.commit()
    print(f"  RecSys scores: {rs_count}")

    print("Creating seller requests for biased agents...")
    sr_count = 0
    async with get_session() as session:
        for lid in _BIASED_AGENT_NODES:
            p = random.choice(_PRODUCTS)
            session.add(SellerRequest(
                request_id=str(uuid.uuid4()),
                node_id=lid,
                raw_input=f"need {random.randint(50, 500)} units of {p['name']} for upcoming demand",
                parsed_sku=p["product_id"],
                parsed_qty=float(random.randint(50, 500)),
                valid_from=datetime.now(UTC),
                valid_to=datetime.now(UTC) + timedelta(days=7),
            ))
            sr_count += 1
            for _ in range(3):
                session.add(SellerRequest(
                    request_id=str(uuid.uuid4()),
                    node_id=lid,
                    raw_input=f"rush order {random.randint(50, 300)} {p['name']}",
                    parsed_sku=p["product_id"],
                    parsed_qty=float(random.randint(50, 300)),
                    valid_from=datetime.now(UTC),
                    valid_to=datetime.now(UTC) + timedelta(days=3),
                ))
                sr_count += 1
        await session.commit()
    print(f"  Seller requests: {sr_count}")

    print("\n=== SEED SUMMARY ===")
    print(f"  Cold-start upazilas (<6mo data): {len(_COLD_START_UPAZILAS)}")
    print(f"  Stockout-censored upazilas (40%): {len(_STOCKOUT_CENSORED_UPAZILAS)}")
    print(f"  Biased agent nodes (10%): {len(_BIASED_AGENT_NODES)}")


async def init_neo4j():
    driver = await get_neo4j_driver()
    async with driver.session() as session:
        await session.run("MATCH (n) DETACH DELETE n")
        for c in [
            "CREATE CONSTRAINT IF NOT EXISTS FOR (n:UpazilaNode) REQUIRE n.node_id IS UNIQUE",
            "CREATE CONSTRAINT IF NOT EXISTS FOR (n:LocalResellerNode) REQUIRE n.node_id IS UNIQUE",
            "CREATE CONSTRAINT IF NOT EXISTS FOR (n:DistrictNode) REQUIRE n.node_id IS UNIQUE",
            "CREATE CONSTRAINT IF NOT EXISTS FOR (p:Product) REQUIRE p.product_id IS UNIQUE",
            "CREATE CONSTRAINT IF NOT EXISTS FOR (i:Intent) REQUIRE i.intent_id IS UNIQUE",
            "CREATE CONSTRAINT IF NOT EXISTS FOR (s:PastSignal) REQUIRE s.signal_id IS UNIQUE",
            "CREATE CONSTRAINT IF NOT EXISTS FOR (e:EventNode) REQUIRE e.event_node_id IS UNIQUE",
            "CREATE CONSTRAINT IF NOT EXISTS FOR (r:RegionCluster) REQUIRE r.cluster_id IS UNIQUE",
        ]:
            try:
                await session.run(c)
            except Exception as e:
                print(f"  Neo4j constraint warning: {e}")

        sample_local = [
            f"LR-{d}-{i:04d}" for d in _DISTRICTS
            for i in range(_UPZILAS_PER_DISTRICT[d] * _LOCAL_PER_UPAZILA)
        ][:30]
        for lid in sample_local[:20]:
            for pid in ["RICE-001", "FISH-001", "ONION-001"]:
                score = round(random.uniform(0.3, 0.9), 3)
                await session.run(
                    "MERGE (n:LocalResellerNode {node_id: $lid}) "
                    "SET n.name = $name, n.tier = 'local' "
                    "MERGE (p:Product {product_id: $pid}) "
                    "SET p.name = $pname, p.category = 'general' "
                    "MERGE (n)-[r:AFFINITY {score: $score, score_date: datetime()}]->(p)",
                    lid=lid, name=f"Reseller {lid}", pid=pid,
                    pname=pid.replace("-", " "), score=score,
                )

        for d in _DISTRICTS[:10]:
            did = _gen_node_id(f"DST-{d}", 0)
            uids = [_gen_node_id(f"UZ-{d}", i) for i in range(min(3, _UPZILAS_PER_DISTRICT[d]))]
            for uid in uids:
                await session.run(
                    "MERGE (u:UpazilaNode {node_id: $uid}) "
                    "SET u.name = $name, u.tier = 'upazila', u.district_id = $did",
                    uid=uid, name=f"{d.title()} Upazila", did=did,
                )
                await session.run(
                    "MERGE (d:DistrictNode {node_id: $did}) "
                    "SET d.name = $dname, d.tier = 'district'",
                    did=did, dname=f"{d.title()} District",
                )
                await session.run(
                    "MATCH (d:DistrictNode {node_id: $did}) "
                    "MATCH (u:UpazilaNode {node_id: $uid}) "
                    "MERGE (d)-[:CONTAINS]->(u)",
                    did=did, uid=uid,
                )

        for i, uid1 in enumerate(uids):
            for j, uid2 in enumerate(uids):
                if i < j:
                    await session.run(
                        "MATCH (a:UpazilaNode {node_id: $a}) "
                        "MATCH (b:UpazilaNode {node_id: $b}) "
                        "MERGE (a)-[r:NEIGHBOR {distance_km: 10.0, edge_type: 'upazila'}]->(b)",
                        a=uid1, b=uid2,
                    )

    print("  Neo4j constraints + seed data created")
    await close_neo4j_driver()


async def main():
    print("=" * 60)
    print("SEEDING v3 DEMO DATA")
    print("=" * 60)
    await seed_all()
    print("\nInitializing Neo4j...")
    await init_neo4j()
    print("\n[OK] All seeding complete!")


if __name__ == "__main__":
    asyncio.run(main())
