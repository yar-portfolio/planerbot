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

        cursor = await db.execute("PRAGMA table_info(visits)")
        columns = await cursor.fetchall()
        column_names = [column[1] for column in columns]

        if "status" not in column_names:
            await db.execute("""
                ALTER TABLE visits
                ADD COLUMN status TEXT NOT NULL DEFAULT 'planned'
            """)

        await db.execute("""
            UPDATE visits
            SET status = 'planned'
            WHERE status IS NULL OR status = ''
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
    await add_user(telegram_user_id)
    user_id = await get_user_db_id(telegram_user_id)

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO visits (user_id, visit_date, visit_time, address, postal_code, note, status)
            VALUES (?, ?, ?, ?, ?, ?, 'planned')
        """, (user_id, visit_date, visit_time, address, postal_code, note))
        await db.commit()


async def get_visits_by_date(telegram_user_id, visit_date, only_planned=False):
    await add_user(telegram_user_id)
    user_id = await get_user_db_id(telegram_user_id)

    query = """
        SELECT id, visit_time, address, postal_code, note, status
        FROM visits
        WHERE user_id = ? AND visit_date = ?
    """
    params = [user_id, visit_date]

    if only_planned:
        query += " AND status = 'planned'"

    query += " ORDER BY visit_time"

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(query, params)
        rows = await cursor.fetchall()
        return rows


async def delete_visit(telegram_user_id, visit_id):
    await add_user(telegram_user_id)
    user_id = await get_user_db_id(telegram_user_id)

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("""
            DELETE FROM visits
            WHERE id = ? AND user_id = ?
        """, (visit_id, user_id))
        await db.commit()
        return cursor.rowcount


async def complete_visit(telegram_user_id, visit_id):
    await add_user(telegram_user_id)
    user_id = await get_user_db_id(telegram_user_id)

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("""
            UPDATE visits
            SET status = 'done'
            WHERE id = ? AND user_id = ?
        """, (visit_id, user_id))
        await db.commit()
        return cursor.rowcount


async def get_all_users():
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("""
            SELECT telegram_user_id FROM users
        """)
        rows = await cursor.fetchall()
        return [row[0] for row in rows]
