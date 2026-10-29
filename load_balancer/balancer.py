"""
High-Load Scalable Architecture - Smart Reverse Proxy & Load Balancer
Жоғары жүктемелі кластер үшін ақылды жүктеме теңгергіші (L7 Load Balancer).
Алгоритмдер: Round Robin, Weighted Round Robin, Least Connections, Random, IP Hash.
Active Health Checks, Circuit Breaker, Auto-Failover, Real-time Metrics.
"""

import asyncio
import itertools
import logging
import os
import random
import sys
import time
from typing import Dict, List, Optional

try:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

import httpx
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Response, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("LoadBalancer")

@asynccontextmanager
async def lifespan(app: FastAPI):
    global client_http
    client_http = httpx.AsyncClient(
        limits=httpx.Limits(max_keepalive_connections=200, max_connections=500),
        timeout=10.0
    )
    hc_task = asyncio.create_task(health_check_daemon())
    logger.info("Smart Load Balancer іске қосылды (Порт 8000)")
    yield
    hc_task.cancel()
    if client_http:
        await client_http.aclose()

app = FastAPI(title="Smart Cloud Load Balancer", version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Сервер түйінінің класы
class BackendNode:
    def __init__(self, name: str, url: str, weight: int = 1):
        self.name = name
        self.url = url.rstrip("/")
        self.weight = weight
        self.current_weight = 0
        self.is_healthy = True
        self.consecutive_fails = 0
        self.active_connections = 0
        self.total_requests = 0
        self.total_errors = 0
        self.last_latency_ms = 0.0
        self.total_latency_ms = 0.0
        self.last_health_check = 0.0

    @property
    def avg_latency_ms(self) -> float:
        if self.total_requests == 0:
            return 0.0
        return round(self.total_latency_ms / self.total_requests, 2)

    def to_dict(self):
        return {
            "name": self.name,
            "url": self.url,
            "weight": self.weight,
            "is_healthy": self.is_healthy,
            "active_connections": self.active_connections,
            "total_requests": self.total_requests,
            "total_errors": self.total_errors,
            "last_latency_ms": round(self.last_latency_ms, 2),
            "avg_latency_ms": self.avg_latency_ms,
            "consecutive_fails": self.consecutive_fails
        }

# Серверлер пулы
BACKENDS: List[BackendNode] = [
    BackendNode(name="Server-1 (Alpha)", url="http://127.0.0.1:8001", weight=1),
    BackendNode(name="Server-2 (Beta)", url="http://127.0.0.1:8002", weight=2),
    BackendNode(name="Server-3 (Gamma)", url="http://127.0.0.1:8003", weight=3),
]

# Жүктемені бөлу алгоритмі
CURRENT_ALGORITHM = "round_robin"  # round_robin, weighted_round_robin, least_connections, random, ip_hash
rr_index = 0
client_http: Optional[httpx.AsyncClient] = None

# Жүйелік глобалды статистика
system_stats = {
    "started_at": time.time(),
    "total_proxied_requests": 0,
    "total_proxied_errors": 0,
    "failover_count": 0,
    "algorithm_changes": 0,
}

class AlgorithmUpdate(BaseModel):
    algorithm: str

class ChaosTrigger(BaseModel):
    server_index: int
    status: str
    extra_delay_s: float = 0.0
    failure_rate: float = 0.0

def get_healthy_backends() -> List[BackendNode]:
    return [b for b in BACKENDS if b.is_healthy]

def select_backend(client_ip: str = "127.0.0.1") -> BackendNode:
    """
    Таңдалған алгоритм бойынша белсенді серверді анықтау
    """
    healthy = get_healthy_backends()
    if not healthy:
        raise HTTPException(status_code=503, detail="Барлық серверлер істен шыққан (No healthy upstream)")

    global rr_index

    if CURRENT_ALGORITHM == "round_robin":
        rr_index = (rr_index + 1) % len(healthy)
        return healthy[rr_index]

    elif CURRENT_ALGORITHM == "least_connections":
        # Ең аз белсенді байланысы бар түйінді таңдау
        return min(healthy, key=lambda b: (b.active_connections, b.total_requests))

    elif CURRENT_ALGORITHM == "weighted_round_robin":
        # Салмақталған Round Robin (Smooth Weighted Selection)
        total_weight = sum(b.weight for b in healthy)
        if total_weight == 0:
            return healthy[0]
        for b in healthy:
            b.current_weight += b.weight
        chosen = max(healthy, key=lambda b: b.current_weight)
        chosen.current_weight -= total_weight
        return chosen

    elif CURRENT_ALGORITHM == "random":
        return random.choice(healthy)

    elif CURRENT_ALGORITHM == "ip_hash":
        # Клиент IP мекенжайы бойынша хэштеу (Sticky Sessions)
        hash_val = hash(client_ip)
        return healthy[hash_val % len(healthy)]

    else:
        # Default fallback: Round Robin
        rr_index = (rr_index + 1) % len(healthy)
        return healthy[rr_index]

async def health_check_daemon():
    """
    Фондық денсаулық тексеру циклі (Active Health Check).
    Әрбір 2 секунд сайын барлық түйіндерді тексереді.
    """
    while True:
        try:
            for node in BACKENDS:
                start_t = time.time()
                try:
                    async with httpx.AsyncClient(timeout=1.5) as check_client:
                        resp = await check_client.get(f"{node.url}/health")
                        if resp.status_code == 200:
                            node.last_latency_ms = (time.time() - start_t) * 1000.0
                            if not node.is_healthy:
                                logger.info(f"🟢 [Health Check] {node.name} қайта іске қосылды (RECOVERED)!")
                            node.is_healthy = True
                            node.consecutive_fails = 0
                        else:
                            node.consecutive_fails += 1
                            if node.consecutive_fails >= 2:
                                if node.is_healthy:
                                    logger.warning(f"🔴 [Health Check] {node.name} істен шықты (HTTP {resp.status_code})")
                                node.is_healthy = False
                except Exception as ex:
                    node.consecutive_fails += 1
                    if node.consecutive_fails >= 2:
                        if node.is_healthy:
                            logger.warning(f"🔴 [Health Check] {node.name} байланыс жоқ: {ex}")
                        node.is_healthy = False
                node.last_health_check = time.time()
        except Exception as loop_ex:
            logger.error(f"Health check error: {loop_ex}")

        await asyncio.sleep(2.0)

# Статикалық басқару панелін (Dashboard) тіркеу
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
if os.path.exists(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

@app.get("/dashboard")
@app.get("/admin")
async def serve_dashboard():
    index_file = os.path.join(STATIC_DIR, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    return JSONResponse({"status": "Dashboard files not found"})

@app.get("/shop")
@app.get("/")
async def serve_shop():
    shop_file = os.path.join(STATIC_DIR, "shop.html")
    if os.path.exists(shop_file):
        return FileResponse(shop_file)
    # fallback егер shop.html болмаса
    index_file = os.path.join(STATIC_DIR, "index.html")
    return FileResponse(index_file)

# Load Balancer басқару және мониторинг API
@app.get("/lb/stats")
async def get_lb_stats():
    """Load Balancer-дің толық жағдайы мен метрикалары (Redis & DB деректерімен)"""
    healthy = get_healthy_backends()
    healthy_count = len(healthy)

    cache_db_info = {
        "cache": {"status": "inactive", "hits": 0, "misses": 0, "hit_ratio_percent": 0.0, "cached_keys_count": 0},
        "database": {"engine": "SQLite 3", "size_kb": 0, "total_orders": 0, "total_products": 0}
    }
    if healthy:
        try:
            async with httpx.AsyncClient(timeout=1.0) as cl:
                r = await cl.get(f"{healthy[0].url}/api/cache/stats")
                if r.status_code == 200:
                    data = r.json()
                    cache_db_info["cache"] = data.get("cache", cache_db_info["cache"])
                    cache_db_info["database"] = data.get("database", cache_db_info["database"])
        except Exception:
            pass

    return {
        "algorithm": CURRENT_ALGORITHM,
        "total_backends": len(BACKENDS),
        "healthy_backends": healthy_count,
        "backends": [b.to_dict() for b in BACKENDS],
        "system_stats": system_stats,
        "uptime_seconds": round(time.time() - system_stats["started_at"], 1),
        "cache": cache_db_info["cache"],
        "database": cache_db_info["database"]
    }

@app.post("/lb/cache/flush")
async def flush_cluster_cache():
    """Redis кэшін толық тазарту"""
    healthy = get_healthy_backends()
    if not healthy:
        raise HTTPException(status_code=503, detail="Белсенді серверлер жоқ")
    try:
        async with httpx.AsyncClient(timeout=2.0) as cl:
            await cl.post(f"{healthy[0].url}/api/cache/flush")
        return {"status": "flushed", "message": "Redis кэші сәтті тазартылды"}
    except Exception as ex:
        raise HTTPException(status_code=500, detail=str(ex))

@app.post("/lb/cache/warmup")
async def warmup_cluster_cache():
    """Redis кэшін алдын ала қыздыру (Warmup)"""
    categories = ["all", "laptops", "smartphones", "accessories", "watches"]
    results = {}
    async with httpx.AsyncClient(timeout=5.0) as cl:
        for cat in categories:
            try:
                resp = await cl.get(f"http://127.0.0.1:8000/api/products?category={cat}")
                results[cat] = resp.json().get("source", "UNKNOWN")
            except Exception as e:
                results[cat] = f"Error: {e}"
    return {"status": "warmed_up", "results": results}

@app.post("/lb/algorithm")
async def set_algorithm(payload: AlgorithmUpdate):
    """Балансировка алгоритмін өзгерту"""
    valid = ["round_robin", "weighted_round_robin", "least_connections", "random", "ip_hash"]
    if payload.algorithm not in valid:
        raise HTTPException(status_code=400, detail=f"Қате алгоритм. Рұқсат етілген: {valid}")
    
    global CURRENT_ALGORITHM
    CURRENT_ALGORITHM = payload.algorithm
    system_stats["algorithm_changes"] += 1
    logger.info(f"🔄 Балансировка алгоритмі ауыстырылды: {CURRENT_ALGORITHM}")
    return {"status": "ok", "algorithm": CURRENT_ALGORITHM}

@app.post("/lb/chaos")
async def trigger_chaos(payload: ChaosTrigger):
    """Серверлерде апаттық жағдайды модельдеу (Chaos Engineering)"""
    if payload.server_index < 0 or payload.server_index >= len(BACKENDS):
        raise HTTPException(status_code=400, detail="Сервер индексі табылмады")
    
    target_node = BACKENDS[payload.server_index]
    try:
        async with httpx.AsyncClient(timeout=3.0) as cl:
            resp = await cl.post(
                f"{target_node.url}/api/chaos",
                json={
                    "status": payload.status,
                    "extra_delay_s": payload.extra_delay_s,
                    "failure_rate": payload.failure_rate
                }
            )
            # Балансировщикте сервердің денсаулық күйін лезде жаңарту
            if payload.status == "dead":
                target_node.is_healthy = False
            elif payload.status in ("normal", "slow"):
                target_node.is_healthy = True
                target_node.consecutive_fails = 0
            return resp.json()
    except Exception as ex:
        # Егер серверге қосылу тікелей сәтсіз болса (мысалы өшірілсе)
        target_node.is_healthy = False
        return {"status": "failed_to_reach", "detail": str(ex)}

@app.post("/lb/chaos/reset_all")
async def reset_all_chaos():
    """Барлық серверлерді қалыпты режимге қайтару"""
    for node in BACKENDS:
        try:
            async with httpx.AsyncClient(timeout=2.0) as cl:
                await cl.post(f"{node.url}/api/chaos/reset")
        except Exception:
            pass
        node.is_healthy = True
        node.consecutive_fails = 0
    return {"status": "all_reset", "healthy_backends": len(BACKENDS)}

@app.post("/lb/metrics/reset")
async def reset_metrics():
    """Барлық есептегіштер мен метрикаларды нөлдеу"""
    system_stats["total_proxied_requests"] = 0
    system_stats["total_proxied_errors"] = 0
    system_stats["failover_count"] = 0
    for node in BACKENDS:
        node.total_requests = 0
        node.total_errors = 0
        node.total_latency_ms = 0.0
        node.last_latency_ms = 0.0
    return {"status": "metrics_reset"}

# Proxy Handler: Барлық басқа HTTP сұраныстарды таңдалған серверге бағыттау
@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"])
async def proxy_request(request: Request, path: str):
    # Егер түбірлік сұраныс болса, интернет-дүкенді ашу
    if path in ("", "shop") and request.method == "GET":
        shop_file = os.path.join(STATIC_DIR, "shop.html")
        if os.path.exists(shop_file):
            return FileResponse(shop_file)
        return FileResponse(os.path.join(STATIC_DIR, "index.html"))

    # Егер әкімшілік панель сұралса
    if path in ("dashboard", "admin") and request.method == "GET":
        return FileResponse(os.path.join(STATIC_DIR, "index.html"))

    client_ip = request.client.host if request.client else "127.0.0.1"
    
    # Түйінді таңдау және Failover қолдану
    max_attempts = len(BACKENDS)
    attempt = 0
    last_error = None

    while attempt < max_attempts:
        attempt += 1
        try:
            node = select_backend(client_ip)
        except HTTPException as ex:
            raise ex

        node.active_connections += 1
        node.total_requests += 1
        system_stats["total_proxied_requests"] += 1

        target_url = f"{node.url}/{path}"
        if request.url.query:
            target_url += f"?{request.url.query}"

        start_time = time.time()
        try:
            # Түпнұсқа сұраныс деректерін оқу және hop-by-hop тазалау
            body = await request.body()
            HOP_BY_HOP = {
                "connection", "keep-alive", "proxy-authenticate", 
                "proxy-authorization", "te", "trailers", "transfer-encoding", 
                "upgrade", "host", "content-length"
            }
            fwd_headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_BY_HOP}
            fwd_headers["x-forwarded-for"] = client_ip
            fwd_headers["x-load-balanced-by"] = "Smart-Cloud-LB"

            resp = await client_http.request(
                method=request.method,
                url=target_url,
                headers=fwd_headers,
                content=body if body else None,
                timeout=10.0
            )

            latency = (time.time() - start_time) * 1000.0
            node.total_latency_ms += latency
            node.last_latency_ms = latency

            # Егер сервер 502/503 қайтарса, келесі сау түйінге failover жасау
            if resp.status_code in (502, 503, 504) and attempt < max_attempts:
                node.total_errors += 1
                node.consecutive_fails += 1
                node.is_healthy = False
                system_stats["failover_count"] += 1
                logger.warning(f"⚠️ [Failover] {node.name} HTTP {resp.status_code} қайтарды. Басқа сау түйінге қайта бағытталуда...")
                continue

            # Жауап дайындау
            response_headers = dict(resp.headers)
            response_headers["x-handled-by-node"] = node.name
            response_headers["x-node-latency-ms"] = str(round(latency, 2))

            return Response(
                content=resp.content,
                status_code=resp.status_code,
                headers=response_headers,
                media_type=resp.headers.get("content-type")
            )

        except (httpx.ConnectError, httpx.TimeoutException, httpx.RemoteProtocolError) as ex:
            # Circuit breaker & Auto-failover:
            node.total_errors += 1
            node.consecutive_fails += 1
            node.is_healthy = False
            system_stats["failover_count"] += 1
            system_stats["total_proxied_errors"] += 1
            last_error = ex
            logger.warning(f"⚠️ [Failover] {node.name} сәтсіз болды. Басқа серверге қайта бағытталуда...")
            # Келесі түйінге әрекет жасалады
            continue

        finally:
            node.active_connections = max(0, node.active_connections - 1)

    raise HTTPException(status_code=502, detail=f"Барлық серверлер қолжетімсіз (Bad Gateway): {last_error}")

def main():
    import uvicorn
    port = int(os.getenv("PORT", "8000"))
    print(f"🚀 [Smart Load Balancer] Басталуда: http://127.0.0.1:{port}")
    print(f"📊 Басқару панелі (Dashboard): http://127.0.0.1:{port}/dashboard")
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")

if __name__ == "__main__":
    main()
