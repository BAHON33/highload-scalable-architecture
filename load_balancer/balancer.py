"""CloudScale Lab: L7 proxy, load balancing and observable failure recovery."""
import asyncio
import hashlib
import json
import logging
import os
import random
import sys
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Literal

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from security import ADMIN_TOKEN, require_admin, admin_headers, validate_environment

logger = logging.getLogger("cloudscale")
logging.basicConfig(level=logging.INFO)
ALGORITHMS = Literal["round_robin", "weighted_round_robin", "least_connections", "random", "ip_hash"]
CURRENT_ALGORITHM = "round_robin"
rr_index = 0
client_http = None
HEALTH_INTERVAL = float(os.getenv("HEALTH_INTERVAL", "2"))
PROXY_TIMEOUT = float(os.getenv("PROXY_TIMEOUT", "10"))
STATIC_DIR = Path(__file__).with_name("static")
events = deque(maxlen=100)
latencies = deque(maxlen=2000)
system_stats = {"started_at": time.time(), "total_proxied_requests": 0,
                "total_proxied_errors": 0, "upstream_attempts": 0,
                "upstream_errors": 0, "failover_count": 0, "algorithm_changes": 0}

class BackendNode:
    def __init__(self, name, url, weight=1):
        self.name, self.url, self.weight = name, url.rstrip("/"), weight
        self.current_weight = 0
        self.is_healthy = False
        self.consecutive_fails = 0
        self.active_connections = 0
        self.total_requests = 0
        self.total_errors = 0
        self.last_latency_ms = 0.0
        self.total_latency_ms = 0.0
        self.last_health_check = 0.0

    @property
    def avg_latency_ms(self):
        return round(self.total_latency_ms / self.total_requests, 2) if self.total_requests else 0

    def to_dict(self):
        return {**vars(self), "avg_latency_ms": self.avg_latency_ms}


def load_backends():
    urls = os.getenv("BACKEND_URLS", "http://127.0.0.1:8001,http://127.0.0.1:8002,http://127.0.0.1:8003").split(",")
    weights = os.getenv("BACKEND_WEIGHTS", ",".join(str(i + 1) for i in range(len(urls)))).split(",")
    if len(urls) != len(weights) or any(int(w) < 1 for w in weights):
        raise ValueError("BACKEND_WEIGHTS must contain one positive integer per backend")
    return [BackendNode(f"Server-{i+1}", url.strip(), int(weights[i])) for i, url in enumerate(urls)]

BACKENDS = load_backends()

def set_health(node, healthy, reason):
    if node.is_healthy != healthy:
        events.appendleft({"timestamp": time.time(), "node": node.name,
                           "status": "recovered" if healthy else "unavailable", "reason": reason})
    node.is_healthy = healthy

async def check_node(node):
    try:
        response = await client_http.get(f"{node.url}/health", timeout=1.5)
        response.raise_for_status()
        node.consecutive_fails = 0
        set_health(node, True, "health check passed")
    except httpx.HTTPError:
        node.consecutive_fails += 1
        if node.consecutive_fails >= 2:
            set_health(node, False, "health check failed")
    node.last_health_check = time.time()

async def health_check_daemon():
    while True:
        await asyncio.gather(*(check_node(node) for node in BACKENDS))
        await asyncio.sleep(HEALTH_INTERVAL)

@asynccontextmanager
async def lifespan(app):
    global client_http
    validate_environment()
    client_http = httpx.AsyncClient(limits=httpx.Limits(max_connections=500, max_keepalive_connections=100),
                                    timeout=PROXY_TIMEOUT, trust_env=False)
    await asyncio.gather(*(check_node(node) for node in BACKENDS))
    task = asyncio.create_task(health_check_daemon())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        await client_http.aclose()

app = FastAPI(title="CloudScale Lab", version="3.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

@app.middleware("http")
async def control_security(request, call_next):
    path = request.url.path
    protected = path.startswith("/lb/") and request.method != "GET"
    protected |= path.startswith(("/api/chaos", "/api/cache/"))
    protected |= path == "/api/orders" and request.method == "GET"
    if protected:
        try:
            require_admin(request)
        except HTTPException as exc:
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Cache-Control"] = "no-store"
    return response

@app.get("/")
@app.get("/shop")
async def shop():
    return FileResponse(STATIC_DIR / "shop.html")

@app.get("/dashboard")
@app.get("/admin")
async def dashboard():
    return FileResponse(STATIC_DIR / "index.html")

@app.get("/health")
async def health():
    # Liveness of the LB process, independent of the backend pool.
    return {"status": "alive", "project": "CloudScale Lab"}

@app.get("/ready")
async def ready():
    healthy = len(get_healthy_backends())
    return JSONResponse({"healthy_backends": healthy}, status_code=200 if healthy else 503)

def get_healthy_backends():
    return [node for node in BACKENDS if node.is_healthy]

def select_backend(client_ip="127.0.0.1", excluded=None):
    global rr_index
    healthy = [n for n in get_healthy_backends() if n.url not in (excluded or set())]
    if not healthy:
        raise HTTPException(503, "Нет доступных backend-серверов")
    if CURRENT_ALGORITHM == "least_connections":
        return min(healthy, key=lambda n: (n.active_connections, n.total_requests))
    if CURRENT_ALGORITHM == "weighted_round_robin":
        for node in healthy:
            node.current_weight += node.weight
        node = max(healthy, key=lambda n: n.current_weight)
        node.current_weight -= sum(n.weight for n in healthy)
        return node
    if CURRENT_ALGORITHM == "random":
        return random.choice(healthy)
    if CURRENT_ALGORITHM == "ip_hash":
        digest = int.from_bytes(hashlib.sha256(client_ip.encode()).digest()[:8], "big")
        return healthy[digest % len(healthy)]
    node = healthy[rr_index % len(healthy)]
    rr_index += 1
    return node

class AlgorithmUpdate(BaseModel):
    algorithm: ALGORITHMS

class ChaosTrigger(BaseModel):
    server_index: int = Field(ge=0)
    status: Literal["normal", "slow", "failing", "dead"]
    extra_delay_s: float = Field(default=0, ge=0, le=5)
    failure_rate: float = Field(default=0, ge=0, le=1)

async def backend_json(node, path, method="GET", payload=None):
    try:
        response = await client_http.request(method, f"{node.url}{path}", json=payload,
                                             headers=admin_headers(), timeout=3)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPError:
        raise HTTPException(503, f"{node.name}: служебный запрос недоступен")

@app.get("/lb/stats")
async def stats():
    healthy = get_healthy_backends()
    snapshots = await asyncio.gather(*(backend_json(n, "/api/cache/stats") for n in healthy), return_exceptions=True)
    snapshots = [s for s in snapshots if isinstance(s, dict)]
    cache = {"status": "unavailable", "implementation": "unknown", "hits": 0, "misses": 0,
             "hit_ratio_percent": 0, "cached_keys_count": 0}
    database = {"engine": "unavailable", "size_kb": 0}
    if snapshots:
        cache = dict(snapshots[0]["cache"])
        for field in ("hits", "misses", "total_requests"):
            cache[field] = sum(s["cache"].get(field, 0) for s in snapshots)
        total = cache["hits"] + cache["misses"]
        cache["hit_ratio_percent"] = round(100 * cache["hits"] / total, 1) if total else 0
        cache["scope"] = "currently healthy nodes, since each process started"
        database = snapshots[0]["database"]
    ordered = sorted(latencies)
    p95 = ordered[min(len(ordered)-1, int((len(ordered)-1)*0.95))] if ordered else 0
    return {"algorithm": CURRENT_ALGORITHM, "total_backends": len(BACKENDS), "healthy_backends": len(healthy),
            "backends": [n.to_dict() for n in BACKENDS], "system_stats": dict(system_stats),
            "uptime_seconds": round(time.time()-system_stats["started_at"], 1),
            "cache": cache, "database": database, "events": list(events),
            "recent_p95_ms": round(p95, 2), "admin_auth_required": bool(ADMIN_TOKEN)}

@app.post("/lb/algorithm")
async def algorithm(payload: AlgorithmUpdate):
    global CURRENT_ALGORITHM, rr_index
    CURRENT_ALGORITHM, rr_index = payload.algorithm, 0
    for node in BACKENDS:
        node.current_weight = 0
    system_stats["algorithm_changes"] += 1
    return {"status": "ok", "algorithm": CURRENT_ALGORITHM}

@app.post("/lb/chaos")
async def chaos(payload: ChaosTrigger):
    if payload.server_index >= len(BACKENDS):
        raise HTTPException(400, "Некорректный индекс сервера")
    node = BACKENDS[payload.server_index]
    result = await backend_json(node, "/api/chaos", "POST", payload.model_dump(exclude={"server_index"}))
    # This is an announced, simulated outage, distinct from killing a process.
    set_health(node, payload.status != "dead", "announced chaos simulation")
    return result

@app.post("/lb/chaos/reset_all")
async def reset_all():
    results = await asyncio.gather(*(backend_json(n, "/api/chaos/reset", "POST") for n in BACKENDS), return_exceptions=True)
    for node, result in zip(BACKENDS, results):
        set_health(node, isinstance(result, dict), "chaos reset response")
        if isinstance(result, dict):
            node.consecutive_fails = 0
    count = len(get_healthy_backends())
    return {"status": "all_reset" if count == len(BACKENDS) else "partial_reset", "healthy_backends": count}

@app.post("/lb/cache/flush")
async def flush():
    return await backend_json(select_backend(), "/api/cache/flush", "POST")

@app.post("/lb/cache/warmup")
async def warmup():
    results = {}
    for category in ("all", "laptops", "smartphones", "accessories", "watches"):
        result = await backend_json(select_backend(), f"/api/products?category={category}")
        results[category] = result["source"]
    return {"status": "warmed_up", "results": results}

@app.post("/lb/metrics/reset")
async def reset_metrics():
    if any(n.active_connections for n in BACKENDS):
        raise HTTPException(409, "Дождитесь окончания текущих запросов")
    for field in ("total_proxied_requests", "total_proxied_errors", "upstream_attempts", "upstream_errors", "failover_count"):
        system_stats[field] = 0
    for node in BACKENDS:
        node.total_requests = node.total_errors = 0
        node.total_latency_ms = node.last_latency_ms = 0
    latencies.clear()
    return {"status": "metrics_reset"}

HOP_BY_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
              "te", "trailer", "trailers", "transfer-encoding", "upgrade", "host", "content-length"}

def clean_headers(headers):
    blocked = HOP_BY_HOP | {s.strip().lower() for s in headers.get("connection", "").split(",")}
    return {k: v for k, v in headers.items() if k.lower() not in blocked}

@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"])
async def proxy_request(request: Request, path: str):
    if path.startswith(("lb/", "static/")):
        raise HTTPException(404, "Маршрут не найден")
    request_id = uuid.uuid4().hex
    client_ip = request.client.host if request.client else "127.0.0.1"
    # Non-idempotent writes are NEVER replayed automatically, even with a key.
    # The client may explicitly retry an order with the same persistent key.
    max_attempts = len(BACKENDS) if request.method in {"GET", "HEAD", "OPTIONS"} else 1
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 1_048_576:
            raise HTTPException(413, "Слишком большой запрос")
    body = bytes(body)
    headers = clean_headers(request.headers)
    headers.update({"x-forwarded-for": client_ip, "x-request-id": request_id, "accept-encoding": "identity"})
    system_stats["total_proxied_requests"] += 1
    excluded = set()
    started = time.perf_counter()
    final_status = 502
    try:
        for attempt in range(max_attempts):
            node = select_backend(client_ip, excluded)
            excluded.add(node.url)
            node.active_connections += 1
            node.total_requests += 1
            system_stats["upstream_attempts"] += 1
            node_start = time.perf_counter()
            try:
                url = f"{node.url}/{path}"
                if request.url.query:
                    url += "?" + request.url.query
                upstream = await client_http.request(request.method, url, content=body, headers=headers)
                if upstream.status_code >= 500:
                    node.total_errors += 1
                    system_stats["upstream_errors"] += 1
                if upstream.status_code in {502, 503, 504}:
                    set_health(node, False, f"upstream HTTP {upstream.status_code}")
                    if attempt + 1 < max_attempts and get_healthy_backends():
                        system_stats["failover_count"] += 1
                        continue
                response_headers = clean_headers(upstream.headers)
                # httpx has already decompressed response bytes, if applicable.
                response_headers.pop("content-encoding", None)
                response_headers.update({"x-handled-by-node": node.name, "x-request-id": request_id,
                                         "x-node-latency-ms": str(round((time.perf_counter()-node_start)*1000, 2))})
                final_status = upstream.status_code
                return Response(upstream.content, status_code=final_status, headers=response_headers)
            except httpx.RequestError:
                node.total_errors += 1
                system_stats["upstream_errors"] += 1
                set_health(node, False, "transport error")
                if attempt + 1 < max_attempts and get_healthy_backends():
                    system_stats["failover_count"] += 1
                    continue
                raise HTTPException(502, "Ответ сервера не получен. Для заказа повторите запрос с тем же Idempotency-Key.")
            finally:
                node.last_latency_ms = (time.perf_counter()-node_start)*1000
                node.total_latency_ms += node.last_latency_ms
                node.active_connections -= 1
        raise HTTPException(502, "Backend-серверы недоступны")
    except HTTPException as exc:
        final_status = exc.status_code
        raise
    finally:
        if final_status >= 400:
            system_stats["total_proxied_errors"] += 1
        latencies.append((time.perf_counter()-started)*1000)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")), log_level="warning")
