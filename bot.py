import asyncio
from datetime import datetime, timedelta
import os

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton
from dotenv import load_dotenv

from database import (
    init_db,
    add_user,
    add_task,
    get_tasks_by_date,
    get_all_users,
    delete_task,
    complete_task,
    get_due_reminders,
    mark_reminded_24h,
    mark_reminded_3h,
)

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN")

if not TOKEN:
    raise ValueError("BOT_TOKEN not found in .env file")

bot = Bot(token=TOKEN)
dp = Dispatcher()

user_states = {}
user_data = {}

tracked_chat_messages = {}
personal_chat_by_user = {}

main_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="Добавить задачу")],
        [KeyboardButton(text="Сегодня"), KeyboardButton(text="Завтра")],
        [KeyboardButton(text="На дату"), KeyboardButton(text="Удалить")],
        [KeyboardButton(text="Выполнено"), KeyboardButton(text="Очистить чат")],
        [KeyboardButton(text="Отмена")],
    ],
    resize_keyboard=True
)


def state_key_from_message(message: Message):
    return (message.chat.id, message.from_user.id)


def remember_chat_for_user(message: Message):
    if message.chat.type == "private":
        personal_chat_by_user[message.from_user.id] = message.chat.id


def register_tracked_message(chat_id: int, message_id: int):
    if chat_id not in tracked_chat_messages:
        tracked_chat_messages[chat_id] = []

    if message_id not in tracked_chat_messages[chat_id]:
        tracked_chat_messages[chat_id].append(message_id)


def track_user_message(message: Message):
    register_tracked_message(message.chat.id, message.message_id)
    remember_chat_for_user(message)


async def send_with_keyboard(message: Message, text: str):
    sent = await message.answer(text, reply_markup=main_keyboard)
    register_tracked_message(sent.chat.id, sent.message_id)
    return sent


async def restore_keyboard(chat_id: int, text: str = "Меню готово 👇"):
    sent = await bot.send_message(chat_id=chat_id, text=text, reply_markup=main_keyboard)
    register_tracked_message(chat_id, sent.message_id)
    return sent


async def safe_delete_message(chat_id: int, message_id: int):
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
    except Exception:
        pass

    if chat_id in tracked_chat_messages and message_id in tracked_chat_messages[chat_id]:
        try:
            tracked_chat_messages[chat_id].remove(message_id)
        except ValueError:
            pass


async def clear_tracked_chat_history(chat_id: int):
    message_ids = tracked_chat_messages.get(chat_id, []).copy()
    for message_id in message_ids:
        await safe_delete_message(chat_id, message_id)
    tracked_chat_messages[chat_id] = []


async def clear_chat_and_restore_menu(chat_id: int):
    await clear_tracked_chat_history(chat_id)
    await restore_keyboard(chat_id, "🧹 Чат очищен. Кнопки снова готовы 👇")


def is_valid_date(date_text: str) -> bool:
    try:
        datetime.strptime(date_text, "%d.%m.%y")
        return True
    except ValueError:
        return False


def is_valid_time(time_text: str) -> bool:
    try:
        datetime.strptime(time_text, "%H:%M")
        return True
    except ValueError:
        return False


def is_valid_task_id(text: str) -> bool:
    return text.isdigit()


def normalize_date(date_text: str) -> str:
    return datetime.strptime(date_text, "%d.%m.%y").strftime("%Y-%m-%d")


def display_date(date_text: str) -> str:
    return datetime.strptime(date_text, "%Y-%m-%d").strftime("%d.%m.%y")


def format_status(status: str) -> str:
    return "✅ выполнено" if status == "done" else "🕓 запланировано"


def format_tasks_message(target_date: str, tasks, title_prefix: str = "🗂️ Задачи") -> str:
    shown_date = display_date(target_date)

    if not tasks:
        return f"{title_prefix} на {shown_date}\n\nПока задач нет 🙂"

    lines = [f"{title_prefix} на {shown_date}\n"]

    for task in tasks:
        task_id, task_text, task_date, task_time, status, reminded_24h, reminded_3h = task

        card = [
            "━━━━━━━━━━",
            f"🆔 #{task_id}",
            f"🕒 Время: {task_time}",
            f"📌 Задача: {task_text}",
            f"📍 Статус: {format_status(status)}",
        ]

        lines.append("\n".join(card))

    return "\n\n".join(lines)


def format_reminder_message(task_text: str, task_date: str, task_time: str, reminder_type: str) -> str:
    shown_date = display_date(task_date)

    if reminder_type == "24h":
        prefix = "⏰ Напоминание за сутки"
    else:
        prefix = "⏰ Напоминание за 3 часа"

    return (
        f"{prefix}\n\n"
        f"📌 Задача: {task_text}\n"
        f"📅 Дата: {shown_date}\n"
        f"🕒 Время: {task_time}"
    )


@dp.message(CommandStart())
async def cmd_start(message: Message):
    track_user_message(message)
    await add_user(message.from_user.id)
    await send_with_keyboard(
        message,
        "Привет! Теперь я планировщик задач ✨\n\n"
        "Как это работает:\n"
        "1. Нажми «Добавить задачу»\n"
        "2. Напиши текст задачи\n"
        "3. Введи дату в формате 11.05.26\n"
        "4. Введи время в формате 11:15\n\n"
        "Я напомню за сутки и за 3 часа."
    )


@dp.message(Command("menu"))
async def cmd_menu(message: Message):
    track_user_message(message)
    await add_user(message.from_user.id)
    await send_with_keyboard(message, "Открываю меню 👇")


@dp.message(F.text == "Добавить задачу")
async def btn_add_task(message: Message):
    track_user_message(message)
    key = state_key_from_message(message)
    user_states[key] = "waiting_for_task_text"
    user_data[key] = {}

    await send_with_keyboard(
        message,
        "✍️ Напиши текст задачи.\n\n"
        "Например:\n"
        "Позвонить в страховую\n"
        "Записаться к врачу\n"
        "Оплатить интернет"
    )


@dp.message(F.text == "Сегодня")
async def btn_today(message: Message):
    track_user_message(message)
    target = datetime.now().strftime("%Y-%m-%d")
    tasks = await get_tasks_by_date(message.from_user.id, target, only_planned=False)
    text = format_tasks_message(target, tasks, title_prefix="🗂️ Задачи")
    await send_with_keyboard(message, text)


@dp.message(F.text == "Завтра")
async def btn_tomorrow(message: Message):
    track_user_message(message)
    target = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    tasks = await get_tasks_by_date(message.from_user.id, target, only_planned=False)
    text = format_tasks_message(target, tasks, title_prefix="🗂️ Задачи")
    await send_with_keyboard(message, text)


@dp.message(F.text == "На дату")
async def btn_on_date(message: Message):
    track_user_message(message)
    key = state_key_from_message(message)
    user_states[key] = "waiting_for_show_date"
    user_data[key] = {}
    await send_with_keyboard(
        message,
        "📅 Введи дату в формате ДД.ММ.ГГ\n"
        "Пример: 11.05.26"
    )


@dp.message(F.text == "Удалить")
async def btn_delete(message: Message):
    track_user_message(message)
    key = state_key_from_message(message)
    user_states[key] = "waiting_for_delete_id"
    user_data[key] = {}
    await send_with_keyboard(
        message,
        "🗑️ Введи номер задачи, которую нужно удалить\n"
        "Пример: 3"
    )


@dp.message(F.text == "Выполнено")
async def btn_complete(message: Message):
    track_user_message(message)
    key = state_key_from_message(message)
    user_states[key] = "waiting_for_complete_id"
    user_data[key] = {}
    await send_with_keyboard(
        message,
        "✅ Введи номер задачи, которую нужно отметить выполненной\n"
        "Пример: 3"
    )


@dp.message(F.text == "Очистить чат")
async def btn_clear_chat(message: Message):
    track_user_message(message)

    key = state_key_from_message(message)
    user_states.pop(key, None)
    user_data.pop(key, None)

    await clear_chat_and_restore_menu(message.chat.id)


@dp.message(F.text == "Отмена")
async def btn_cancel(message: Message):
    track_user_message(message)
    key = state_key_from_message(message)
    user_states.pop(key, None)
    user_data.pop(key, None)
    await send_with_keyboard(message, "❌ Текущий ввод отменён.")


async def reminder_loop():
    while True:
        now = datetime.now()
        rows = await get_due_reminders(now.strftime("%Y-%m-%d"), now.strftime("%H:%M"))

        for row in rows:
            task_id, telegram_user_id, task_text, task_date, task_time, reminded_24h, reminded_3h = row

            event_dt = datetime.strptime(f"{task_date} {task_time}", "%Y-%m-%d %H:%M")
            delta = event_dt - now
            total_seconds = delta.total_seconds()

            chat_id = personal_chat_by_user.get(telegram_user_id)
            if not chat_id:
                continue

            # Напоминание за 24 часа: окно +/- 5 минут
            if 23 * 3600 + 55 * 60 <= total_seconds <= 24 * 3600 + 5 * 60 and reminded_24h == 0:
                text = format_reminder_message(task_text, task_date, task_time, "24h")
                sent = await bot.send_message(chat_id=chat_id, text=text)
                register_tracked_message(sent.chat.id, sent.message_id)
                await mark_reminded_24h(task_id)

            # Напоминание за 3 часа: окно +/- 5 минут
            if 2 * 3600 + 55 * 60 <= total_seconds <= 3 * 3600 + 5 * 60 and reminded_3h == 0:
                text = format_reminder_message(task_text, task_date, task_time, "3h")
                sent = await bot.send_message(chat_id=chat_id, text=text)
                register_tracked_message(sent.chat.id, sent.message_id)
                await mark_reminded_3h(task_id)

        await asyncio.sleep(60)


@dp.message()
async def handle_flow(message: Message):
    key = state_key_from_message(message)

    if key not in user_states:
        return

    track_user_message(message)

    if not message.text:
        await send_with_keyboard(message, "Пожалуйста, отправь текстовое сообщение.")
        return

    state = user_states[key]
    text = message.text.strip()

    if state == "waiting_for_task_text":
        user_data[key]["task_text"] = text
        user_states[key] = "waiting_for_task_date"

        await send_with_keyboard(
            message,
            "📅 Теперь введи дату в формате ДД.ММ.ГГ\n"
            "Пример: 11.05.26"
        )
        return

    if state == "waiting_for_task_date":
        if not is_valid_date(text):
            await send_with_keyboard(
                message,
                "⚠️ Неверный формат даты.\n"
                "Введи дату в формате ДД.ММ.ГГ\n"
                "Пример: 11.05.26"
            )
            return

        user_data[key]["task_date"] = normalize_date(text)
        user_states[key] = "waiting_for_task_time"

        await send_with_keyboard(
            message,
            "🕒 Теперь введи время в формате ЧЧ:ММ\n"
            "Пример: 11:15"
        )
        return

    if state == "waiting_for_task_time":
        if not is_valid_time(text):
            await send_with_keyboard(
                message,
                "⚠️ Неверный формат времени.\n"
                "Введи время в формате ЧЧ:ММ\n"
                "Пример: 11:15"
            )
            return

        saved = await add_task(
            telegram_user_id=message.from_user.id,
            task_text=user_data[key]["task_text"],
            task_date=user_data[key]["task_date"],
            task_time=text,
        )

        user_states.pop(key, None)
        user_data.pop(key, None)

        if saved:
            await send_with_keyboard(message, "✅ Задача сохранена.")
        else:
            await send_with_keyboard(message, "⚠️ Такая задача уже существует и не была добавлена.")
        return

    if state == "waiting_for_show_date":
        if not is_valid_date(text):
            await send_with_keyboard(
                message,
                "⚠️ Неверный формат даты.\n"
                "Введи дату в формате ДД.ММ.ГГ\n"
                "Пример: 11.05.26"
            )
            return

        normalized = normalize_date(text)

        user_states.pop(key, None)
        user_data.pop(key, None)

        tasks = await get_tasks_by_date(message.from_user.id, normalized, only_planned=False)
        text_out = format_tasks_message(normalized, tasks, title_prefix="🗂️ Задачи")
        await send_with_keyboard(message, text_out)
        return

    if state == "waiting_for_delete_id":
        if not is_valid_task_id(text):
            await send_with_keyboard(
                message,
                "⚠️ Номер задачи должен быть числом.\n"
                "Пример: 3"
            )
            return

        deleted_count = await delete_task(message.from_user.id, int(text))
        user_states.pop(key, None)
        user_data.pop(key, None)

        if deleted_count:
            await send_with_keyboard(message, "🗑️ Задача удалена.")
        else:
            await send_with_keyboard(message, "⚠️ Задача с таким номером не найдена.")
        return

    if state == "waiting_for_complete_id":
        if not is_valid_task_id(text):
            await send_with_keyboard(
                message,
                "⚠️ Номер задачи должен быть числом.\n"
                "Пример: 3"
            )
            return

        updated_count = await complete_task(message.from_user.id, int(text))
        user_states.pop(key, None)
        user_data.pop(key, None)

        if updated_count:
            await send_with_keyboard(message, "✅ Задача отмечена как выполненная.")
        else:
            await send_with_keyboard(message, "⚠️ Задача с таким номером не найдена.")
        return


async def main():
    await init_db()
    asyncio.create_task(reminder_loop())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
