import asyncio
import urllib.parse
from typing import Any

from arq import cron

from receptionist.config import get_settings
from receptionist.infrastructure.outbox.dispatcher import dispatcher_loop
from receptionist.workers.jobs.calendar_sync import calendar_sync
from receptionist.workers.jobs.dsr import process_dsr
from receptionist.workers.jobs.housekeeping import housekeeping
from receptionist.workers.jobs.metering import meter_usage
from receptionist.workers.jobs.notifications import send_notification


class WorkerSettings:
    settings = get_settings()
    parsed = urllib.parse.urlparse(settings.redis_url)
    
    from arq.connections import RedisSettings
    redis_settings = RedisSettings(host=parsed.hostname or "localhost", port=parsed.port or 6379, database=0)
    
    functions = [send_notification, calendar_sync, meter_usage, process_dsr]
    cron_jobs = [cron(housekeeping, minute={0, 15, 30, 45})]

    @staticmethod
    async def on_startup(ctx: dict[str, Any]) -> None:
        ctx["dispatcher_task"] = asyncio.create_task(dispatcher_loop())

    @staticmethod
    async def on_shutdown(ctx: dict[str, Any]) -> None:
        task = ctx.get("dispatcher_task")
        if task:
            task.cancel()
