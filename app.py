"""FLOW REMINDER: Telegram bot, Mini App API and reminder scheduler."""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import sqlite3
import time
from datetime import datetime
from urllib.parse import parse_qsl
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# =========================================================
# 1. Настройки проекта
# =========================================================
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip()
TIMEZONE = os.getenv("TIMEZONE", "Europe/Moscow")
DEV_MODE = os.getenv("DEV_MODE", "false").lower() == "true"
DB_PATH = os.getenv("DB_PATH", "reminders.db")
TZ = ZoneInfo(TIMEZONE)

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("flow-reminder")

bot = Bot(BOT_TOKEN) if BOT_TOKEN else None
dp = Dispatcher()
api = FastAPI(title="FLOW REMINDER")
app = api
api.mount("/static", StaticFiles(directory="static"), name="static")


# =========================================================
# 2. Работа с базой данных
# =========================================================
def db():
    """Открывает соединение с SQLite."""
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    """Создаёт таблицу напоминаний и индекс при первом запуске."""
    with db() as con:
        con.execute(
            """CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                task TEXT NOT NULL,
                remind_at REAL NOT NULL,
                next_send_at REAL NOT NULL,
                interval_minutes INTEGER NOT NULL DEFAULT 2,
                status TEXT NOT NULL DEFAULT 'active',
                created_at REAL NOT NULL
            )"""
        )
        con.execute(
            "CREATE INDEX IF NOT EXISTS due_idx ON reminders(status, next_send_at)"
        )


# =========================================================
# 3. Проверка пользователя Telegram
# =========================================================
def validate_init_data(init_data: str):
    """Проверяет подпись Telegram Mini App и возвращает Telegram user ID."""
    if DEV_MODE and not init_data:
        return int(os.getenv("DEV_USER_ID", "100000001"))

    if not BOT_TOKEN or not init_data:
        raise HTTPException(401, "Открой Mini App через Telegram")

    values = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = values.pop("hash", None)
    if not received_hash:
        raise HTTPException(401, "Некорректные данные Telegram")

    data_check = "\n".join(f"{key}={value}" for key, value in sorted(values.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    calculated = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(calculated, received_hash):
        raise HTTPException(401, "Не удалось проверить Telegram")

    try:
        user = json.loads(values["user"])
        return int(user["id"])
    except Exception:
        raise HTTPException(401, "Не удалось определить пользователя")


async def current_user(request: Request):
    """Получает ID пользователя из заголовка Mini App."""
    init_data = request.headers.get("X-Telegram-Init-Data", "")
    return validate_init_data(init_data)


# =========================================================
# 4. API: главная страница и модель данных
# =========================================================
@api.get("/")
async def home():
    return FileResponse("static/index.html")


class ReminderIn(BaseModel):
    task: str
    remind_at: int
    interval_minutes: int = 2


# =========================================================
# 5. API: получение напоминаний и история
# =========================================================
@api.get("/api/reminders")
async def list_reminders(request: Request):
    user_id = await current_user(request)
    with db() as con:
        rows = con.execute(
            """SELECT * FROM reminders
               WHERE user_id = ? AND status = 'active'
               ORDER BY remind_at""",
            (user_id,),
        ).fetchall()
    return [dict(row) for row in rows]


@api.get("/api/history")
async def history(request: Request):
    user_id = await current_user(request)
    with db() as con:
        rows = con.execute(
            """SELECT * FROM reminders
               WHERE user_id = ? AND status != 'active'
               ORDER BY created_at DESC LIMIT 50""",
            (user_id,),
        ).fetchall()
    return [dict(row) for row in rows]


# =========================================================
# 6. API: создание, подтверждение, перенос и удаление
# =========================================================
@api.post("/api/reminders")
async def create_reminder(data: ReminderIn, request: Request):
    user_id = await current_user(request)
    task = data.task.strip()

    if not task or len(task) > 500:
        raise HTTPException(400, "Текст должен содержать от 1 до 500 символов")
    if data.remind_at <= int(time.time()):
        raise HTTPException(400, "Выбери время в будущем")
    if data.interval_minutes not in (1, 2, 5, 10, 15, 30, 60):
        raise HTTPException(400, "Недопустимый интервал")

    with db() as con:
        cursor = con.execute(
            """INSERT INTO reminders (
                user_id, task, remind_at, next_send_at,
                interval_minutes, status, created_at
            ) VALUES (?, ?, ?, ?, ?, 'active', ?)""",
            (
                user_id,
                task,
                data.remind_at,
                data.remind_at,
                data.interval_minutes,
                time.time(),
            ),
        )
        reminder_id = cursor.lastrowid

    return {"id": reminder_id, "ok": True}


@api.post("/api/reminders/{rid}/done")
async def done(rid: int, request: Request):
    user_id = await current_user(request)
    with db() as con:
        cursor = con.execute(
            """UPDATE reminders SET status = 'done'
               WHERE id = ? AND user_id = ? AND status = 'active'""",
            (rid, user_id),
        )
    if not cursor.rowcount:
        raise HTTPException(404, "Напоминание не найдено")
    return {"ok": True}


@api.post("/api/reminders/{rid}/snooze")
async def snooze(rid: int, request: Request):
    user_id = await current_user(request)
    with db() as con:
        cursor = con.execute(
            """UPDATE reminders SET next_send_at = ?
               WHERE id = ? AND user_id = ? AND status = 'active'""",
            (time.time() + 600, rid, user_id),
        )
    if not cursor.rowcount:
        raise HTTPException(404, "Напоминание не найдено")
    return {"ok": True}


@api.delete("/api/reminders/{rid}")
async def delete(rid: int, request: Request):
    user_id = await current_user(request)
    with db() as con:
        cursor = con.execute(
            """UPDATE reminders SET status = 'cancelled'
               WHERE id = ? AND user_id = ? AND status = 'active'""",
            (rid, user_id),
        )
    if not cursor.rowcount:
        raise HTTPException(404, "Напоминание не найдено")
    return {"ok": True}


# =========================================================
# 7. Telegram: команда /start и кнопка открытия Mini App
# =========================================================
@dp.message(CommandStart())
async def start(message: Message):
    if not WEBAPP_URL:
        await message.answer(
            "Mini App ещё не настроен. Добавь WEBAPP_URL в переменные окружения."
        )
        return

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Открыть FLOW REMINDER",
                    web_app=WebAppInfo(url=WEBAPP_URL),
                )
            ]
        ]
    )
    await message.answer(
        "Твой личный центр напоминаний готов.",
        reply_markup=keyboard,
    )


# =========================================================
# 8. Планировщик: отправка повторных уведомлений
# =========================================================
async def reminder_loop():
    while True:
        now = time.time()
        with db() as con:
            due_reminders = con.execute(
                """SELECT * FROM reminders
                   WHERE status = 'active' AND next_send_at <= ?
                   ORDER BY next_send_at LIMIT 100""",
                (now,),
            ).fetchall()

        for reminder in due_reminders:
            if not bot:
                continue

            try:
                local_time = datetime.fromtimestamp(
                    reminder["remind_at"], TZ
                ).strftime("%d.%m.%Y в %H:%M")

                keyboard = InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            InlineKeyboardButton(
                                text="✓ Я вспомнил",
                                callback_data=f"done:{reminder['id']}",
                            )
                        ],
                        [
                            InlineKeyboardButton(
                                text="Отложить на 10 минут",
                                callback_data=f"snooze:{reminder['id']}",
                            )
                        ],
                    ]
                )

                # Telegram user ID используется как ID личного чата с ботом.
                await bot.send_message(
                    reminder["user_id"],
                    f"🔔 НАПОМИНАНИЕ\n\n{reminder['task']}\n\nЗапланировано: {local_time}",
                    reply_markup=keyboard,
                )

                with db() as con:
                    con.execute(
                        """UPDATE reminders SET next_send_at = ?
                           WHERE id = ? AND status = 'active'""",
                        (
                            time.time() + reminder["interval_minutes"] * 60,
                            reminder["id"],
                        ),
                    )

            except TelegramAPIError:
                log.exception("Не удалось отправить напоминание %s", reminder["id"])
                with db() as con:
                    con.execute(
                        """UPDATE reminders SET next_send_at = ?
                           WHERE id = ? AND status = 'active'""",
                        (time.time() + 60, reminder["id"]),
                    )

        await asyncio.sleep(3)


# =========================================================
# 9. Telegram: обработка кнопок в уведомлении
# =========================================================
@dp.callback_query(F.data.startswith("done:"))
async def done_button(callback):
    reminder_id = int(callback.data.split(":")[1])
    with db() as con:
        con.execute(
            """UPDATE reminders SET status = 'done'
               WHERE id = ? AND user_id = ? AND status = 'active'""",
            (reminder_id, callback.from_user.id),
        )

    await callback.answer("Подтверждено! Повторы остановлены.")
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass


@dp.callback_query(F.data.startswith("snooze:"))
async def snooze_button(callback):
    reminder_id = int(callback.data.split(":")[1])
    with db() as con:
        con.execute(
            """UPDATE reminders SET next_send_at = ?
               WHERE id = ? AND user_id = ? AND status = 'active'""",
            (time.time() + 600, reminder_id, callback.from_user.id),
        )

    await callback.answer("Отложено на 10 минут.")
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass


# =========================================================
# 10. Запуск и остановка фоновых задач
# =========================================================
async def run_bot():
    if bot:
        await dp.start_polling(bot)


@api.on_event("startup")
async def startup():
    init_db()
    if bot:
        asyncio.create_task(reminder_loop())
        asyncio.create_task(run_bot())


@api.on_event("shutdown")
async def shutdown():
    if bot:
        await bot.session.close()
