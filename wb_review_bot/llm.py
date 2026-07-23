from __future__ import annotations

import httpx

COMPLETION_URL = "https://llm.api.cloud.yandex.net/foundationModels/v1/completion"
MODEL = "yandexgpt-lite"


def _build_system_prompt(platform: str) -> str:
    return (
        f"Ты — специалист поддержки продавца на маркетплейсе {platform}. "
        "Пишешь короткие, вежливые и человечные ответы на отзывы и вопросы покупателей. "
        "Без канцелярита и извинений через слово. Если отзыв негативный — сначала "
        "признай проблему, затем предложи решение (обмен/возврат/обращение в поддержку). "
        "Если отзыв позитивный — поблагодари коротко, без спама эмодзи. "
        "На вопросы отвечай по существу, точно и коротко. Ответ на русском, 1-4 предложения."
    )


def _build_user_prompt(kind: str, text: str, rating: int | None, product_name: str | None) -> str:
    lines = []
    if product_name:
        lines.append(f"Товар: {product_name}")
    if kind == "review":
        if rating is not None:
            lines.append(f"Оценка: {rating}/5")
        lines.append(f"Текст отзыва: {text}")
        lines.append("\nНапиши ответ на этот отзыв продавца покупателю.")
    else:
        lines.append(f"Текст вопроса: {text}")
        lines.append("\nНапиши ответ продавца на этот вопрос покупателя.")
    return "\n".join(lines)


def generate_reply(
    kind: str,
    text: str,
    rating: int | None,
    product_name: str | None,
    api_key: str,
    folder_id: str,
    platform: str = "Wildberries",
) -> str:
    payload = {
        "modelUri": f"gpt://{folder_id}/{MODEL}/latest",
        "completionOptions": {"stream": False, "temperature": 0.3, "maxTokens": "400"},
        "messages": [
            {"role": "system", "text": _build_system_prompt(platform)},
            {"role": "user", "text": _build_user_prompt(kind, text, rating, product_name)},
        ],
    }
    headers = {
        "Authorization": f"Api-Key {api_key}",
        "x-folder-id": folder_id,
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=30) as client:
        resp = client.post(COMPLETION_URL, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
    return data["result"]["alternatives"][0]["message"]["text"].strip()
