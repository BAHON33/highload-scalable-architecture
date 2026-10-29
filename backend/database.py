"""
High-Load Scalable Architecture - Persistent Database Layer
SQLite негізіндегі асинхронды дерекқор қабаты (aiosqlite).
Транзакциялар (ACID), Тауарлар каталогы және Тапсырыстар журналы.
"""

import asyncio
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional

try:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

import aiosqlite

DB_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(DB_DIR, "highload_shop.db")

# Бастапқы тауарлар каталогы (Seed Data)
INITIAL_PRODUCTS = [
    {
        "id": 1,
        "title": "Apple MacBook Pro 16\" M3 Max",
        "category": "laptops",
        "price": 1450000,
        "rating": 4.9,
        "reviews": 128,
        "stock": 14,
        "image": "https://images.unsplash.com/photo-1517336714731-489689fd1ca8?w=500&q=80",
        "description": "36GB біріккен жады, 1TB SSD, 16.2 Liquid Retina XDR экраны."
    },
    {
        "id": 2,
        "title": "ASUS ROG Strix G16 Gaming",
        "category": "laptops",
        "price": 789000,
        "rating": 4.8,
        "reviews": 94,
        "stock": 9,
        "image": "https://images.unsplash.com/photo-1603302576837-37561b2e2302?w=500&q=80",
        "description": "Intel Core i7-13650HX, RTX 4060 8GB, 16GB DDR5, 1TB SSD."
    },
    {
        "id": 3,
        "title": "Apple iPhone 15 Pro Max 256GB",
        "category": "smartphones",
        "price": 619990,
        "rating": 4.9,
        "reviews": 240,
        "stock": 25,
        "image": "https://images.unsplash.com/photo-1592750475338-74b7b21085ab?w=500&q=80",
        "description": "Titanium корпусы, A17 Pro процессоры, 48MP үш камералы жүйе."
    },
    {
        "id": 4,
        "title": "Samsung Galaxy S24 Ultra 512GB",
        "category": "smartphones",
        "price": 589990,
        "rating": 4.8,
        "reviews": 182,
        "stock": 18,
        "image": "https://images.unsplash.com/photo-1610945265064-0e34e5519bbf?w=500&q=80",
        "description": "Galaxy AI мүмкіндіктері, Snapdragon 8 Gen 3, S-Pen қаламы."
    },
    {
        "id": 5,
        "title": "Sony WH-1000XM5 Шу басушы құлаққап",
        "category": "accessories",
        "price": 185000,
        "rating": 4.7,
        "reviews": 310,
        "stock": 32,
        "image": "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?w=500&q=80",
        "description": "Премиум деңгейдегі шуды оқшаулау (ANC), 30 сағаттық батарея."
    },
    {
        "id": 6,
        "title": "Apple AirPods Pro 2 (USB-C)",
        "category": "accessories",
        "price": 119990,
        "rating": 4.9,
        "reviews": 415,
        "stock": 40,
        "image": "https://images.unsplash.com/photo-1600294037681-c80b4cb5b434?w=500&q=80",
        "description": "H2 процессоры, белсенді шуды басу, кеңістіктік дыбыс жүйесі."
    },
    {
        "id": 7,
        "title": "Apple Watch Ultra 2 GPS + Cellular",
        "category": "watches",
        "price": 429990,
        "rating": 4.9,
        "reviews": 76,
        "stock": 11,
        "image": "https://images.unsplash.com/photo-1523275335684-37898b6baf30?w=500&q=80",
        "description": "49мм титан корпус, 3000 нит жарықтық, 36 сағат автономдылық."
    },
    {
        "id": 8,
        "title": "Samsung Galaxy Watch 6 Classic",
        "category": "watches",
        "price": 164990,
        "rating": 4.6,
        "reviews": 112,
        "stock": 20,
        "image": "https://images.unsplash.com/photo-1508685096489-7aacd43bd3b1?w=500&q=80",
        "description": "Айналмалы безель, денсаулық мониторингі, ЭКГ және қысымды өлшеу."
    }
]

async def init_db():
    """Дерекқор кестелерін құру және бастапқы деректермен толтыру"""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                price INTEGER NOT NULL,
                rating REAL NOT NULL,
                reviews INTEGER NOT NULL,
                stock INTEGER NOT NULL,
                image TEXT NOT NULL,
                description TEXT NOT NULL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id TEXT PRIMARY KEY,
                customer_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                address TEXT NOT NULL,
                total_amount_kzt INTEGER NOT NULL,
                items_count INTEGER NOT NULL,
                items_json TEXT NOT NULL,
                processed_by TEXT NOT NULL,
                server_port INTEGER NOT NULL,
                created_at REAL NOT NULL
            )
        """)
        await db.commit()

        # Егер тауарлар кестесі бос болса, толтыру
        async with db.execute("SELECT COUNT(*) FROM products") as cursor:
            row = await cursor.fetchone()
            if row and row[0] == 0:
                for p in INITIAL_PRODUCTS:
                    await db.execute("""
                        INSERT INTO products (id, title, category, price, rating, reviews, stock, image, description)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        p["id"], p["title"], p["category"], p["price"],
                        p["rating"], p["reviews"], p["stock"], p["image"], p["description"]
                    ))
                await db.commit()
                print("📦 [SQLite DB] Бастапқы 8 тауар дерекқорға сәтті енгізілді.")

async def get_products_from_db(category: Optional[str] = None, search: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Тауарларды дерекқордан алу (Шынайы SQL сұраныс).
    Өндірістік RDBMS кідірісін моделдеу үшін 20-30ms I/O кідірісі бар.
    """
    # Шынайы дерекқор диск I/O және индекс іздеу кідірісі (20ms)
    await asyncio.sleep(0.020)

    query = "SELECT id, title, category, price, rating, reviews, stock, image, description FROM products WHERE 1=1"
    params = []

    if category and category != "all":
        query += " AND category = ?"
        params.append(category)

    if search:
        query += " AND (LOWER(title) LIKE ? OR LOWER(description) LIKE ?)"
        term = f"%{search.lower()}%"
        params.extend([term, term])

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(query, params) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

async def create_order_in_db(
    order_id: str,
    customer_name: str,
    phone: str,
    address: str,
    items: List[Dict[str, Any]],
    processed_by: str,
    server_port: int
) -> Dict[str, Any]:
    """
    Транзакциялық тапсырыс құру (ACID Transaction):
    1. Тауарлардың қалдығын тексеру (Stock Check)
    2. Қалдықты азайту (Stock Decrement)
    3. Тапсырысты сақтау (Order Insert)
    4. Дерекқор жазу кідірісі (~40ms)
    """
    await asyncio.sleep(0.040)

    total_amount = sum(item["price"] * item["quantity"] for item in items)
    items_json = json.dumps(items, ensure_ascii=False)
    created_at = time.time()

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            # 1. Қорды тексеру және азайту
            for item in items:
                async with db.execute("SELECT stock, title FROM products WHERE id = ?", (item["product_id"],)) as cur:
                    prod = await cur.fetchone()
                    if not prod:
                        raise ValueError(f"Тауар табылмады: ID {item['product_id']}")
                    if prod[0] < item["quantity"]:
                        raise ValueError(f"Тауар қоймада жеткіліксіз: '{prod[1]}' (қалғаны: {prod[0]})")

                await db.execute(
                    "UPDATE products SET stock = stock - ? WHERE id = ?",
                    (item["quantity"], item["product_id"])
                )

            # 2. Тапсырысты енгізу
            await db.execute("""
                INSERT INTO orders (id, customer_name, phone, address, total_amount_kzt, items_count, items_json, processed_by, server_port, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                order_id, customer_name, phone, address,
                total_amount, len(items), items_json, processed_by, server_port, created_at
            ))

            await db.commit()
        except Exception as e:
            await db.rollback()
            raise e

    return {
        "status": "created",
        "order_id": order_id,
        "customer": customer_name,
        "total_amount_kzt": total_amount,
        "items_count": len(items),
        "processed_by": processed_by,
        "server_port": server_port,
        "created_at": created_at,
        "delivery_status": "Жеткізуге дайындалуда"
    }

async def get_recent_orders_from_db(limit: int = 20) -> List[Dict[str, Any]]:
    """Соңғы жасалған тапсырыстар тізімін алу (ACID базасынан)"""
    if not os.path.exists(DB_PATH):
        return []
    
    try:
        async with aiosqlite.connect(DB_PATH) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT id, customer_name, phone, address, total_amount_kzt, items_count, items_json, processed_by, server_port, created_at "
                "FROM orders ORDER BY created_at DESC LIMIT ?", (limit,)
            ) as cur:
                rows = await cur.fetchall()
                orders = []
                for r in rows:
                    od = dict(r)
                    try:
                        od["items"] = json.loads(od.get("items_json", "[]"))
                    except Exception:
                        od["items"] = []
                    orders.append(od)
                return orders
    except Exception:
        return []

async def get_db_stats() -> Dict[str, Any]:
    """Дерекқор өлшемі мен ондағы жазбалар статистикасы"""
    db_size_kb = round(os.path.getsize(DB_PATH) / 1024, 2) if os.path.exists(DB_PATH) else 0.0
    orders_count = 0
    products_count = 0

    if os.path.exists(DB_PATH):
        try:
            async with aiosqlite.connect(DB_PATH) as db:
                async with db.execute("SELECT COUNT(*) FROM orders") as cur:
                    row = await cur.fetchone()
                    orders_count = row[0] if row else 0
                async with db.execute("SELECT COUNT(*) FROM products") as cur:
                    row = await cur.fetchone()
                    products_count = row[0] if row else 0
        except Exception:
            pass

    return {
        "engine": "SQLite 3 (ACID Persistent DB)",
        "db_file": os.path.basename(DB_PATH),
        "size_kb": db_size_kb,
        "total_products": products_count,
        "total_orders": orders_count,
    }
