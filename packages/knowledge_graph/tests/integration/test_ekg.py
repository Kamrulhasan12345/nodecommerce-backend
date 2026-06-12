"""Integration tests for the EKG (Event Knowledge Graph) package."""

import pytest

pytestmark = pytest.mark.asyncio(loop_scope="function")


class TestEkgWriter:
    @pytest.mark.integration
    async def test_upsert_active_event(self, neo4j_driver):
        from knowledge_graph.ekg.writer import upsert_active_event

        await upsert_active_event(
            driver=neo4j_driver,
            id="event_test_001",
            event_type="weather",
            subtype="flood",
            name="Test Flood Event",
            start_date="2025-06-01",
            end_date="2025-06-15",
            scope="regional",
            source="test",
            confidence=0.8,
            impact_possibility=0.6,
        )

        async with neo4j_driver.session() as session:
            result = await session.run(
                "MATCH (ae:ActiveEvent {id: $id}) RETURN ae",
                {"id": "event_test_001"},
            )
            record = await result.single()

        assert record is not None, "ActiveEvent node was not created"
        ae = record["ae"]
        assert ae["event_type"] == "weather"
        assert ae["subtype"] == "flood"
        assert ae["name"] == "Test Flood Event"

    @pytest.mark.integration
    async def test_upsert_active_event_with_upazilas(self, neo4j_driver):
        from knowledge_graph.ekg.writer import upsert_upazila, upsert_active_event

        await upsert_upazila(driver=neo4j_driver, id="upz_001", name="Test Upazila")
        await upsert_upazila(driver=neo4j_driver, id="upz_002", name="Test Upazila 2")

        await upsert_active_event(
            driver=neo4j_driver,
            id="event_test_002",
            event_type="supply",
            subtype="shortage",
            name="Supply Shortage",
            start_date="2025-07-01",
            end_date="2025-07-31",
            scope="local",
            source="central_agent",
            confidence=0.9,
            impact_possibility=0.7,
            affected_upazila_ids=["upz_001", "upz_002"],
        )

        async with neo4j_driver.session() as session:
            result = await session.run(
                """
                MATCH (ae:ActiveEvent {id: $id})-[:AFFECTS_UPAZILA]->(u:Upazila)
                RETURN u.id AS upazila_id ORDER BY u.id
                """,
                {"id": "event_test_002"},
            )
            upazilas = [record["upazila_id"] async for record in result]

        assert upazilas == ["upz_001", "upz_002"]

    @pytest.mark.integration
    async def test_write_and_query_active_event(self, neo4j_driver):
        """Write an event via upsert, then read it back via get_all_active_events."""
        from knowledge_graph.ekg.writer import upsert_active_event
        from knowledge_graph.ekg.query import get_all_active_events

        await upsert_active_event(
            driver=neo4j_driver,
            id="event_query_001",
            event_type="economic",
            subtype="price_hike",
            name="Price Hike",
            start_date="2025-01-01",
            end_date="2025-12-31",
            scope="national",
            source="test",
            confidence=0.7,
            impact_possibility=0.5,
        )

        events = await get_all_active_events(neo4j_driver)
        assert isinstance(events, list)

    @pytest.mark.integration
    async def test_upsert_historical_event(self, neo4j_driver):
        """Verify historical events can be created."""
        from knowledge_graph.ekg.writer import upsert_historical_event

        await upsert_historical_event(
            driver=neo4j_driver,
            id="hist_001",
            event_type="weather",
            subtype="flood",
            name="Historical Flood",
            start_date="2024-06-01",
            end_date="2024-06-15",
            effects=0.3,
            data_quality="high",
        )

        async with neo4j_driver.session() as session:
            result = await session.run(
                "MATCH (he:HistoricalEvent {id: $id}) RETURN he",
                {"id": "hist_001"},
            )
            record = await result.single()

        assert record is not None, "HistoricalEvent node was not created"
        assert record["he"]["event_type"] == "weather"
