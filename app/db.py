from pathlib import Path

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

SCHEMA = Path(__file__).with_name("schema.sql")


def create_pool(url: str) -> AsyncConnectionPool:
    return AsyncConnectionPool(url, open=False, kwargs={"row_factory": dict_row})


async def init_schema(pool: AsyncConnectionPool) -> None:
    async with pool.connection() as conn:
        await conn.execute(SCHEMA.read_text(encoding="utf-8"))


async def save_event(pool: AsyncConnectionPool, event: dict, payload: dict) -> bool:
    """Зберігає подію. False, якщо вона вже була (повторна доставка)."""
    async with pool.connection() as conn:
        cursor = await conn.execute(
            """
            INSERT INTO events (id, type, created_at, account_id, authorization_id,
                                refund_id, amount, currency, merchant, payload)
            VALUES (%(id)s, %(type)s, %(created_at)s, %(account_id)s,
                    %(authorization_id)s, %(refund_id)s, %(amount)s,
                    %(currency)s, %(merchant)s, %(payload)s)
            ON CONFLICT DO NOTHING
            """,
            {**event, "payload": Jsonb(payload)},
        )
        return cursor.rowcount == 1


async def fetch_balance(pool: AsyncConnectionPool, account_id: str) -> dict | None:
    # Один SQL-запит = один узгоджений знімок бази
    async with pool.connection() as conn:
        cursor = await conn.execute(
            """
            SELECT
                (SELECT currency FROM events
                  WHERE account_id = %(id)s AND type = 'account.funded'
                  ORDER BY created_at, id LIMIT 1) AS currency,
                (SELECT coalesce(sum(amount), 0) FROM events
                  WHERE account_id = %(id)s AND type = 'account.funded') AS funded,
                coalesce(sum(authorized_amount)
                         FILTER (WHERE status = 'pending'), 0) AS pending,
                coalesce(sum(captured_amount), 0) AS captured,
                coalesce(sum(refunded_amount), 0) AS refunded
            FROM authorizations
            WHERE account_id = %(id)s
            """,
            {"id": account_id},
        )
        row = await cursor.fetchone()
    # немає жодного поповнення = рахунку не існує
    return row if row["currency"] is not None else None


async def fetch_transactions(pool: AsyncConnectionPool, account_id: str) -> list[dict]:
    async with pool.connection() as conn:
        cursor = await conn.execute(
            """
            SELECT authorization_id, merchant, currency, status, authorized_amount,
                   captured_amount, refunded_amount, created_at
            FROM authorizations
            WHERE account_id = %(id)s AND created_at IS NOT NULL
            ORDER BY created_at, authorization_id
            """,
            {"id": account_id},
        )
        return await cursor.fetchall()
