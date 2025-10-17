from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from telegram.constants import ParseMode
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler,
                          ContextTypes, ConversationHandler, MessageHandler,
                          PicklePersistence, filters)

from .config import settings
from .db import SessionLocal
from .models import Base, ParcelEvent
from .repo import Repository
from .scrapers import Carrier
from .tracking_service import check_and_update_parcel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class States(Enum):
    CHOOSING_CARRIER = 1
    ENTER_TRACKING = 2
    ENTER_ALIAS = 3
    EDIT_ALIAS = 4
    EDIT_TRACKING = 5


@dataclass
class Ctx:
    session: Session
    repo: Repository


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    with SessionLocal() as session:
        repo = Repository(session)
        repo.create_schema()
        user = repo.get_or_create_user(chat_id)

    await list_parcels(update, context)


def carrier_keyboard():
    buttons = [
        [InlineKeyboardButton("Chronopost", callback_data=f"carrier:{Carrier.CHRONOPOST.value}")],
        [InlineKeyboardButton("BRT", callback_data=f"carrier:{Carrier.BRT.value}")],
    ]
    return InlineKeyboardMarkup(buttons)


async def list_parcels(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    with SessionLocal() as session:
        repo = Repository(session)
        repo.create_schema()
        user = repo.get_or_create_user(chat_id)
        parcels = repo.list_parcels(user)

    if not parcels:
        text = (
            "You are not tracking any parcels yet.\n"
            "Use /add to add a new parcel."
        )
        await update.effective_chat.send_message(text)
        return

    lines = ["Your tracked parcels:"]
    keyboard = []
    for p in parcels:
        title = p.alias or f"{p.carrier.upper()} {p.tracking_number}"
        status = p.last_status or "(no status)"
        lines.append(f"- {title}: {status}")
        keyboard.append([
            InlineKeyboardButton("Check", callback_data=f"check:{p.id}"),
            InlineKeyboardButton("Edit", callback_data=f"edit:{p.id}"),
            InlineKeyboardButton("Delete", callback_data=f"delete:{p.id}"),
        ])
    keyboard.append([InlineKeyboardButton("Add new parcel", callback_data="add")])

    await update.effective_chat.send_message(
        "\n".join(lines), reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def add_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_chat.send_message(
        "Choose the carrier:", reply_markup=carrier_keyboard()
    )
    return States.CHOOSING_CARRIER.value


async def carrier_chosen(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    _, carrier = query.data.split(":", 1)
    context.user_data["carrier"] = carrier
    await query.edit_message_text(f"Carrier: {carrier}. Now send the tracking number.")
    return States.ENTER_TRACKING.value


async def tracking_entered(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tracking = update.message.text.strip()
    context.user_data["tracking_number"] = tracking
    await update.effective_chat.send_message(
        "Optionally send a short alias (name) for this parcel, or /skip.")
    return States.ENTER_ALIAS.value


async def alias_entered(update: Update, context: ContextTypes.DEFAULT_TYPE):
    alias = update.message.text.strip()
    context.user_data["alias"] = alias
    return await _save_parcel(update, context)


async def alias_skipped(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["alias"] = None
    return await _save_parcel(update, context)


async def _save_parcel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    carrier = context.user_data.get("carrier")
    tracking_number = context.user_data.get("tracking_number")
    alias = context.user_data.get("alias")

    with SessionLocal() as session:
        repo = Repository(session)
        repo.create_schema()
        user = repo.get_or_create_user(chat_id)
        parcel = repo.add_parcel(user, carrier=carrier, tracking_number=tracking_number, alias=alias)
        # Initial fetch
        from .scrapers import Carrier as CarrierEnum
        from .tracking_service import check_and_update_parcel as do_check
        summary = do_check(session, parcel.id)

    await update.effective_chat.send_message(
        f"Saved. Current status:\n{summary or 'No details yet.'}"
    )

    await list_parcels(update, context)
    return ConversationHandler.END


async def handle_check(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    _, parcel_id = query.data.split(":", 1)
    with SessionLocal() as session:
        summary = check_and_update_parcel(session, int(parcel_id))
        # fetch recent history
        events = (
            session.execute(
                select(ParcelEvent)
                .where(ParcelEvent.parcel_id == int(parcel_id))
                .order_by(ParcelEvent.event_time.desc().nullslast(), ParcelEvent.id.desc())
                .limit(10)
            )
            .scalars()
            .all()
        )
    history = ""
    if events:
        items = []
        for e in events:
            ts = e.event_time.isoformat(sep=" ", timespec="minutes") if e.event_time else ""
            loc = f" ({e.location})" if e.location else ""
            items.append(f"- {ts} {e.status_text}{loc}")
        history = "\n\nHistory (latest 10):\n" + "\n".join(items)
    await query.edit_message_text((summary or "No details yet.") + history)


async def handle_delete(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    _, parcel_id = query.data.split(":", 1)
    with SessionLocal() as session:
        repo = Repository(session)
        repo.create_schema()
        user = repo.get_or_create_user(update.effective_chat.id)
        parcel = repo.get_parcel(int(parcel_id), user)
        if parcel:
            repo.delete_parcel(parcel)
            await query.edit_message_text("Deleted.")
        else:
            await query.edit_message_text("Not found.")


async def handle_edit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    _, parcel_id = query.data.split(":", 1)
    context.user_data["edit_id"] = int(parcel_id)
    await query.edit_message_text("Send new alias (or /skip).")
    return States.EDIT_ALIAS.value


async def edit_alias_entered(update: Update, context: ContextTypes.DEFAULT_TYPE):
    alias = update.message.text.strip()
    edit_id = context.user_data.get("edit_id")
    if edit_id is None:
        await update.effective_chat.send_message("Nothing to edit.")
        return ConversationHandler.END
    with SessionLocal() as session:
        repo = Repository(session)
        repo.create_schema()
        user = repo.get_or_create_user(update.effective_chat.id)
        parcel = repo.get_parcel(int(edit_id), user)
        if parcel:
            repo.update_parcel_alias(parcel, alias)
    await update.effective_chat.send_message("Alias updated. Send new tracking number (or /skip).")
    return States.EDIT_TRACKING.value


async def edit_alias_skipped(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_chat.send_message("Send new tracking number (or /skip).")
    return States.EDIT_TRACKING.value


async def edit_tracking_entered(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tracking = update.message.text.strip()
    edit_id = context.user_data.get("edit_id")
    if edit_id is None:
        await update.effective_chat.send_message("Nothing to edit.")
        return ConversationHandler.END
    with SessionLocal() as session:
        repo = Repository(session)
        repo.create_schema()
        user = repo.get_or_create_user(update.effective_chat.id)
        parcel = repo.get_parcel(int(edit_id), user)
        if parcel:
            repo.update_parcel_tracking(parcel, tracking)
            summary = check_and_update_parcel(session, parcel.id)
        else:
            summary = None
    await update.effective_chat.send_message((summary or "Updated.") + "\n")
    await list_parcels(update, context)
    return ConversationHandler.END


async def edit_tracking_skipped(update: Update, context: ContextTypes.DEFAULT_TYPE):
    edit_id = context.user_data.get("edit_id")
    with SessionLocal() as session:
        summary = check_and_update_parcel(session, int(edit_id)) if edit_id else None
    await update.effective_chat.send_message((summary or "No changes.") + "\n")
    await list_parcels(update, context)
    return ConversationHandler.END


async def add_inline(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("Choose the carrier:", reply_markup=carrier_keyboard())
    return States.CHOOSING_CARRIER.value


async def unknown(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_chat.send_message("Unknown command. Use /start, /add")


def build_app() -> Application:
    persistence = PicklePersistence(filepath=".bot_state.pkl")
    app = Application.builder().token(settings.bot_token).persistence(persistence).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("list", list_parcels))

    conv_add = ConversationHandler(
        entry_points=[CommandHandler("add", add_cmd)],
        states={
            States.CHOOSING_CARRIER.value: [CallbackQueryHandler(carrier_chosen, pattern=r"^carrier:")],
            States.ENTER_TRACKING.value: [MessageHandler(filters.TEXT & ~filters.COMMAND, tracking_entered)],
            States.ENTER_ALIAS.value: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, alias_entered),
                CommandHandler("skip", alias_skipped),
            ],
        },
        fallbacks=[CommandHandler("cancel", unknown)],
        name="add_conv",
        persistent=True,
    )
    conv_edit = ConversationHandler(
        entry_points=[CallbackQueryHandler(handle_edit, pattern=r"^edit:")],
        states={
            States.EDIT_ALIAS.value: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, edit_alias_entered),
                CommandHandler("skip", edit_alias_skipped),
            ],
            States.EDIT_TRACKING.value: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, edit_tracking_entered),
                CommandHandler("skip", edit_tracking_skipped),
            ],
        },
        fallbacks=[CommandHandler("cancel", unknown)],
        name="edit_conv",
        persistent=True,
    )
    app.add_handler(conv_add)
    app.add_handler(conv_edit)

    app.add_handler(CallbackQueryHandler(add_inline, pattern=r"^add$"))
    app.add_handler(CallbackQueryHandler(handle_check, pattern=r"^check:"))
    app.add_handler(CallbackQueryHandler(handle_delete, pattern=r"^delete:"))

    app.add_handler(MessageHandler(filters.COMMAND, unknown))
    return app


async def periodic_check(context: ContextTypes.DEFAULT_TYPE):
    with SessionLocal() as session:
        repo = Repository(session)
        repo.create_schema()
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
                        await context.bot.send_message(chat_id=chat_id, text=summary)
                except Exception:
                    logger.exception("Periodic check failed for parcel %s", parcel_id)


def run():
    app = build_app()
    # schedule periodic checks
    app.job_queue.run_repeating(periodic_check, interval=settings.poll_interval_minutes * 60, first=30)
    app.run_polling()


if __name__ == "__main__":
    run()
