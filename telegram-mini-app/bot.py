import asyncio
import json
import logging
import os
from pathlib import Path
from urllib.parse import urlparse

from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandStart
from aiogram.types import KeyboardButton, Message, ReplyKeyboardMarkup, WebAppInfo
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
        input_field_placeholder="Откройте мини-приложение",
    )
    await message.answer(
        "Привет! В мини-приложении можно посмотреть услуги и отправить заявку.",
        reply_markup=keyboard,
    )


@dp.message(Command("id"))
async def show_user_id(message: Message) -> None:
    if message.from_user:
        await message.answer(f"Ваш Telegram ID: {message.from_user.id}")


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

    name = clean_field(payload.get("name"), 100)
    contact = clean_field(payload.get("contact"), 100)
    task = clean_field(payload.get("task"), 100)
    budget = clean_field(payload.get("budget"), 100)
    description = clean_field(payload.get("message"), 1200)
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

    try:
        await bot.send_message(chat_id=ADMIN_CHAT_ID, text=admin_text)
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
