"""Однократный скрипт: помечает все текущие неотвеченные отзывы/вопросы как уже
показанные, чтобы при первом запуске бот не завалил чат старыми уведомлениями.
Запуск: python3 mark_seen_initial.py
"""
import asyncio

from dotenv import load_dotenv

load_dotenv()

import os

from wb_api import WBClient
import storage


async def main() -> None:
    client = WBClient(os.environ["WB_API_TOKEN"])
    state = storage.load_state()
    for r in await client.get_reviews(take=100):
        storage.mark_seen(state, "review", str(r["id"]))
    for q in await client.get_questions(take=100):
        storage.mark_seen(state, "question", str(q["id"]))
    storage.save_state(state)
    print("готово")


if __name__ == "__main__":
    asyncio.run(main())
