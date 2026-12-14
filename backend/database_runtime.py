"""Shared storage: SQLite for a local demo, PostgreSQL for containers/cloud."""
import asyncio
import hashlib
import json
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite

DB_PATH = os.getenv("DB_PATH", str(Path(__file__).with_name("highload_shop.db")))
DATABASE_URL = os.getenv("DATABASE_URL", "")
DB_SIMULATED_DELAY_MS = float(os.getenv("DB_SIMULATED_DELAY_MS", "0"))
_pool = None


class IdempotencyConflict(ValueError):
    pass


class Connection:
    def __init__(self, connection, postgres=False):
        self.connection = connection
        self.postgres = postgres

    def sql(self, query):
        if not self.postgres:
            return query
        parts = query.split("?")
        return "".join(part + (f"${i + 1}" if i < len(parts) - 1 else "")
                       for i, part in enumerate(parts))

    async def execute(self, query, args=()):
        if self.postgres:
            return await self.connection.execute(self.sql(query), *args)
        cursor = await self.connection.execute(query, args)
        await cursor.close()

    async def fetch(self, query, args=()):
        if self.postgres:
            return [dict(row) for row in await self.connection.fetch(self.sql(query), *args)]
        async with self.connection.execute(query, args) as cursor:
            return [dict(row) for row in await cursor.fetchall()]

    async def one(self, query, args=()):
        rows = await self.fetch(query, args)
        return rows[0] if rows else None


async def get_pool():
    global _pool
    if _pool is None:
        import asyncpg
        _pool = await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=10,
                                         command_timeout=15)
    return _pool


@asynccontextmanager
async def connection(write=False):
    if DATABASE_URL:
        pool = await get_pool()
        async with pool.acquire() as raw:
            async with raw.transaction():
                yield Connection(raw, True)
    else:
        Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(DB_PATH, timeout=15) as raw:
            raw.row_factory = aiosqlite.Row
            await raw.execute("PRAGMA foreign_keys=ON")
            if write:
                await raw.execute("BEGIN IMMEDIATE")
            try:
                yield Connection(raw)
                if write:
                    await raw.commit()
            except BaseException:
                if write:
                    await raw.rollback()
                raise


async def init_db():
    from database import INITIAL_PRODUCTS
    if not DATABASE_URL:
        Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(DB_PATH, timeout=15) as raw:
            await raw.execute("PRAGMA journal_mode=WAL")
    async with connection(write=True) as db:
        if db.postgres:
            # Serialize first startup/migrations across all replicas.
            await db.execute("SELECT pg_advisory_xact_lock(8473901)")
        await db.execute("""CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY, title TEXT NOT NULL, category TEXT NOT NULL,
            price INTEGER NOT NULL CHECK(price >= 0), rating DOUBLE PRECISION NOT NULL,
            reviews INTEGER NOT NULL, stock INTEGER NOT NULL CHECK(stock >= 0),
            image TEXT NOT NULL, description TEXT NOT NULL)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS orders (
            id TEXT PRIMARY KEY, customer_name TEXT NOT NULL, phone TEXT NOT NULL,
            address TEXT NOT NULL, total_amount_kzt BIGINT NOT NULL,
            items_count INTEGER NOT NULL, items_json TEXT NOT NULL,
            processed_by TEXT NOT NULL, server_port INTEGER NOT NULL,
            created_at DOUBLE PRECISION NOT NULL)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS idempotency_keys (
            key TEXT PRIMARY KEY, payload_hash TEXT NOT NULL,
            response_json TEXT NOT NULL, created_at DOUBLE PRECISION NOT NULL)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS catalog_version (
            id INTEGER PRIMARY KEY, version BIGINT NOT NULL)""")
        await db.execute("INSERT INTO catalog_version VALUES (1, 1) ON CONFLICT(id) DO NOTHING")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_orders_created ON orders(created_at)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_products_category ON products(category)")
        for product in INITIAL_PRODUCTS:
            fields = "id,title,category,price,rating,reviews,stock,image,description"
            await db.execute(f"INSERT INTO products ({fields}) VALUES (?,?,?,?,?,?,?,?,?) "
                             "ON CONFLICT(id) DO NOTHING",
                             tuple(product[key] for key in fields.split(",")))


async def close_db():
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


async def get_catalog_version():
    async with connection() as db:
        return (await db.one("SELECT version FROM catalog_version WHERE id=1"))["version"]


async def get_products_from_db(category=None, search=None):
    if DB_SIMULATED_DELAY_MS > 0:
        await asyncio.sleep(DB_SIMULATED_DELAY_MS / 1000)
    query = "SELECT * FROM products WHERE 1=1"
    args = []
    if category and category != "all":
        query += " AND category=?"
        args.append(category)
    if search:
        query += " AND (LOWER(title) LIKE ? OR LOWER(description) LIKE ?)"
        args.extend([f"%{search.lower()}%"] * 2)
    async with connection() as db:
        return await db.fetch(query + " ORDER BY id", args)


async def create_order_in_db(order_id, customer_name, phone, address, items,
                             processed_by, server_port, idempotency_key=None):
    # Canonicalize duplicate product lines; client prices never enter the hash or total.
    quantities = {}
    if not items or len(items) > 100:
        raise ValueError("Заказ должен содержать от 1 до 100 позиций")
    for item in items:
        qty, product_id = item["quantity"], item["product_id"]
        if type(qty) is not int or not 1 <= qty <= 1000 or type(product_id) is not int or product_id < 1:
            raise ValueError("Количество должно быть положительным целым числом до 1000")
        quantities[product_id] = quantities.get(product_id, 0) + qty
        if quantities[product_id] > 1000:
            raise ValueError("Слишком большое количество одного товара")
    canonical = {"customer_name": customer_name, "phone": phone, "address": address,
                 "items": sorted(quantities.items())}
    fingerprint = hashlib.sha256(json.dumps(canonical, sort_keys=True,
                                           ensure_ascii=False).encode()).hexdigest()
    async with connection(write=True) as db:
        if idempotency_key:
            if db.postgres:
                # Lock by key before checking: two replicas must return the same result.
                lock_id = int.from_bytes(hashlib.sha256(idempotency_key.encode()).digest()[:8],
                                         "big", signed=True)
                await db.execute("SELECT pg_advisory_xact_lock(?)", (lock_id,))
            previous = await db.one("SELECT * FROM idempotency_keys WHERE key=?", (idempotency_key,))
            if previous:
                if previous["payload_hash"] != fingerprint:
                    raise IdempotencyConflict("Этот Idempotency-Key уже использован для другого заказа")
                result = json.loads(previous["response_json"])
                result["idempotent_replay"] = True
                return result
        priced_items = []
        for product_id, qty in sorted(quantities.items()):
            suffix = " FOR UPDATE" if db.postgres else ""
            product = await db.one("SELECT * FROM products WHERE id=?" + suffix, (product_id,))
            if not product:
                raise ValueError(f"Товар не найден: {product_id}")
            if product["stock"] < qty:
                raise ValueError(f"Недостаточно товара: {product['title']} (остаток {product['stock']})")
            await db.execute("UPDATE products SET stock=stock-? WHERE id=?", (qty, product_id))
            priced_items.append({"product_id": product_id, "quantity": qty, "price": product["price"]})
        now = time.time()
        total = sum(item["price"] * item["quantity"] for item in priced_items)
        result = {"status": "created", "order_id": order_id, "customer": customer_name,
                  "total_amount_kzt": total, "items_count": sum(quantities.values()),
                  "processed_by": processed_by, "server_port": server_port,
                  "created_at": now, "delivery_status": "Жеткізуге дайындалуда",
                  "idempotent_replay": False}
        await db.execute("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?,?)", (
            order_id, customer_name, phone, address, total, result["items_count"],
            json.dumps(priced_items, ensure_ascii=False), processed_by, server_port, now))
        # Cache keys include this transactionally updated version. Old readers cannot
        # overwrite the new catalogue even if they finish after an order commits.
        await db.execute("UPDATE catalog_version SET version=version+1 WHERE id=1")
        if idempotency_key:
            await db.execute("INSERT INTO idempotency_keys VALUES (?,?,?,?)", (
                idempotency_key, fingerprint, json.dumps(result, ensure_ascii=False), now))
        return result


async def get_recent_orders_from_db(limit=20):
    async with connection() as db:
        orders = await db.fetch("SELECT * FROM orders ORDER BY created_at DESC LIMIT ?", (limit,))
    for order in orders:
        order["items"] = json.loads(order.pop("items_json"))
    return orders


async def get_db_stats():
    async with connection() as db:
        products = await db.one("SELECT COUNT(*) AS count FROM products")
        orders = await db.one("SELECT COUNT(*) AS count FROM orders")
        if db.postgres:
            size = (await db.one("SELECT pg_database_size(current_database()) AS size"))["size"]
        else:
            size = Path(DB_PATH).stat().st_size if Path(DB_PATH).exists() else 0
    return {"engine": "PostgreSQL" if DATABASE_URL else "SQLite (local demo)",
            "db_file": "shared PostgreSQL" if DATABASE_URL else Path(DB_PATH).name,
            "size_kb": round(size / 1024, 2), "total_products": products["count"],
            "total_orders": orders["count"], "simulated_delay_ms": DB_SIMULATED_DELAY_MS}
