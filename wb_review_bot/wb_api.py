from __future__ import annotations

import asyncio
from datetime import datetime

import httpx

BASE_URL = "https://feedbacks-api.wildberries.ru"
MAX_PAGES = 10  # защита от бесконечной пагинации
RATE_LIMIT_PAUSE = 1.1  # WB: не больше 1 запроса/сек на отзывы+вопросы суммарно


def _created_at(item: dict) -> datetime:
    return datetime.fromisoformat(item["createdDate"].replace("Z", "+00:00"))


class WBClient:
    def __init__(self, api_token: str):
        self._headers = {
            "Authorization": api_token,
            "Content-Type": "application/json",
        }

    async def get_reviews(self, take: int = 20) -> list[dict]:
        return await self._list("/api/v1/feedbacks", "feedbacks", take)

    async def get_questions(self, take: int = 20) -> list[dict]:
        return await self._list("/api/v1/questions", "questions", take)

    async def _list(self, path: str, items_key: str, take: int) -> list[dict]:
        params = {"isAnswered": "false", "take": take, "skip": 0, "order": "dateDesc"}
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(f"{BASE_URL}{path}", headers=self._headers, params=params)
            resp.raise_for_status()
            data = resp.json().get("data") or {}
        return data.get(items_key) or []

    async def get_reviews_since(self, since: datetime) -> list[dict]:
        return await self._paginate("/api/v1/feedbacks", "feedbacks", since)

    async def get_questions_since(self, since: datetime) -> list[dict]:
        return await self._paginate("/api/v1/questions", "questions", since)

    async def _paginate(self, path: str, items_key: str, since: datetime) -> list[dict]:
        url = f"{BASE_URL}{path}"
        take = 100
        skip = 0
        result = []
        async with httpx.AsyncClient(timeout=30) as client:
            for page in range(MAX_PAGES):
                if page:
                    await asyncio.sleep(RATE_LIMIT_PAUSE)
                params = {"isAnswered": "false", "take": take, "skip": skip, "order": "dateDesc"}
                resp = await client.get(url, headers=self._headers, params=params)
                resp.raise_for_status()
                items = (resp.json().get("data") or {}).get(items_key) or []
                if not items:
                    break
                result.extend(item for item in items if _created_at(item) >= since)
                if len(items) < take:
                    break
                skip += take
        return result

    async def answer_review(self, review_id: str, text: str) -> None:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                f"{BASE_URL}/api/v1/feedbacks/answer",
                headers=self._headers,
                json={"id": review_id, "text": text},
            )
            resp.raise_for_status()

    async def answer_question(self, question_id: str, text: str) -> None:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.patch(
                f"{BASE_URL}/api/v1/questions",
                headers=self._headers,
                json={"id": question_id, "answer": {"text": text}, "state": "wbRu"},
            )
            resp.raise_for_status()
