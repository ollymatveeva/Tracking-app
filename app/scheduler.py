from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from telegram import Bot

from .config import settings
from .db import SessionLocal
from .repo import Repository
from .tracking_service import check_and_update_parcel

logger = logging.getLogger(__name__)


async def notify_updates(bot: Bot):
    with SessionLocal() as session:
        repo = Repository(session)
        repo.create_schema()
        # naive: iterate users -> parcels
        users = session.execute("SELECT id, chat_id FROM users").fetchall()
        for user_id, chat_id in users:
            parcels = session.execute(
                "SELECT id FROM parcels WHERE user_id = :uid AND active = 1",
                {"uid": user_id},
            ).fetchall()
            for (parcel_id,) in parcels:
                try:
                    summary = check_and_update_parcel(session, parcel_id, only_on_change=True)
                    if summary:
                        await bot.send_message(chat_id=chat_id, text=summary)
                except Exception as e:
                    logger.exception("Scheduled check failed for parcel %s", parcel_id)


def setup_scheduler(loop):
    scheduler = AsyncIOScheduler(event_loop=loop)
    scheduler.add_job(notify_updates, IntervalTrigger(minutes=settings.poll_interval_minutes), args=[Bot(settings.bot_token)])
    scheduler.start()
    return scheduler
