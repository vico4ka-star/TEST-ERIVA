import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from datetime import time as dtime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from llm import generate_reply
from wb_api import WBClient
import storage

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("wb_review_bot")

TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
WB_API_TOKEN = os.environ["WB_API_TOKEN"]
YANDEX_API_KEY = os.environ["YANDEX_API_KEY"]
YANDEX_FOLDER_ID = os.environ["YANDEX_FOLDER_ID"]
DIGEST_HOUR = int(os.environ.get("DIGEST_HOUR", "12"))
DIGEST_MINUTE = int(os.environ.get("DIGEST_MINUTE", "0"))
DIGEST_TIMEZONE = os.environ.get("DIGEST_TIMEZONE", "Europe/Moscow")

RATING_STARS = {1: "⭐", 2: "⭐⭐", 3: "⭐⭐⭐", 4: "⭐⭐⭐⭐", 5: "⭐⭐⭐⭐⭐"}


def _pending_key(kind: str, item_id: str) -> str:
    return f"{kind}:{item_id}"


async def poll_wb(context: ContextTypes.DEFAULT_TYPE) -> None:
    wb: WBClient = context.application.bot_data["wb"]
    state = storage.load_state()

    try:
        reviews = await wb.get_reviews()
    except Exception:
        log.exception("Не удалось получить отзывы из WB")
        reviews = []

    try:
        questions = await wb.get_questions()
    except Exception:
        log.exception("Не удалось получить вопросы из WB")
        questions = []

    for review in reviews:
        review_id = str(review["id"])
        if storage.is_seen(state, "review", review_id):
            continue
        storage.mark_seen(state, "review", review_id)
        await _notify(context, "review", review_id, review)

    for question in questions:
        question_id = str(question["id"])
        if storage.is_seen(state, "question", question_id):
            continue
        storage.mark_seen(state, "question", question_id)
        await _notify(context, "question", question_id, question)

    storage.save_state(state)


def _item_fields(kind: str, item: dict) -> dict:
    text = item.get("text", "")
    nm_id = item.get("nmId")
    product_name = (item.get("productDetails") or {}).get("productName")
    rating = item.get("productValuation") if kind == "review" else None
    product_label = f"{product_name} (арт. {nm_id})" if product_name else (f"Артикул {nm_id}" if nm_id else None)
    return {"text": text, "nm_id": nm_id, "product_name": product_name, "rating": rating, "product_label": product_label}


def _format_message(kind: str, title: str, fields: dict) -> str:
    meta = f"Оценка: {RATING_STARS.get(fields['rating'], fields['rating'])}\n" if fields["rating"] else ""
    product_line = (
        f"Товар: {fields['product_name']} (арт. {fields['nm_id']})\n"
        if fields["product_name"]
        else (f"Артикул: {fields['nm_id']}\n" if fields["nm_id"] else "")
    )
    return f"{title}\n{product_line}{meta}\n{fields['text']}"


async def _notify(context: ContextTypes.DEFAULT_TYPE, kind: str, item_id: str, item: dict) -> None:
    fields = _item_fields(kind, item)

    pending = context.application.bot_data["pending"]
    pending[_pending_key(kind, item_id)] = {
        "text": fields["text"],
        "rating": fields["rating"],
        "product_name": fields["product_label"],
    }
    if len(pending) > 2000:
        for stale_key in list(pending.keys())[: len(pending) - 2000]:
            del pending[stale_key]
    storage.save_pending(pending)

    title = "🆕 Новый отзыв на Wildberries" if kind == "review" else "🆕 Новый вопрос на Wildberries"
    message = _format_message(kind, title, fields)

    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton("🤖 Сгенерировать ответ", callback_data=f"gen:{kind}:{item_id}")]]
    )
    await context.bot.send_message(chat_id=TELEGRAM_CHAT_ID, text=message, reply_markup=keyboard)


async def _send_with_draft(context: ContextTypes.DEFAULT_TYPE, kind: str, item: dict) -> None:
    fields = _item_fields(kind, item)

    title = "📝 Отзыв на Wildberries" if kind == "review" else "📝 Вопрос на Wildberries"
    message = _format_message(kind, title, fields)
    sent = await context.bot.send_message(chat_id=TELEGRAM_CHAT_ID, text=message)

    draft = await asyncio.to_thread(
        generate_reply,
        kind,
        fields["text"],
        fields["rating"],
        fields["product_label"],
        YANDEX_API_KEY,
        YANDEX_FOLDER_ID,
        "Wildberries",
    )
    await context.bot.send_message(
        chat_id=TELEGRAM_CHAT_ID,
        text=f"✏️ Черновик ответа:\n\n{draft}",
        reply_to_message_id=sent.message_id,
    )


async def on_generate_click(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    _, kind, item_id = query.data.split(":", maxsplit=2)
    item = context.application.bot_data["pending"].get(_pending_key(kind, item_id))
    if item is None:
        await query.message.reply_text(
            "Не нашёл текст этого отзыва/вопроса (бот перезапускался?). "
            "Дождитесь следующего уведомления.",
            reply_to_message_id=query.message.message_id,
        )
        return

    await query.edit_message_reply_markup(reply_markup=None)
    await query.message.reply_text("Генерирую ответ…", reply_to_message_id=query.message.message_id)

    draft = await asyncio.to_thread(
        generate_reply,
        kind,
        item["text"],
        item["rating"],
        item["product_name"],
        YANDEX_API_KEY,
        YANDEX_FOLDER_ID,
        "Wildberries",
    )
    await query.message.reply_text(
        f"✏️ Черновик ответа:\n\n{draft}",
        reply_to_message_id=query.message.message_id,
    )


async def cmd_week(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if str(update.effective_chat.id) != TELEGRAM_CHAT_ID:
        return

    wb: WBClient = context.application.bot_data["wb"]
    since = datetime.now(timezone.utc) - timedelta(days=7)

    await update.message.reply_text("Собираю неотвеченные отзывы и вопросы за последние 7 дней…")

    reviews = await wb.get_reviews_since(since)
    questions = await wb.get_questions_since(since)

    state = storage.load_state()
    for review in sorted(reviews, key=lambda r: r["createdDate"]):
        review_id = str(review["id"])
        storage.mark_seen(state, "review", review_id)
        await _notify(context, "review", review_id, review)

    for question in sorted(questions, key=lambda q: q["createdDate"]):
        question_id = str(question["id"])
        storage.mark_seen(state, "question", question_id)
        await _notify(context, "question", question_id, question)
    storage.save_state(state)

    await update.message.reply_text(
        f"Готово: {len(reviews)} отзывов и {len(questions)} вопросов за неделю."
    )


async def cmd_last20(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if str(update.effective_chat.id) != TELEGRAM_CHAT_ID:
        return

    wb: WBClient = context.application.bot_data["wb"]

    await update.message.reply_text(
        "Собираю последние 20 неотвеченных отзывов и 20 неотвеченных вопросов "
        "и генерирую черновики ответов на каждый — это займёт пару минут…"
    )

    reviews = await wb.get_reviews(take=20)
    questions = await wb.get_questions(take=20)

    state = storage.load_state()
    for review in reviews:
        storage.mark_seen(state, "review", str(review["id"]))
        await _send_with_draft(context, "review", review)
    for question in questions:
        storage.mark_seen(state, "question", str(question["id"]))
        await _send_with_draft(context, "question", question)
    storage.save_state(state)

    await update.message.reply_text(
        f"Готово: {len(reviews)} отзывов и {len(questions)} вопросов с черновиками ответов."
    )


def main() -> None:
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    application.bot_data["wb"] = WBClient(WB_API_TOKEN)
    application.bot_data["pending"] = storage.load_pending()

    application.add_handler(CallbackQueryHandler(on_generate_click, pattern=r"^gen:"))
    application.add_handler(CommandHandler("week", cmd_week))
    application.add_handler(CommandHandler("last20", cmd_last20))
    digest_time = dtime(hour=DIGEST_HOUR, minute=DIGEST_MINUTE, tzinfo=ZoneInfo(DIGEST_TIMEZONE))
    application.job_queue.run_daily(poll_wb, time=digest_time)

    log.info("Бот запущен, ежедневная проверка Wildberries в %02d:%02d (%s).", DIGEST_HOUR, DIGEST_MINUTE, DIGEST_TIMEZONE)
    application.run_polling()


if __name__ == "__main__":
    main()
