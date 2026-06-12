"""v3 Neo4j schema constraints — District, Upazila, LocalReseller, Product,
HistoricalEvent, ActiveEvent with all edge types."""

SCHEMA_CYPHER = """
CREATE CONSTRAINT district_id IF NOT EXISTS
FOR (n:District) REQUIRE n.id IS UNIQUE;

CREATE CONSTRAINT upazila_id IF NOT EXISTS
FOR (n:Upazila) REQUIRE n.id IS UNIQUE;

CREATE CONSTRAINT reseller_id IF NOT EXISTS
FOR (n:LocalReseller) REQUIRE n.id IS UNIQUE;

CREATE CONSTRAINT product_id IF NOT EXISTS
FOR (n:Product) REQUIRE n.id IS UNIQUE;

CREATE CONSTRAINT hevt_id IF NOT EXISTS
FOR (n:HistoricalEvent) REQUIRE n.id IS UNIQUE;

CREATE CONSTRAINT aevt_id IF NOT EXISTS
FOR (n:ActiveEvent) REQUIRE n.id IS UNIQUE;

CREATE INDEX upazila_district IF NOT EXISTS
FOR (n:Upazila) ON (n.district_id);

CREATE INDEX active_event_dates IF NOT EXISTS
FOR (n:ActiveEvent) ON (n.start_date, n.end_date);

CREATE INDEX historical_event_type IF NOT EXISTS
FOR (n:HistoricalEvent) ON (n.event_type);
"""


async def apply_schema(neo4j_driver) -> None:
    async with neo4j_driver.session() as session:
        for stmt in SCHEMA_CYPHER.strip().split(";"):
            s = stmt.strip()
            if s:
                await session.run(s + ";")
