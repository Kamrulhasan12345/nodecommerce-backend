"""Seed demo data for agent end-to-end testing."""

import asyncio
import random
import uuid
from datetime import UTC, datetime, timedelta

def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)

from core.db import get_session
from core.models.layer1_raw import (
    Node, Product, InventoryState, Transaction, DeliveryCost,
)
from core.models.layer2_forecasting import (
    DemandForecast, FeatureStore, RecsysScore,
)
from core.models.layer4_agentic import SellerRequest
from core.neo4j_client import close_neo4j_driver, get_neo4j_driver


async def seed_all():
    from core.db import engine as db_engine
    await db_engine.dispose()
    random.seed(42)

    districts = [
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
    node_types = ["wholesaler", "retailer", "distributor", "warehouse"]

    products_data = [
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

    # 1. Nodes
    nodes_data = []
    for d in districts:
        city = d.title()
        for i in range(2):
            nid = f"NODE_{d}_{i:03d}"
            ntype = node_types[i % len(node_types)]
            cap = random.randint(100, 10000)
            nodes_data.append({
                "node_id": nid,
                "name": f"{city} {ntype.title()} #{i+1}",
                "node_type": ntype,
                "city": city,
                "district": d,
                "capacity": cap,
            })

    async with get_session() as session:
        for n in nodes_data:
            session.add(Node(**n))
        for p in products_data:
            session.add(Product(**p))
        await session.commit()
    print(f"  Nodes: {len(nodes_data)}, Products: {len(products_data)}")

    # 2. Inventory
    inv_count = 0
    async with get_session() as session:
        for n in nodes_data[:30]:
            for p in products_data:
                stock = random.randint(0, 500)
                session.add(InventoryState(
                    node_id=n["node_id"],
                    product_id=p["product_id"],
                    current_stock=stock,
                    last_updated=utcnow(),
                ))
                inv_count += 1
        await session.commit()
    print(f"  Inventory: {inv_count}")

    # 3. Transactions
    txn_count = 0
    async with get_session() as session:
        for day in range(30):
            txn_date = utcnow() - timedelta(days=day)
            for n in nodes_data[:15]:
                for p in products_data:
                    if random.random() < 0.3:
                        qty = random.randint(1, 100)
                        price = p["base_price"] * (1 + random.uniform(-0.1, 0.1))
                        session.add(Transaction(
                            txn_id=str(uuid.uuid4()),
                            seller_node_id=n["node_id"],
                            product_id=p["product_id"],
                            quantity=qty,
                            unit_price=round(price, 2),
                            txn_date=txn_date,
                        ))
                        txn_count += 1
            if day % 10 == 0:
                await session.commit()
        await session.commit()
    print(f"  Transactions: {txn_count}")

    # 4. DeliveryCosts
    dc_count = 0
    async with get_session() as session:
        for n1 in nodes_data[:10]:
            for n2 in nodes_data[:10]:
                if n1["node_id"] != n2["node_id"] and random.random() < 0.5:
                    cost = random.uniform(5, 50)
                    session.add(DeliveryCost(
                        from_node_id=n1["node_id"],
                        to_node_id=n2["node_id"],
                        cost_per_unit=round(cost, 2),
                        avg_days=round(cost / 10, 1),
                        distance_km=round(cost * 2, 1),
                    ))
                    dc_count += 1
        await session.commit()
    print(f"  Delivery costs: {dc_count}")

    # 5. Demand forecasts
    fc_count = 0
    async with get_session() as session:
        for n in nodes_data[:15]:
            for p in products_data:
                for day in range(7):
                    session.add(DemandForecast(
                        forecast_id=str(uuid.uuid4()),
                        node_id=n["node_id"],
                        product_id=p["product_id"],
                        horizon_days=day,
                        forecast_date=utcnow(),
                        p90_final=random.uniform(10, 200),
                        reconciled=False,
                    ))
                    fc_count += 1
        await session.commit()
    print(f"  Forecasts: {fc_count}")

    # 6. Feature store
    fs_count = 0
    async with get_session() as session:
        for n in nodes_data[:10]:
            for p in products_data[:8]:
                for day in range(3):
                    session.add(FeatureStore(
                        node_id=n["node_id"],
                        product_id=p["product_id"],
                        date=utcnow() - timedelta(days=day),
                        features={"lag_7_demand": random.random() * 100},
                    ))
                    fs_count += 1
        await session.commit()
    print(f"  Feature store: {fs_count}")

    # 7. Recsys scores
    rs_count = 0
    async with get_session() as session:
        for n in nodes_data[:20]:
            for p in products_data:
                session.add(RecsysScore(
                    node_id=n["node_id"],
                    product_id=p["product_id"],
                    score_date=utcnow(),
                    affinity_score=round(random.uniform(0, 1), 4),
                ))
                rs_count += 1
        await session.commit()
    print(f"  Recsys scores: {rs_count}")

    # 8. Seller requests
    sr_count = 0
    async with get_session() as session:
        for n in nodes_data[:20]:
            p = products_data[random.randint(0, len(products_data) - 1)]
            session.add(SellerRequest(
                request_id=str(uuid.uuid4()),
                node_id=n["node_id"],
                raw_input=f"need {random.randint(50, 500)} units of {p['product_id']} for upcoming demand",
            ))
            sr_count += 1
        await session.commit()
    print(f"  Seller requests: {sr_count}")

    print("[OK] Demo data seeded")
    return nodes_data, products_data


async def init_neo4j():
    driver = await get_neo4j_driver()
    async with driver.session() as session:
        await session.run("MATCH (n) DETACH DELETE n")
        for c in [
            "CREATE CONSTRAINT IF NOT EXISTS FOR (n:SellerNode) REQUIRE n.node_id IS UNIQUE",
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
        for idx in [
            "CREATE INDEX IF NOT EXISTS FOR (n:SellerNode) ON (n.district)",
            "CREATE INDEX IF NOT EXISTS FOR (p:Product) ON (p.category)",
            "CREATE INDEX IF NOT EXISTS FOR (e:EventNode) ON (e.event_type)",
            "CREATE INDEX IF NOT EXISTS FOR ()-[r:AFFINITY]-() ON (r.score)",
        ]:
            try:
                await session.run(idx)
            except Exception as e:
                print(f"  Neo4j index warning: {e}")
        async with await session.begin_transaction() as tx:
            districts = ["DHAKA", "CHATTOGRAM", "RAJSHAHI", "KHULNA", "SYLHET"]
            for d in districts:
                for i in range(3):
                    nid = f"NODE_{d}_00{i}"
                    await tx.run(
                        "MERGE (n:SellerNode {node_id: $nid}) "
                        "SET n.name = $name, n.district = $d, n.node_type = 'retailer'",
                        nid=nid, name=f"{d.title()} Shop {i+1}", d=d,
                    )
                    for pid in ["RICE-001", "FISH-001", "ONION-001"]:
                        score = round(0.3 + (i * 0.15), 3)
                        await tx.run(
                            "MERGE (p:Product {product_id: $pid}) "
                            "SET p.name = $name, p.category = 'general'",
                            pid=pid, name=pid.replace("-", " "),
                        )
                        await tx.run(
                            "MERGE (n:SellerNode {node_id: $nid}) "
                            "MERGE (p:Product {product_id: $pid}) "
                            "MERGE (n)-[r:AFFINITY {score: $score, score_date: datetime()}]->(p) "
                            "SET r.score = $score",
                            nid=nid, pid=pid, score=score,
                        )
    print("  Neo4j constraints + seed data created")
    await close_neo4j_driver()


async def main():
    print("=" * 60)
    print("SEEDING DEMO DATA")
    print("=" * 60)
    await seed_all()
    print("\nInitializing Neo4j...")
    await init_neo4j()
    print("\n[OK] All seeding complete!")


if __name__ == "__main__":
    asyncio.run(main())
