from datetime import datetime

from core.db import get_session
from core.models.layer1_raw import InventoryState
from core.redis_client import cache_get, cache_set
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from api.deps import verify_token

router = APIRouter(prefix="/inventory", tags=["Inventory"])


class InventoryItem(BaseModel):
    node_id: str
    product_id: str
    current_stock: float
    last_updated: datetime

    model_config = ConfigDict(from_attributes=True)


class InventoryUpdate(BaseModel):
    product_id: str
    current_stock: float


class InventoryResponse(BaseModel):
    node_id: str
    items: list[InventoryItem]
    total: int


@router.get("/{node_id}", response_model=InventoryResponse)
async def get_inventory(
    node_id: str,
    token: str = Depends(verify_token),
):
    cache_key = f"inventory:{node_id}"
    cached = await cache_get(cache_key)
    if cached is not None:
        return InventoryResponse(**cached)

    async with get_session() as session:
        query = select(InventoryState).where(InventoryState.node_id == node_id)
        result = await session.execute(query)
        items = result.scalars().all()

    if not items:
        raise HTTPException(
            status_code=404,
            detail={"detail": f"No inventory found for node {node_id}", "code": "NOT_FOUND"},
        )

    response = InventoryResponse(
        node_id=node_id,
        items=[InventoryItem.model_validate(i) for i in items],
        total=len(items),
    )

    await cache_set(cache_key, response.model_dump(), ttl_seconds=900)
    return response


@router.post("/{node_id}")
async def update_inventory(
    node_id: str,
    updates: list[InventoryUpdate],
    token: str = Depends(verify_token),
):
    async with get_session() as session:
        for upd in updates:
            existing = await session.get(InventoryState, (node_id, upd.product_id))
            if existing:
                existing.current_stock = upd.current_stock
                existing.last_updated = datetime.utcnow()
            else:
                session.add(InventoryState(
                    node_id=node_id,
                    product_id=upd.product_id,
                    current_stock=upd.current_stock,
                    last_updated=datetime.utcnow(),
                ))

    cache_key = f"inventory:{node_id}"
    items_json = [
        upd.model_dump() | {"last_updated": datetime.utcnow().isoformat()}
        for upd in updates
    ]
    await cache_set(cache_key, {
        "node_id": node_id,
        "items": items_json,
        "total": len(updates),
    }, ttl_seconds=900)

    return {"detail": f"Inventory updated for node {node_id}", "items_updated": len(updates)}
