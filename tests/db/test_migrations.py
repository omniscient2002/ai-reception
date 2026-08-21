import asyncio

import pytest
from alembic import command
from alembic.config import Config


@pytest.mark.db
@pytest.mark.asyncio
async def test_upgrade_and_downgrade(settings):
    alembic_cfg = Config("db/alembic.ini")
    alembic_cfg.set_main_option("script_location", "db/migrations")
    alembic_cfg.set_main_option("sqlalchemy.url", settings.database_url)
    
    def run_upgrade(): command.upgrade(alembic_cfg, "head")
    def run_downgrade(): command.downgrade(alembic_cfg, "base")
    
    await asyncio.to_thread(run_upgrade)
    await asyncio.to_thread(run_downgrade)
    await asyncio.to_thread(run_upgrade)
