import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone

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
POLL_INTERVAL_SECONDS = int(os.environ.get("POLL_INTERVAL_SECONDS", "300"))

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


async def _notify(context: ContextTypes.DEFAULT_TYPE, kind: str, item_id: str, item: dict) -> None:
    text = item.get("text", "")
    nm_id = item.get("nmId")
    product_name = (item.get("productDetails") or {}).get("productName")
    rating = item.get("productValuation") if kind == "review" else None

    pending = context.application.bot_data["pending"]
    pending[_pending_key(kind, item_id)] = {
        "text": text,
        "rating": rating,
        "product_name": f"{product_name} (арт. {nm_id})" if product_name else (f"Артикул {nm_id}" if nm_id else None),
    }
    if len(pending) > 2000:
        for stale_key in list(pending.keys())[: len(pending) - 2000]:
            del pending[stale_key]
    storage.save_pending(pending)

    if kind == "review":
        title = "🆕 Новый отзыв на Wildberries"
        meta = f"Оценка: {RATING_STARS.get(rating, rating)}\n" if rating else ""
    else:
        title = "🆕 Новый вопрос на Wildberries"
        meta = ""

    product_line = f"Товар: {product_name} (арт. {nm_id})\n" if product_name else (f"Артикул: {nm_id}\n" if nm_id else "")
    message = f"{title}\n{product_line}{meta}\n{text}"

    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton("🤖 Сгенерировать ответ", callback_data=f"gen:{kind}:{item_id}")]]
    )
    await context.bot.send_message(chat_id=TELEGRAM_CHAT_ID, text=message, reply_markup=keyboard)


async def on_generate_click(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    _, kind, item_id = query.data.split(":", maxsplit=2)
    item = context.application.bot_data["pending"].get(_pending_key(kind, item_id))
    if item is None:
        await query.message.reply_text(
            "Не нашёл текст этого отзыва/вопроса (бот перезапускался?). "
            "Дождитесь следующего уведомления."
        )
        return

    await query.edit_message_reply_markup(reply_markup=None)
    await query.message.reply_text("Генерирую ответ…")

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
    await query.message.reply_text(f"✏️ Черновик ответа:\n\n{draft}")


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


def main() -> None:
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    application.bot_data["wb"] = WBClient(WB_API_TOKEN)
    application.bot_data["pending"] = storage.load_pending()

    application.add_handler(CallbackQueryHandler(on_generate_click, pattern=r"^gen:"))
    application.add_handler(CommandHandler("week", cmd_week))
    application.job_queue.run_repeating(poll_wb, interval=POLL_INTERVAL_SECONDS, first=5)

    log.info("Бот запущен, опрос Wildberries каждые %s сек.", POLL_INTERVAL_SECONDS)
    application.run_polling()


if __name__ == "__main__":
    main()
