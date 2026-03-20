import asyncio
import os
import re
from datetime import date, timedelta, datetime

from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton
from dotenv import load_dotenv

from database import (
    init_db,
    add_user,
    add_visit,
    get_visits_by_date,
    get_all_users,
    delete_visit,
    complete_visit,
)

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN")

if not TOKEN:
    raise ValueError("BOT_TOKEN not found in .env file")

bot = Bot(token=TOKEN)
dp = Dispatcher()

user_states = {}
user_data = {}

main_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="Добавить")],
        [KeyboardButton(text="Сегодня"), KeyboardButton(text="Завтра")],
        [KeyboardButton(text="На дату"), KeyboardButton(text="Удалить")],
        [KeyboardButton(text="Выполнено"), KeyboardButton(text="Отмена")],
        [KeyboardButton(text="Проверить рассылку")]
    ],
    resize_keyboard=True
)


def is_valid_date(date_text: str) -> bool:
    try:
        datetime.strptime(date_text, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def is_valid_visit_id(text: str) -> bool:
    return text.isdigit()


def format_status(status: str) -> str:
    return "✅ выполнено" if status == "done" else "🕓 запланировано"


def normalize_spaces(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def remove_once(text: str, value: str) -> str:
    return re.sub(re.escape(value), " ", text, count=1, flags=re.IGNORECASE)


def extract_date_and_time_and_address(raw_text: str):
    text = raw_text.strip()
    text = text.replace("\n", " ")
    text = normalize_spaces(text)

    # 1. Ищем дату
    date_patterns = [
        (r"\b(\d{4}-\d{2}-\d{2})\b", "%Y-%m-%d"),
        (r"\b(\d{2}\.\d{2}\.\d{4})\b", "%d.%m.%Y"),
        (r"\b(\d{2}-\d{2}-\d{4})\b", "%d-%m-%Y"),
    ]

    found_date = None
    found_date_raw = None

    for pattern, fmt in date_patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            found_date_raw = match.group(1)
            found_date = datetime.strptime(found_date_raw, fmt).strftime("%Y-%m-%d")
            break

    if not found_date:
        return None, None, None, "Не удалось распознать дату."

    # 2. Удаляем дату из строки перед поиском времени
    working_text = text
    working_text = remove_once(working_text, found_date_raw)
    working_text = normalize_spaces(working_text)

    # 3. Ищем время только в оставшемся тексте
    time_patterns = [
        r"\bum\s*(\d{1,2}[:.]\d{2})\s*uhr\b",
        r"\bum\s*(\d{1,2}[:.]\d{2})\b",
        r"\b(\d{1,2}[:.]\d{2})\s*uhr\b",
        r"\b(\d{1,2}[:.]\d{2})\b",
    ]

    found_time = None
    found_time_raw = None

    for pattern in time_patterns:
        match = re.search(pattern, working_text, flags=re.IGNORECASE)
        if match:
            found_time_raw = match.group(1)
            normalized_time = found_time_raw.replace(".", ":")
            try:
                found_time = datetime.strptime(normalized_time, "%H:%M").strftime("%H:%M")
                break
            except ValueError:
                continue

    if not found_time:
        return None, None, None, "Не удалось распознать время."

    # 4. Чистим адрес
    address = working_text
    address = re.sub(r"\bum\b", " ", address, flags=re.IGNORECASE)
    address = re.sub(r"\buhr\b", " ", address, flags=re.IGNORECASE)

    if found_time_raw:
        address = remove_once(address, found_time_raw)

    address = re.sub(r"\s*,\s*", ", ", address)
    address = re.sub(r"\s+", " ", address)
    address = address.strip(" ,.-")

    if not address:
        return None, None, None, "Не удалось распознать адрес."

    return found_date, found_time, address, None


def format_visits_message(target_date: str, visits, title_prefix: str = "📍 Адреса") -> str:
    if not visits:
        return f"{title_prefix} на {target_date}\n\nПока записей нет 🙂"

    lines = [f"{title_prefix} на {target_date}\n"]

    for visit in visits:
        visit_id, visit_time, address, postal_code, note, status = visit

        card = [
            f"━━━━━━━━━━",
            f"🆔 #{visit_id}",
            f"🕒 Время: {visit_time}",
            f"📌 Адрес: {address}",
            f"📝 Комментарий: {note or '-'}",
            f"📍 Статус: {format_status(status)}",
        ]

        lines.append("\n".join(card))

    return "\n\n".join(lines)


def format_digest_message(target_date: str, visits) -> str:
    if not visits:
        return (
            f"🌙 Вечерняя сводка\n"
            f"📅 На {target_date}\n\n"
            f"Записей пока нет 🙂"
        )

    lines = [
        f"🌙 Вечерняя сводка",
        f"📅 План на {target_date}",
        ""
    ]

    for visit in visits:
        visit_id, visit_time, address, postal_code, note, status = visit

        card = [
            "━━━━━━━━━━",
            f"🆔 #{visit_id}",
            f"🕒 {visit_time}",
            f"📌 {address}",
            f"📝 {note or '-'}",
        ]

        lines.append("\n".join(card))

    return "\n\n".join(lines)


@dp.message(CommandStart())
async def cmd_start(message: Message):
    await add_user(message.from_user.id)

    await message.answer(
        "Привет! Я помогу хранить адреса на поездки ✨\n\n"
        "Как теперь работает добавление:\n"
        "1. Нажми 'Добавить'\n"
        "2. Отправь строку целиком, где есть дата, время и адрес\n"
        "3. Потом отдельно введи комментарий\n\n"
        "Примеры строки:\n"
        "20.03.2026, um 12.00 Uhr Burgfeldweg 2, 3006 Bern\n"
        "2026-03-20 14:00 Seestrasse 25\n"
        "20-03-2026 8:15 Badenerstrasse 55",
        reply_markup=main_keyboard
    )


@dp.message(Command("add"))
async def cmd_add(message: Message):
    user_id = message.from_user.id
    user_states[user_id] = "waiting_for_raw_line"
    user_data[user_id] = {}

    await message.answer(
        "✍️ Вставь строку целиком, где есть дата, время и адрес.\n\n"
        "Примеры:\n"
        "20.03.2026, um 12.00 Uhr Burgfeldweg 2, 3006 Bern\n"
        "2026-03-20 14:00 Seestrasse 25\n"
        "20-03-2026 8:15 Badenerstrasse 55",
        reply_markup=main_keyboard
    )


@dp.message(Command("today"))
async def cmd_today(message: Message):
    await send_visits_for_date(message, date.today().isoformat(), "сегодня", only_planned=False)


@dp.message(Command("tomorrow"))
async def cmd_tomorrow(message: Message):
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    await send_visits_for_date(message, tomorrow, "завтра", only_planned=False)


@dp.message(Command("cancel"))
async def cmd_cancel(message: Message):
    user_id = message.from_user.id
    user_states.pop(user_id, None)
    user_data.pop(user_id, None)
    await message.answer("❌ Текущий ввод отменён.", reply_markup=main_keyboard)


@dp.message(lambda message: message.text == "Добавить")
async def btn_add(message: Message):
    await cmd_add(message)


@dp.message(lambda message: message.text == "Сегодня")
async def btn_today(message: Message):
    await send_visits_for_date(message, date.today().isoformat(), "сегодня", only_planned=False)


@dp.message(lambda message: message.text == "Завтра")
async def btn_tomorrow(message: Message):
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    await send_visits_for_date(message, tomorrow, "завтра", only_planned=False)


@dp.message(lambda message: message.text == "На дату")
async def btn_on_date(message: Message):
    user_id = message.from_user.id
    user_states[user_id] = "waiting_for_show_date"
    await message.answer(
        "📅 Введи дату для просмотра в формате ГГГГ-ММ-ДД\n"
        "Пример: 2026-03-20",
        reply_markup=main_keyboard
    )


@dp.message(lambda message: message.text == "Удалить")
async def btn_delete(message: Message):
    user_id = message.from_user.id
    user_states[user_id] = "waiting_for_delete_id"
    await message.answer(
        "🗑️ Введи номер записи, которую нужно удалить\n"
        "Пример: 3",
        reply_markup=main_keyboard
    )


@dp.message(lambda message: message.text == "Выполнено")
async def btn_complete(message: Message):
    user_id = message.from_user.id
    user_states[user_id] = "waiting_for_complete_id"
    await message.answer(
        "✅ Введи номер записи, которую нужно отметить выполненной\n"
        "Пример: 3",
        reply_markup=main_keyboard
    )


@dp.message(lambda message: message.text == "Отмена")
async def btn_cancel(message: Message):
    await cmd_cancel(message)


@dp.message(lambda message: message.text == "Проверить рассылку")
async def btn_test_digest(message: Message):
    await send_evening_digest_for_user(message.from_user.id)
    await message.answer("🌙 Тест вечерней рассылки отправлен.", reply_markup=main_keyboard)


async def send_visits_for_date(message: Message, target_date: str, label: str, only_planned: bool = False):
    visits = await get_visits_by_date(message.from_user.id, target_date, only_planned=only_planned)

    if not visits:
        await message.answer(
            f"📭 Список на {label}\n\nПока записей нет 🙂",
            reply_markup=main_keyboard
        )
        return

    text = format_visits_message(target_date, visits, title_prefix="📍 Адреса")
    await message.answer(text, reply_markup=main_keyboard)


async def send_evening_digest_for_user(telegram_user_id: int):
    target_date = (date.today() + timedelta(days=1))

    # Если завтра суббота или воскресенье — не отправляем
    if target_date.weekday() >= 5:
        return

    target_date_str = target_date.isoformat()
    visits = await get_visits_by_date(telegram_user_id, target_date_str, only_planned=True)
    text = format_digest_message(target_date_str, visits)

    await bot.send_message(chat_id=telegram_user_id, text=text)


async def send_evening_digest_to_all_users():
    target_date = (date.today() + timedelta(days=1))

    # Если завтра выходной — рассылку не делаем
    if target_date.weekday() >= 5:
        return

    users = await get_all_users()

    for telegram_user_id in users:
        try:
            await send_evening_digest_for_user(telegram_user_id)
        except Exception as e:
            print(f"Не удалось отправить сообщение пользователю {telegram_user_id}: {e}")


async def scheduler_loop():
    while True:
        now = datetime.now()
        current_time = now.strftime("%H:%M")

        if current_time == "20:00":
            await send_evening_digest_to_all_users()
            await asyncio.sleep(60)

        await asyncio.sleep(10)


@dp.message()
async def handle_add_flow(message: Message):
    user_id = message.from_user.id

    if user_id not in user_states:
        return

    if not message.text:
        await message.answer("Пожалуйста, отправь текстовое сообщение.", reply_markup=main_keyboard)
        return

    state = user_states[user_id]
    text = message.text.strip()

    if state == "waiting_for_raw_line":
        visit_date, visit_time, address, error = extract_date_and_time_and_address(text)

        if error:
            await message.answer(
                f"⚠️ {error}\n\n"
                "Попробуй снова отправить строку.\n"
                "Примеры:\n"
                "20.03.2026, um 12.00 Uhr Burgfeldweg 2, 3006 Bern\n"
                "2026-03-20 14:00 Seestrasse 25\n"
                "20-03-2026 8:15 Badenerstrasse 55",
                reply_markup=main_keyboard
            )
            return

        user_data[user_id]["visit_date"] = visit_date
        user_data[user_id]["visit_time"] = visit_time
        user_data[user_id]["address"] = address

        user_states[user_id] = "waiting_for_note"

        await message.answer(
            f"✨ Распознал так:\n\n"
            f"📅 Дата: {visit_date}\n"
            f"🕒 Время: {visit_time}\n"
            f"📌 Адрес: {address}\n\n"
            f"Теперь введи комментарий или напиши '-' если комментария нет",
            reply_markup=main_keyboard
        )
        return

    if state == "waiting_for_note":
        user_data[user_id]["note"] = "" if text == "-" else text

        await add_visit(
            telegram_user_id=message.from_user.id,
            visit_date=user_data[user_id]["visit_date"],
            visit_time=user_data[user_id]["visit_time"],
            address=user_data[user_id]["address"],
            postal_code="",
            note=user_data[user_id]["note"],
        )

        user_states.pop(user_id, None)
        user_data.pop(user_id, None)

        await message.answer("✅ Поездка сохранена.", reply_markup=main_keyboard)
        return

    if state == "waiting_for_show_date":
        if not is_valid_date(text):
            await message.answer(
                "⚠️ Неверный формат даты.\n"
                "Введи дату в формате ГГГГ-ММ-ДД\n"
                "Пример: 2026-03-20",
                reply_markup=main_keyboard
            )
            return

        user_states.pop(user_id, None)
        await send_visits_for_date(message, text, text, only_planned=False)
        return

    if state == "waiting_for_delete_id":
        if not is_valid_visit_id(text):
            await message.answer(
                "⚠️ Номер записи должен быть числом.\n"
                "Пример: 3",
                reply_markup=main_keyboard
            )
            return

        deleted_count = await delete_visit(message.from_user.id, int(text))
        user_states.pop(user_id, None)

        if deleted_count:
            await message.answer("🗑️ Запись удалена.", reply_markup=main_keyboard)
        else:
            await message.answer("⚠️ Запись с таким номером не найдена.", reply_markup=main_keyboard)
        return

    if state == "waiting_for_complete_id":
        if not is_valid_visit_id(text):
            await message.answer(
                "⚠️ Номер записи должен быть числом.\n"
                "Пример: 3",
                reply_markup=main_keyboard
            )
            return

        updated_count = await complete_visit(message.from_user.id, int(text))
        user_states.pop(user_id, None)

        if updated_count:
            await message.answer("✅ Запись отмечена как выполненная.", reply_markup=main_keyboard)
        else:
            await message.answer("⚠️ Запись с таким номером не найдена.", reply_markup=main_keyboard)
        return


async def main():
    await init_db()
    asyncio.create_task(scheduler_loop())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
