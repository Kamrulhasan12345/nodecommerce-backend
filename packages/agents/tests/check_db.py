"""Check database state."""
import asyncio
from sqlalchemy import text
from core.db import get_session

async def check():
    async with get_session() as s:
        result = await s.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema='public' ORDER BY table_name"))
        tables = [r[0] for r in result.fetchall()]
        print(f'Tables ({len(tables)}):')
        for t in tables:
            cnt = await s.execute(text(f'SELECT COUNT(*) FROM "{t}"'))
            c = cnt.scalar()
            print(f'  {t}: {c} rows')

asyncio.run(check())
