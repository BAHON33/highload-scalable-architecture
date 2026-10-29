"""
High-Load Scalable Architecture Prototype - Backend Service Instance
Бұлттық ортадағы жоғары жүктемелі веб-қосымша кластерінің жеке серверлік данасы (Node).
Қолдау: Redis Cache (In-Memory), SQLite ACID DB, Chaos Engineering, Load Balancing.
"""

import argparse
import asyncio
import hashlib
import os
import random
import sys
import time
from contextlib import asynccontextmanager

try:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

# Жоба жолын қосу
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(CURRENT_DIR)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

import psutil
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from database import init_db, get_products_from_db, create_order_in_db, get_db_stats, get_recent_orders_from_db
from cache import (
    get_cached_products,
    set_cached_products,
    invalidate_products_cache,
    flush_all_cache,
    get_cache_stats
)

# Сервер конфигурациясы
SERVER_ID = os.getenv("SERVER_ID", "Server-1")
SERVER_PORT = int(os.getenv("SERVER_PORT", "8001"))
SERVER_WEIGHT = int(os.getenv("SERVER_WEIGHT", "1"))

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Дерекқорды іске қосу және тексеру
    await init_db()
    print(f"[{SERVER_ID}] SQLite дерекқоры және Redis кэш модулі дайын.")
    yield

app = FastAPI(
    title=f"High-Load Backend Instance [{SERVER_ID}]",
    description="Масштабталатын кластердегі жұмысшы микросервис түйіні",
    version="2.0.0",
    lifespan=lifespan
)

# CORS рұқсаттары
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Сервер ішкі метрикалары
START_TIME = time.time()
metrics = {
    "requests_total": 0,
    "requests_success": 0,
    "requests_failed": 0,
    "active_connections": 0,
    "total_processing_time_ms": 0.0,
}

# Chaos & Failure Simulation күйі (Ақаулықтарды модельдеу)
chaos_config = {
    "status": "normal",      # "normal", "slow", "failing", "dead"
    "extra_delay_s": 0.0,    # қосымша кідіріс (секунд)
    "failure_rate": 0.0,     # қате қайтару ықтималдығы (0.0 - 1.0)
}

class ChaosRequest(BaseModel):
    status: str
    extra_delay_s: float = 0.0
    failure_rate: float = 0.0

@app.middleware("http")
async def track_connections(request: Request, call_next):
    metrics["active_connections"] += 1
    metrics["requests_total"] += 1
    start_ts = time.time()
    try:
        response = await call_next(request)
        if response.status_code < 400:
            metrics["requests_success"] += 1
        else:
            metrics["requests_failed"] += 1
        return response
    except Exception as exc:
        metrics["requests_failed"] += 1
        raise exc
    finally:
        elapsed_ms = (time.time() - start_ts) * 1000.0
        metrics["total_processing_time_ms"] += elapsed_ms
        metrics["active_connections"] -= 1

@app.get("/health")
async def health_check():
    """
    Load Balancer үшін денсаулық тексеру эндпоинті (Active Health Check).
    Егер сервер 'dead' немесе 'failing' режимінде болса, 503 қайтарады.
    """
    if chaos_config["status"] == "dead":
        raise HTTPException(status_code=503, detail="Сервер істен шықты (Dead state)")
    
    if chaos_config["status"] == "failing" and random.random() < 0.8:
        raise HTTPException(status_code=503, detail="Сервер қатты жүктелген/ақаулы")

    return {
        "status": "healthy",
        "server_id": SERVER_ID,
        "port": SERVER_PORT,
        "uptime_seconds": round(time.time() - START_TIME, 2),
        "chaos_status": chaos_config["status"]
    }

@app.get("/api/info")
async def get_server_info():
    """Сервер метадеректері, ресурстар және кэш/ДБ көрсеткіштері"""
    avg_latency = (
        metrics["total_processing_time_ms"] / metrics["requests_total"]
        if metrics["requests_total"] > 0 else 0.0
    )
    
    cpu_percent = psutil.cpu_percent(interval=None)
    mem = psutil.virtual_memory()
    c_stats = await get_cache_stats()
    db_stats = await get_db_stats()

    return {
        "server_id": SERVER_ID,
        "port": SERVER_PORT,
        "weight": SERVER_WEIGHT,
        "uptime": round(time.time() - START_TIME, 1),
        "active_connections": metrics["active_connections"],
        "total_requests": metrics["requests_total"],
        "success_requests": metrics["requests_success"],
        "failed_requests": metrics["requests_failed"],
        "average_latency_ms": round(avg_latency, 2),
        "system": {
            "cpu_percent": cpu_percent,
            "memory_percent": mem.percent
        },
        "cache": c_stats,
        "database": db_stats,
        "chaos_state": chaos_config
    }

@app.get("/api/work")
async def process_work(
    delay: float = 0.01,
    cpu_intensity: int = 100,
    request_id: str = "req-0"
):
    """
    Жоғары жүктемені симуляциялайтын негізгі бизнес-логика:
    - Дерекқор/желілік I/O кідірісін моделдеу
    - CPU есептеу жүктемесін моделдеу
    - Chaos инъекцияларын орындау
    """
    if chaos_config["status"] == "dead":
        raise HTTPException(status_code=503, detail=f"{SERVER_ID} сервері тоқтатылған")

    if chaos_config["failure_rate"] > 0:
        if random.random() < chaos_config["failure_rate"]:
            raise HTTPException(status_code=500, detail="Кездейсоқ симуляциялық ақау (Chaos failure)")

    # Қосымша жасанды кідіріс
    total_delay = delay + chaos_config["extra_delay_s"]
    if chaos_config["status"] == "slow":
        total_delay += 0.35

    if total_delay > 0:
        await asyncio.sleep(total_delay)

    # Жеңіл CPU жүктемесі (SHA256 хэштеу)
    if cpu_intensity > 0:
        data = f"payload-{SERVER_ID}-{time.time()}".encode()
        for _ in range(min(cpu_intensity, 2000)):
            data = hashlib.sha256(data).digest()

    return {
        "message": "Тапсырма сәтті орындалды",
        "handled_by": SERVER_ID,
        "server_port": SERVER_PORT,
        "request_id": request_id,
        "timestamp": time.time(),
        "simulated_delay_s": total_delay,
    }

# ========================================================
# 🛍️ ИНТЕРНЕТ-ДҮКЕН (E-COMMERCE) + REDIS + SQLITE DB
# ========================================================

class OrderItem(BaseModel):
    product_id: int
    quantity: int
    price: int

class OrderCreateRequest(BaseModel):
    customer_name: str
    phone: str
    address: str
    items: list[OrderItem]

@app.get("/api/products")
async def get_products(category: str = None, search: str = None, response: Response = None):
    """
    Тауарлар каталогын алу (Redis Cache-Aside Pattern):
    1. Егер Redis кэшінде болса -> Лезде қайтару (~0.5ms) [Cache HIT]
    2. Егер кэште болмаса -> SQLite дерекқорынан алу (~25ms) [Cache MISS] және Redis-ке жазу
    """
    if chaos_config["status"] == "dead":
        raise HTTPException(status_code=503, detail=f"{SERVER_ID} сервері тоқтатылған")

    start_op = time.time()
    
    # Chaos кідірісі
    if chaos_config["extra_delay_s"] > 0:
        await asyncio.sleep(chaos_config["extra_delay_s"])

    # 1. Redis Cache тексеру (Cache HIT)
    cached_data = await get_cached_products(category, search)
    if cached_data is not None:
        op_time_ms = (time.time() - start_op) * 1000.0
        if response:
            response.headers["X-Cache"] = "HIT"
            response.headers["X-Cache-Backend"] = "Redis"
            response.headers["X-Query-Time-Ms"] = str(round(op_time_ms, 2))

        return {
            "status": "success",
            "source": "REDIS_CACHE",
            "cache_hit": True,
            "query_time_ms": round(op_time_ms, 2),
            "handled_by": SERVER_ID,
            "server_port": SERVER_PORT,
            "timestamp": time.time(),
            "total_items": len(cached_data),
            "products": cached_data
        }

    # 2. Redis кэште табылмады -> SQLite Дерекқорына сұраныс жіберу (Cache MISS)
    db_products = await get_products_from_db(category, search)
    
    # 3. Redis кэшіне сақтау (TTL 60 секунд)
    await set_cached_products(category, search, db_products, ttl=60)
    
    op_time_ms = (time.time() - start_op) * 1000.0
    if response:
        response.headers["X-Cache"] = "MISS"
        response.headers["X-Cache-Backend"] = "SQLite"
        response.headers["X-Query-Time-Ms"] = str(round(op_time_ms, 2))

    return {
        "status": "success",
        "source": "SQLITE_DB",
        "cache_hit": False,
        "query_time_ms": round(op_time_ms, 2),
        "handled_by": SERVER_ID,
        "server_port": SERVER_PORT,
        "timestamp": time.time(),
        "total_items": len(db_products),
        "products": db_products
    }

@app.post("/api/orders")
async def create_order(payload: OrderCreateRequest):
    """
    Тапсырыс беру транзакциясын өңдеу:
    1. SQLite дерекқорына жазу және тауар қалдығын азайту (ACID)
    2. Redis кэшін автоматты тазарту (Cache Invalidation)
    """
    if chaos_config["status"] == "dead":
        raise HTTPException(status_code=503, detail=f"{SERVER_ID} сервері тоқтатылған")

    if chaos_config["extra_delay_s"] > 0:
        await asyncio.sleep(chaos_config["extra_delay_s"])

    order_id = f"ORD-{int(time.time() * 1000) % 1000000}"
    items_dicts = [item.model_dump() for item in payload.items]

    try:
        # SQLite транзакциясы
        order_res = await create_order_in_db(
            order_id=order_id,
            customer_name=payload.customer_name,
            phone=payload.phone,
            address=payload.address,
            items=items_dicts,
            processed_by=SERVER_ID,
            server_port=SERVER_PORT
        )

        # Деректер өзгергендіктен, ескірген Redis кэшін тазарту
        evicted = await invalidate_products_cache()
        order_res["cache_invalidated"] = True
        order_res["evicted_keys_count"] = evicted

        return order_res

    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as ex:
        raise HTTPException(status_code=500, detail=f"Транзакция қатесі: {str(ex)}")

@app.get("/api/orders")
async def get_orders(limit: int = 15):
    """Тапсырыстар тарихын алу (SQLite ACID дерекқорынан)"""
    if chaos_config["status"] == "dead":
        raise HTTPException(status_code=503, detail=f"{SERVER_ID} сервері тоқтатылған")

    orders = await get_recent_orders_from_db(limit)
    return {
        "status": "success",
        "handled_by": SERVER_ID,
        "server_port": SERVER_PORT,
        "total": len(orders),
        "orders": orders
    }

@app.get("/api/cache/stats")
async def get_cache_and_db_stats():
    """Redis кэш және SQLite дерекқор аналитикасы"""
    c_stats = await get_cache_stats()
    db_stats = await get_db_stats()
    return {
        "server_id": SERVER_ID,
        "cache": c_stats,
        "database": db_stats
    }

@app.post("/api/cache/flush")
async def flush_cache_endpoint():
    """Redis кэшін қолмен тазарту"""
    success = await flush_all_cache()
    return {"status": "flushed", "server_id": SERVER_ID, "success": success}

@app.post("/api/chaos")
async def set_chaos_state(payload: ChaosRequest):
    """Сынақ үшін сервер жағдайын өзгерту (Chaos Engineering)"""
    chaos_config["status"] = payload.status
    chaos_config["extra_delay_s"] = payload.extra_delay_s
    chaos_config["failure_rate"] = payload.failure_rate
    return {
        "status": "updated",
        "server_id": SERVER_ID,
        "chaos_config": chaos_config
    }

@app.post("/api/chaos/reset")
async def reset_chaos_state():
    """Сервер күйін қалыпты жағдайға қайтару"""
    chaos_config["status"] = "normal"
    chaos_config["extra_delay_s"] = 0.0
    chaos_config["failure_rate"] = 0.0
    return {"status": "reset", "server_id": SERVER_ID}

def main():
    import uvicorn
    global SERVER_ID, SERVER_PORT, SERVER_WEIGHT

    parser = argparse.ArgumentParser(description="High-Load Backend Server Instance")
    parser.add_argument("--id", type=str, default=SERVER_ID, help="Сервер идентификаторы")
    parser.add_argument("--port", type=int, default=SERVER_PORT, help="Сервер порты")
    parser.add_argument("--weight", type=int, default=SERVER_WEIGHT, help="Сервер салмағы (WRR үшін)")
    args = parser.parse_args()

    SERVER_ID = args.id
    SERVER_PORT = args.port
    SERVER_WEIGHT = args.weight

    print(f"🚀 [Backend Server] {SERVER_ID} тыңдап жатыр: http://127.0.0.1:{SERVER_PORT} (Салмағы={SERVER_WEIGHT})")
    uvicorn.run(app, host="0.0.0.0", port=SERVER_PORT, log_level="warning")

if __name__ == "__main__":
    main()
