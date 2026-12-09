import asyncio
import json
import logging
import os
import re
from pathlib import Path
from urllib.parse import urlparse

from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    WebAppInfo,
)
from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))

BOT_TOKEN = (os.getenv("BOT_TOKEN") or "").strip()
WEB_APP_URL = (os.getenv("WEB_APP_URL") or "").strip()
ADMIN_CHAT_ID_RAW = (os.getenv("ADMIN_CHAT_ID") or "").strip()

if not BOT_TOKEN:
    raise RuntimeError("Заполните BOT_TOKEN в файле .env")
if not WEB_APP_URL or urlparse(WEB_APP_URL).scheme != "https":
    raise RuntimeError("WEB_APP_URL должен быть публичным HTTPS-адресом Mini App")
try:
    ADMIN_CHAT_ID = int(ADMIN_CHAT_ID_RAW)
except ValueError as exc:
    raise RuntimeError("ADMIN_CHAT_ID должен быть числовым Telegram ID") from exc
if ADMIN_CHAT_ID == 0:
    raise RuntimeError("Укажите Telegram ID пользователя или группы в ADMIN_CHAT_ID в файле .env")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("azat-mini-app")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


def clean_field(value: object, limit: int) -> str:
    """Convert untrusted form data to short, plain text."""
    if not isinstance(value, str):
        return "—"
    cleaned = " ".join(value.split())
    return cleaned[:limit] or "—"


@dp.message(CommandStart())
async def start(message: Message) -> None:
    keyboard = ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(
                    text="Открыть Azat Digital",
                    web_app=WebAppInfo(url=WEB_APP_URL),
                )
            ]
        ],
        resize_keyboard=True,
        is_persistent=True,
        one_time_keyboard=False,
        input_field_placeholder="Откройте мини-приложение",
    )
    await message.answer(
        "Привет! В мини-приложении можно посмотреть услуги и отправить заявку.",
        reply_markup=keyboard,
    )


@dp.message(Command("id"))
async def show_user_id(message: Message) -> None:
    lines = [f"ID этого чата: {message.chat.id}"]
    if message.from_user:
        lines.append(f"Ваш Telegram ID: {message.from_user.id}")
    await message.answer("\n".join(lines))


@dp.message(F.web_app_data)
async def receive_lead(message: Message) -> None:
    if not message.web_app_data or not message.from_user:
        return

    try:
        payload = json.loads(message.web_app_data.data)
    except (json.JSONDecodeError, TypeError):
        logger.warning("Received invalid Web App JSON from user %s", message.from_user.id)
        await message.answer("Не удалось прочитать заявку. Пожалуйста, отправьте её ещё раз.")
        return

    if not isinstance(payload, dict) or payload.get("type") != "azat_digital_lead":
        logger.warning("Received unexpected Web App payload from user %s", message.from_user.id)
        await message.answer("Не удалось обработать заявку. Пожалуйста, попробуйте ещё раз.")
        return

    if payload.get("consent") is not True:
        await message.answer("Для отправки заявки нужно подтвердить согласие на обработку данных.")
        return

    required_fields = ("name", "contact", "task", "budget")
    if any(not isinstance(payload.get(key), str) or not payload[key].strip() for key in required_fields):
        await message.answer("В заявке не хватает обязательных данных. Пожалуйста, пройдите её ещё раз.")
        return

    name = clean_field(payload.get("name"), 100)
    contact = clean_field(payload.get("contact"), 100)
    task = clean_field(payload.get("task"), 100)
    budget = clean_field(payload.get("budget"), 100)
    description = clean_field(payload.get("message"), 1200)
    phone_digits = re.sub(r"\D", "", contact)
    is_telegram = re.fullmatch(r"@[A-Za-z][A-Za-z0-9_]{4,31}", contact) is not None
    if not is_telegram and not 10 <= len(phone_digits) <= 15:
        await message.answer("Проверьте контакт: укажите телефон с кодом страны или Telegram-ник вида @username.")
        return

    username = f"@{message.from_user.username}" if message.from_user.username else "не указан"
    full_name = clean_field(message.from_user.full_name, 120)

    admin_text = (
        "Новая заявка · Azat Digital\n\n"
        f"Имя: {name}\n"
        f"Контакт: {contact}\n"
        f"Направление: {task}\n"
        f"Бюджет: {budget}\n"
        f"Комментарий: {description}\n\n"
        f"Telegram: {username}\n"
        f"Имя в Telegram: {full_name}\n"
        f"ID пользователя: {message.from_user.id}"
    )

    reply_markup = None
    if message.from_user.username:
        reply_markup = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="Написать клиенту",
                        url=f"https://t.me/{message.from_user.username}",
                    )
                ]
            ]
        )

    try:
        await bot.send_message(
            chat_id=ADMIN_CHAT_ID,
            text=admin_text,
            reply_markup=reply_markup,
        )
    except TelegramAPIError:
        logger.exception("Could not deliver a lead to ADMIN_CHAT_ID")
        await message.answer(
            "Заявку не удалось доставить. Попробуйте написать Азату напрямую в Telegram."
        )
        return

    await message.answer(
        "Спасибо! Заявка отправлена Азату — он свяжется с вами.\n\n"
        "Ваш подарок: бесплатный аудит текущей воронки продаж."
    )


async def main() -> None:
    await dp.start_polling(bot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot stopped")
