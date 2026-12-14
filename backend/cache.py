"""Redis cache-aside with bounded reconnects and versioned catalogue keys."""
import hashlib
import json
import os
import time
import redis.asyncio as aioredis

REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_URL = os.getenv("REDIS_URL", f"redis://{REDIS_HOST}:{REDIS_PORT}/0")
NAMESPACE = "cloudscale:"
_redis_client = None
_retry_at = 0.0
cache_metrics = {"hits": 0, "misses": 0, "evictions": 0, "total_read_requests": 0,
                 "status": "initializing", "implementation": "unknown"}

async def close_cache():
    global _redis_client
    client, _redis_client = _redis_client, None
    if client is not None:
        await client.aclose()

async def unavailable():
    global _retry_at
    cache_metrics["status"] = "unavailable"
    _retry_at = time.monotonic() + 3
    await close_cache()

async def get_redis():
    global _redis_client
    if time.monotonic() < _retry_at:
        return None
    if _redis_client is None:
        client = aioredis.from_url(REDIS_URL, decode_responses=True,
                                  socket_timeout=0.5, socket_connect_timeout=0.5)
        _redis_client = client
        try:
            await client.ping()
            implementation = os.getenv("CACHE_IMPLEMENTATION")
            if not implementation:
                try:
                    info = await client.info("server")
                    implementation = "fakeredis" if "fake" in str(info).lower() else "redis"
                except aioredis.ResponseError:
                    implementation = "Redis-compatible (INFO unavailable)"
            cache_metrics["implementation"] = implementation
            cache_metrics["status"] = "connected"
        except Exception:
            await unavailable()
    return _redis_client

def make_cache_key(category=None, search=None, version=1):
    identity = json.dumps([category or "all", search or ""], ensure_ascii=False)
    digest = hashlib.sha256(identity.encode()).hexdigest()
    return f"{NAMESPACE}products:v{version}:{digest}"

async def get_cached_products(category=None, search=None, version=1):
    cache_metrics["total_read_requests"] += 1
    client = await get_redis()
    if client is not None:
        try:
            data = await client.get(make_cache_key(category, search, version))
            if data is not None:
                cache_metrics["hits"] += 1
                return json.loads(data)
        except Exception:
            await unavailable()
    cache_metrics["misses"] += 1
    return None

async def set_cached_products(category, search, products, ttl=60, version=1):
    client = await get_redis()
    if client is None:
        return False
    try:
        await client.set(make_cache_key(category, search, version),
                         json.dumps(products, ensure_ascii=False), ex=ttl)
        return True
    except Exception:
        await unavailable()
        return False

async def invalidate_products_cache():
    # Correctness comes from the DB catalogue version, not a racing scan/delete.
    # Previous versions expire automatically after 60 seconds.
    return 0

async def flush_all_cache():
    client = await get_redis()
    if client is None:
        return False
    try:
        count = 0
        async for key in client.scan_iter(match=f"{NAMESPACE}products:*"):
            count += await client.delete(key)
        cache_metrics["evictions"] += count
        return True
    except Exception:
        await unavailable()
        return False

async def get_cache_stats():
    client = await get_redis()
    count = 0
    if client is not None:
        try:
            async for _ in client.scan_iter(match=f"{NAMESPACE}products:*"):
                count += 1
        except Exception:
            await unavailable()
    total = cache_metrics["hits"] + cache_metrics["misses"]
    return {**cache_metrics, "hit_ratio_percent": round(100 * cache_metrics["hits"] / total, 1) if total else 0,
            "cached_keys_count": count, "total_requests": total}
