import aiosqlite

DB_PATH = "planner.db"


async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_user_id INTEGER NOT NULL UNIQUE
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                task_text TEXT NOT NULL,
                task_date TEXT NOT NULL,
                task_time TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'planned',
                reminded_24h INTEGER NOT NULL DEFAULT 0,
                reminded_3h INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)
        await db.commit()


async def add_user(telegram_user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT OR IGNORE INTO users (telegram_user_id)
            VALUES (?)
        """, (telegram_user_id,))
        await db.commit()


async def get_user_db_id(telegram_user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("""
            SELECT id FROM users
            WHERE telegram_user_id = ?
        """, (telegram_user_id,))
        row = await cursor.fetchone()
        return row[0] if row else None


async def task_exists(telegram_user_id, task_text, task_date, task_time):
    await add_user(telegram_user_id)
    user_id = await get_user_db_id(telegram_user_id)

    normalized_text = task_text.strip().lower()

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("""
            SELECT id
            FROM tasks
            WHERE user_id = ?
              AND LOWER(TRIM(task_text)) = ?
              AND task_date = ?
              AND task_time = ?
            LIMIT 1
        """, (user_id, normalized_text, task_date, task_time))
        row = await cursor.fetchone()
        return row is not None


async def add_task(telegram_user_id, task_text, task_date, task_time):
    await add_user(telegram_user_id)
    user_id = await get_user_db_id(telegram_user_id)

    if await task_exists(telegram_user_id, task_text, task_date, task_time):
        return False

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO tasks (user_id, task_text, task_date, task_time, status, reminded_24h, reminded_3h)
            VALUES (?, ?, ?, ?, 'planned', 0, 0)
        """, (user_id, task_text, task_date, task_time))
        await db.commit()

    return True


async def get_tasks_by_date(telegram_user_id, task_date, only_planned=False):
    await add_user(telegram_user_id)
    user_id = await get_user_db_id(telegram_user_id)

    query = """
        SELECT id, task_text, task_date, task_time, status, reminded_24h, reminded_3h
        FROM tasks
        WHERE user_id = ? AND task_date = ?
    """
    params = [user_id, task_date]

    if only_planned:
        query += " AND status = 'planned'"

    query += " ORDER BY task_time"

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(query, params)
        return await cursor.fetchall()


async def delete_task(telegram_user_id, task_id):
    await add_user(telegram_user_id)
    user_id = await get_user_db_id(telegram_user_id)

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("""
            DELETE FROM tasks
            WHERE id = ? AND user_id = ?
        """, (task_id, user_id))
        await db.commit()
        return cursor.rowcount


async def complete_task(telegram_user_id, task_id):
    await add_user(telegram_user_id)
    user_id = await get_user_db_id(telegram_user_id)

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("""
            UPDATE tasks
            SET status = 'done'
            WHERE id = ? AND user_id = ?
        """, (task_id, user_id))
        await db.commit()
        return cursor.rowcount


async def get_all_users():
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("""
            SELECT telegram_user_id FROM users
        """)
        rows = await cursor.fetchall()
        return [row[0] for row in rows]


async def get_due_reminders(now_date, now_time):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("""
            SELECT
                tasks.id,
                users.telegram_user_id,
                tasks.task_text,
                tasks.task_date,
                tasks.task_time,
                tasks.reminded_24h,
                tasks.reminded_3h
            FROM tasks
            JOIN users ON tasks.user_id = users.id
            WHERE tasks.status = 'planned'
        """)
        rows = await cursor.fetchall()
        return rows


async def mark_reminded_24h(task_id):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            UPDATE tasks
            SET reminded_24h = 1
            WHERE id = ?
        """, (task_id,))
        await db.commit()


async def mark_reminded_3h(task_id):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            UPDATE tasks
            SET reminded_3h = 1
            WHERE id = ?
        """, (task_id,))
        await db.commit()
