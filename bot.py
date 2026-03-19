import asyncio
import os
from datetime import date, timedelta, datetime

from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton
from dotenv import load_dotenv

from database import init_db, add_user, add_visit, get_visits_by_date, get_all_users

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
        [KeyboardButton(text="Отмена"), KeyboardButton(text="Проверить рассылку")]
    ],
    resize_keyboard=True
)


@dp.message(CommandStart())
async def cmd_start(message: Message):
    await add_user(message.from_user.id)

    await message.answer(
        "Привет! Я помогу хранить адреса на поездки.\n\n"
        "Кнопки:\n"
        "Добавить — новая поездка\n"
        "Сегодня — список на сегодня\n"
        "Завтра — список на завтра\n"
        "Отмена — прервать текущий ввод\n"
        "Проверить рассылку — тест утреннего сообщения",
        reply_markup=main_keyboard
    )


@dp.message(Command("add"))
async def cmd_add(message: Message):
    user_id = message.from_user.id
    user_states[user_id] = "waiting_for_date"
    user_data[user_id] = {}

    await message.answer(
        "Введи дату поездки в формате ГГГГ-ММ-ДД\n"
        "Пример: 2026-03-20",
        reply_markup=main_keyboard
    )


@dp.message(Command("today"))
async def cmd_today(message: Message):
    await send_visits_for_date(message, date.today().isoformat(), "сегодня")


@dp.message(Command("tomorrow"))
async def cmd_tomorrow(message: Message):
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    await send_visits_for_date(message, tomorrow, "завтра")


@dp.message(Command("cancel"))
async def cmd_cancel(message: Message):
    user_id = message.from_user.id
    user_states.pop(user_id, None)
    user_data.pop(user_id, None)
    await message.answer("Текущий ввод отменён.", reply_markup=main_keyboard)


@dp.message(lambda message: message.text == "Добавить")
async def btn_add(message: Message):
    await cmd_add(message)


@dp.message(lambda message: message.text == "Сегодня")
async def btn_today(message: Message):
    await send_visits_for_date(message, date.today().isoformat(), "сегодня")


@dp.message(lambda message: message.text == "Завтра")
async def btn_tomorrow(message: Message):
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    await send_visits_for_date(message, tomorrow, "завтра")


@dp.message(lambda message: message.text == "Отмена")
async def btn_cancel(message: Message):
    await cmd_cancel(message)


@dp.message(lambda message: message.text == "Проверить рассылку")
async def btn_test_digest(message: Message):
    await send_morning_digest_for_user(message.from_user.id)
    await message.answer("Тест рассылки отправлен.", reply_markup=main_keyboard)


async def send_visits_for_date(message: Message, target_date: str, label: str):
    visits = await get_visits_by_date(message.from_user.id, target_date)

    if not visits:
        await message.answer(f"На {label} записей нет.", reply_markup=main_keyboard)
        return

    lines = [f"Адреса на {target_date}:\n"]

    for visit in visits:
        visit_id, visit_time, address, postal_code, note = visit
        lines.append(
            f"{visit_id}. {visit_time} | {address} | {postal_code or '-'} | {note or '-'}"
        )

    await message.answer("\n".join(lines), reply_markup=main_keyboard)


async def send_morning_digest_for_user(telegram_user_id: int):
    today = date.today().isoformat()
    visits = await get_visits_by_date(telegram_user_id, today)

    if not visits:
        text = f"Доброе утро. На {today} записей нет."
    else:
        lines = [f"Доброе утро. Адреса на {today}:\n"]
        for visit in visits:
            visit_id, visit_time, address, postal_code, note = visit
            lines.append(
                f"{visit_id}. {visit_time} | {address} | {postal_code or '-'} | {note or '-'}"
            )
        text = "\n".join(lines)

    await bot.send_message(chat_id=telegram_user_id, text=text)


async def send_morning_digest_to_all_users():
    users = await get_all_users()

    for telegram_user_id in users:
        try:
            await send_morning_digest_for_user(telegram_user_id)
        except Exception as e:
            print(f"Не удалось отправить сообщение пользователю {telegram_user_id}: {e}")


async def scheduler_loop():
    while True:
        now = datetime.now()
        current_time = now.strftime("%H:%M")

        if current_time == "07:00":
            await send_morning_digest_to_all_users()
            await asyncio.sleep(60)

        await asyncio.sleep(10)


@dp.message()
async def handle_add_flow(message: Message):
    user_id = message.from_user.id

    if user_id not in user_states:
        return

    state = user_states[user_id]
    text = message.text.strip()

    if state == "waiting_for_date":
        user_data[user_id]["visit_date"] = text
        user_states[user_id] = "waiting_for_time"
        await message.answer("Теперь введи время в формате ЧЧ:ММ\nПример: 09:30")
        return

    if state == "waiting_for_time":
        user_data[user_id]["visit_time"] = text
        user_states[user_id] = "waiting_for_address"
        await message.answer("Теперь введи адрес")
        return

    if state == "waiting_for_address":
        user_data[user_id]["address"] = text
        user_states[user_id] = "waiting_for_postal_code"
        await message.answer("Теперь введи почтовый индекс")
        return

    if state == "waiting_for_postal_code":
        user_data[user_id]["postal_code"] = text
        user_states[user_id] = "waiting_for_note"
        await message.answer("Теперь введи комментарий или напиши '-' если комментария нет")
        return

    if state == "waiting_for_note":
        user_data[user_id]["note"] = "" if text == "-" else text

        await add_visit(
            telegram_user_id=message.from_user.id,
            visit_date=user_data[user_id]["visit_date"],
            visit_time=user_data[user_id]["visit_time"],
            address=user_data[user_id]["address"],
            postal_code=user_data[user_id]["postal_code"],
            note=user_data[user_id]["note"],
        )

        user_states.pop(user_id, None)
        user_data.pop(user_id, None)

        await message.answer("Поездка сохранена.", reply_markup=main_keyboard)
        return


async def main():
    await init_db()
    asyncio.create_task(scheduler_loop())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
