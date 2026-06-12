"""Integration tests for the router package (requires --integration flag)."""

import pytest

pytestmark = pytest.mark.asyncio(loop_scope="function")


class TestRouter:
    """Verify router module imports and real-DB routing/allocation logic."""

    async def test_module_imports(self):
        from router import (
            Router,
            approve,
            auto_fulfill,
            check_forecast_coverage,
            check_local_stock,
            create_queue_item,
            defer,
            delete_queue_item,
            escalate,
            get_open_escalations,
            get_queue_item,
            get_queued_items,
            reject,
            transition_status,
        )

        assert Router is not None
        assert approve is not None
        assert auto_fulfill is not None
        assert check_forecast_coverage is not None
        assert check_local_stock is not None
        assert create_queue_item is not None
        assert defer is not None
        assert delete_queue_item is not None
        assert escalate is not None
        assert get_open_escalations is not None
        assert get_queue_item is not None
        assert get_queued_items is not None
        assert reject is not None
        assert transition_status is not None

    async def test_route_allocation(self):
        """Create a fulfillment queue item and route it through the Router."""
        from core.db import get_session
        from core.models import Node
        from router.queue import create_queue_item, delete_queue_item
        from router.router import RouteDecision, Router

        async with get_session() as session:
            result = await session.execute(
                __import__("sqlalchemy").select(Node).limit(1)
            )
            node = result.scalar_one_or_none()

        node_id = node.node_id if node else "test-node"
        product_id = "test-product"
        qty_required = 1.0

        item = await create_queue_item(
            node_id=node_id,
            product_id=product_id,
            qty_required=qty_required,
            source_type="integration_test",
            priority=1,
        )

        router = Router()
        decision = await router.route(item.queue_id)

        assert isinstance(decision, RouteDecision)
        assert decision in (
            RouteDecision.TRIVIAL,
            RouteDecision.DEFERRED,
            RouteDecision.CRITICAL,
            RouteDecision.COMPLEX,
        )

        await delete_queue_item(item.queue_id)
