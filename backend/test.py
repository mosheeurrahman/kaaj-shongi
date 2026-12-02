import asyncio

from sqlalchemy import text
from app.database import engine


async def test_database():
    try:
        async with engine.connect() as conn:
            result = await conn.execute(
                text("SELECT current_database(), current_user, current_schema()")
            )

            db = result.fetchone()

            print("DATABASE CONNECTION SUCCESSFUL")
            print("Database:", db[0])
            print("User:", db[1])
            print("Schema:", db[2])

            result = await conn.execute(text("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_type = 'BASE TABLE'
                ORDER BY table_name
            """))

            tables = result.fetchall()

            print("\nTABLES FOUND:")
            for table in tables:
                print("-", table[0])

            print(f"\nTotal tables: {len(tables)}")

    except Exception as e:
        print("DATABASE CONNECTION FAILED")
        print("Error:", e)

    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(test_database())