"""Create and seed catalogue tables without resetting data or Alembic revision 0001."""
import asyncio

from sqlalchemy import text

from app.db.session import engine
from app.domains.platform.services.catalogue_bootstrap import seed_catalogue
from app.models.model_catalogue import CatalogueModel, CatalogueSettings


async def main():
    """Apply the repeatable development upgrade and preserve existing staff choices."""
    try:
        async with engine.begin() as connection:
            for table in (CatalogueModel.__table__, CatalogueSettings.__table__):
                await connection.run_sync(lambda sync, table=table: table.create(sync, checkfirst=True))
            await connection.run_sync(seed_catalogue)
            if connection.dialect.name == "postgresql":
                await connection.execute(text("GRANT SELECT ON model_catalogue, model_catalogue_settings TO app_rls"))
                await connection.execute(text("REVOKE INSERT, UPDATE, DELETE ON model_catalogue, model_catalogue_settings FROM app_rls"))
        print("Model catalogue ready; existing data and Alembic revision 0001 preserved.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
