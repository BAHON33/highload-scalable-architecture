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

# Public storage API; seed catalogue above is preserved for the demonstration.
from database_runtime import (
    init_db, close_db, get_products_from_db, create_order_in_db,
    get_db_stats, get_recent_orders_from_db, get_catalog_version, IdempotencyConflict,
)
