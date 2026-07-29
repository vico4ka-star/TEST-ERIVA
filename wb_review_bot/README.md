# Wildberries → Telegram: уведомления об отзывах/вопросах + AI-черновики

Раз в день, в заданное время, бот проверяет магазин на Wildberries и, если
появился новый неотвеченный отзыв или вопрос, присылает его в Telegram с кнопкой
«🤖 Сгенерировать ответ». По нажатию YandexGPT пишет черновик ответа, который
вы вручную копируете в личный кабинет WB. Автоматической публикации нет —
вы полностью контролируете, что уходит покупателю.

## Установка

```bash
python3 -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env       # заполните своими ключами
```

Обязательно напишите своему боту `/start` в Telegram один раз до первого
запуска — иначе бот не сможет написать вам первым.

## Переменные окружения (`.env`)

| Переменная | Откуда взять |
|---|---|
| `WB_API_TOKEN` | seller.wildberries.ru → Настройки → Доступ к API, категория «Вопросы и отзывы» |
| `TELEGRAM_BOT_TOKEN` | @BotFather → `/newbot` |
| `TELEGRAM_CHAT_ID` | @userinfobot |
| `YANDEX_API_KEY` | console.yandex.cloud → сервисный аккаунт с ролью `ai.languageModels.user` → API-ключ (scope `yc.ai.languageModels.execute`) |
| `YANDEX_FOLDER_ID` | id каталога в Yandex Cloud (виден в URL консоли) |
| `DIGEST_HOUR` / `DIGEST_MINUTE` | время ежедневной проверки WB, по умолчанию 12:00 |
| `DIGEST_TIMEZONE` | часовой пояс для времени проверки, по умолчанию `Europe/Moscow` |

## Первый запуск

Чтобы бот не завалил чат уведомлениями обо всех текущих неотвеченных
отзывах/вопросах, пометьте их как уже виденные:

```bash
python3 mark_seen_initial.py
```

Затем запустите бота:

```bash
python3 main.py
```

Бот работает, пока запущен процесс. Команда `/week` в чате с ботом соберёт
все неотвеченные отзывы/вопросы за последние 7 дней.

## Структура

- `main.py` — Telegram-бот и цикл опроса WB
- `wb_api.py` — запросы к WB Feedbacks/Questions API
- `llm.py` — генерация черновика через YandexGPT
- `storage.py` — `state.json` (что уже показано) и `pending.json` (черновики, ожидающие генерации)

## Безопасность

`WB_API_TOKEN`, `TELEGRAM_BOT_TOKEN`, `YANDEX_API_KEY` — это пароли. Не
публикуйте их и не коммитьте `.env` (он уже в `.gitignore`). WB-токен
действует 6 месяцев — не забудьте пересоздать его вовремя.
