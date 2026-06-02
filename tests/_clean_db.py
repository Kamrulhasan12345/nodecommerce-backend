"""Clean all tables for re-seeding."""
import asyncio
import asyncpg

async def main():
    c = await asyncpg.connect('postgresql://nodecommerce:nodecommerce@localhost:5432/nodecommerce')
    tables = await c.fetch("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_name != 'alembic_version' ORDER BY table_name")
    for r in tables:
        tn = r['table_name']
        await c.execute(f'TRUNCATE TABLE "{tn}" CASCADE')
        print(f'  Truncated {tn}')
    await c.close()
    print('All tables cleaned')

asyncio.run(main())
