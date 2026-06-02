"""Check database state."""
import asyncio
import asyncpg

async def main():
    c = await asyncpg.connect('postgresql://nodecommerce:nodecommerce@localhost:5432/nodecommerce')
    rows = await c.fetch("SELECT table_name FROM information_schema.tables WHERE table_schema='public' ORDER BY table_name")
    print(f'Tables ({len(rows)}):')
    for r in rows:
        tn = r['table_name']
        cnt = await c.fetchval(f'SELECT COUNT(*) FROM "{tn}"')
        print(f'  {tn}: {cnt} rows')
    await c.close()

asyncio.run(main())
