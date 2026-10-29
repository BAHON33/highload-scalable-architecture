"""
High-Load Scalable Architecture - Redis Caching Module
Redis негізіндегі асинхронды кэштеу деңгейі (Cache-Aside & Invalidation Pattern).
- Тауарлар каталогын кэштеу (TTL = 60s)
- Сатып алу кезінде кэшті автоматты түрде тазарту (Cache Eviction)
- Cache Hit / Miss метрикаларын жинау
"""

import json
import logging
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

import redis.asyncio as aioredis

logger = logging.getLogger("RedisCache")

REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))

# Кэш метрикалары
cache_metrics = {
    "hits": 0,
    "misses": 0,
    "evictions": 0,
    "total_read_requests": 0,
    "last_access_time": 0.0,
    "status": "initializing"
}

_redis_client: Optional[aioredis.Redis] = None

async def get_redis() -> Optional[aioredis.Redis]:
    """Redis қосылымын алу (Singleton)"""
    global _redis_client
    if _redis_client is None:
        try:
            _redis_client = aioredis.from_url(
                f"redis://{REDIS_HOST}:{REDIS_PORT}",
                decode_responses=True,
                socket_timeout=1.5
            )
            # Тексеру
            await _redis_client.ping()
            cache_metrics["status"] = "connected"
        except Exception as ex:
            logger.warning(f"⚠️ Redis байланысы табылмады ({ex}). In-memory резервтік режиміне ауысу...")
            cache_metrics["status"] = "fallback"
            _redis_client = None
    return _redis_client

def make_cache_key(category: Optional[str] = None, search: Optional[str] = None) -> str:
    """Тауар сұранысы үшін бірегей Redis кілтін құру"""
    c = category or "all"
    s = (search or "").strip().lower()
    return f"cache:products:{c}:{s}"

async def get_cached_products(category: Optional[str] = None, search: Optional[str] = None) -> Optional[List[Dict[str, Any]]]:
    """
    Redis кэшінен тауарларды оқу (Cache-Aside pattern).
    Егер табылса (HIT), 0.5-1ms ішінде деректі қайтарады.
    """
    cache_metrics["total_read_requests"] += 1
    cache_metrics["last_access_time"] = time.time()
    
    r = await get_redis()
    if not r:
        cache_metrics["misses"] += 1
        return None

    key = make_cache_key(category, search)
    try:
        data = await r.get(key)
        if data:
            cache_metrics["hits"] += 1
            return json.loads(data)
        else:
            cache_metrics["misses"] += 1
            return None
    except Exception as ex:
        logger.error(f"Redis get қатесі: {ex}")
        cache_metrics["misses"] += 1
        return None

async def set_cached_products(category: Optional[str], search: Optional[str], products: List[Dict[str, Any]], ttl: int = 60) -> bool:
    """
    Тауарларды Redis кэшіне сақтау (TTL бойынша өшіріледі).
    """
    r = await get_redis()
    if not r:
        return False

    key = make_cache_key(category, search)
    try:
        serialized = json.dumps(products, ensure_ascii=False)
        await r.set(key, serialized, ex=ttl)
        return True
    except Exception as ex:
        logger.error(f"Redis set қатесі: {ex}")
        return False

async def invalidate_products_cache() -> int:
    """
    Жаңа тапсырыс түскенде немесе қор өзгергенде кэшті тазарту (Cache Invalidation).
    Барлық 'cache:products:*' кілттерін өшіреді.
    """
    r = await get_redis()
    if not r:
        return 0

    try:
        keys = await r.keys("cache:products:*")
        if keys:
            count = await r.delete(*keys)
            cache_metrics["evictions"] += count
            logger.info(f"⚡ [Cache Eviction] {count} өнім кэш кілті тазартылды.")
            return count
        return 0
    except Exception as ex:
        logger.error(f"Redis invalidation қатесі: {ex}")
        return 0

async def flush_all_cache() -> bool:
    """Кэшті толықтай нөлдеу (Қолмен немесе тестілеу үшін)"""
    r = await get_redis()
    if not r:
        return False
    try:
        await r.flushdb()
        cache_metrics["hits"] = 0
        cache_metrics["misses"] = 0
        cache_metrics["evictions"] = 0
        cache_metrics["total_read_requests"] = 0
        return True
    except Exception as ex:
        logger.error(f"Redis flushdb қатесі: {ex}")
        return False

async def get_cache_stats() -> Dict[str, Any]:
    """Кэш өнімділігі мен Hit Ratio көрсеткіштерін алу"""
    total = cache_metrics["hits"] + cache_metrics["misses"]
    hit_ratio = round((cache_metrics["hits"] / total * 100.0), 1) if total > 0 else 0.0

    keys_count = 0
    r = await get_redis()
    if r:
        try:
            keys = await r.keys("cache:products:*")
            keys_count = len(keys)
        except Exception:
            pass

    return {
        "status": cache_metrics["status"],
        "redis_host": f"{REDIS_HOST}:{REDIS_PORT}",
        "hits": cache_metrics["hits"],
        "misses": cache_metrics["misses"],
        "hit_ratio_percent": hit_ratio,
        "evictions": cache_metrics["evictions"],
        "cached_keys_count": keys_count,
        "total_requests": cache_metrics["total_read_requests"]
    }
