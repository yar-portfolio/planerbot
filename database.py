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
            CREATE TABLE IF NOT EXISTS visits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                visit_date TEXT NOT NULL,
                visit_time TEXT NOT NULL,
                address TEXT NOT NULL,
                postal_code TEXT,
                note TEXT,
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


async def add_visit(telegram_user_id, visit_date, visit_time, address, postal_code, note):
    user_id = await get_user_db_id(telegram_user_id)

    if user_id is None:
        return

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO visits (user_id, visit_date, visit_time, address, postal_code, note)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (user_id, visit_date, visit_time, address, postal_code, note))
        await db.commit()


async def get_visits_by_date(telegram_user_id, visit_date):
    user_id = await get_user_db_id(telegram_user_id)

    if user_id is None:
        return []

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("""
            SELECT id, visit_time, address, postal_code, note
            FROM visits
            WHERE user_id = ? AND visit_date = ?
            ORDER BY visit_time
        """, (user_id, visit_date))
        rows = await cursor.fetchall()
        return rows


async def get_all_users():
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("""
            SELECT telegram_user_id FROM users
        """)
        rows = await cursor.fetchall()
        return [row[0] for row in rows]
