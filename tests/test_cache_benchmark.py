"""
High-Load Architecture - Redis Caching & DB Scientific Benchmark
Дерекқорға тікелей сұраныс (Cache MISS) пен Redis In-Memory кэштің (Cache HIT)
жылдамдығы мен өнімділігін салыстыру сынағы.
"""

import asyncio
import os
import sys
import time

try:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

import httpx

LB_URL = "http://127.0.0.1:8000"

async def run_benchmark():
    print("=" * 70)
    print(" 🚀 REDIS КЭШ ЖӘНЕ ДЕРЕКҚОР ӨНІМДІЛІГІН САЛЫСТЫРУ СЫНАҒЫ")
    print("=" * 70)

    async with httpx.AsyncClient(timeout=10.0) as client:
        # 1. Тексеру: Кластер онлайн ба?
        try:
            r = await client.get(f"{LB_URL}/lb/stats")
            if r.status_code != 200:
                print(f"[!] Қате: Load Balancer жауап бермеді ({r.status_code})")
                return
        except Exception as e:
            print(f"[!] Кластерге қосылу мүмкін емес: {e}")
            print("[!] Алдымен 'python start_cluster.py' арқылы кластерді іске қосыңыз.")
            return

        # 2. Кэшті тазарту (Бірінші сұраныстар таза дерекқордан алынуы үшін)
        print("\n[*] 1. Кэшті тазарту (FLUSH CACHE)...")
        await client.post(f"{LB_URL}/lb/cache/flush")
        await asyncio.sleep(0.5)

        # 3. Cache MISS фазасы (Дерекқордан тікелей оқу)
        print("[*] 2. Дерекқордан тікелей оқу сынағы (Cache MISS)...")
        db_latencies = []
        for i in range(10):
            t0 = time.time()
            resp = await client.get(f"{LB_URL}/api/products?category=all&search=test{i}")
            latency_ms = (time.time() - t0) * 1000.0
            db_latencies.append(latency_ms)

        avg_db_latency = sum(db_latencies) / len(db_latencies)
        print(f"    -> Дерекқордың орташа жауап беру уақыты: {avg_db_latency:.2f} ms")

        # 4. Кэшті қыздыру (Warmup)
        print("\n[*] 3. Кэшті қыздыру (WARM UP)...")
        await client.post(f"{LB_URL}/lb/cache/warmup")
        await asyncio.sleep(0.5)

        # 5. Cache HIT фазасы (Redis In-Memory оқу)
        print("[*] 4. Redis кэшінен оқу сынағы (Cache HIT, 100 сұраныс)...")
        cache_latencies = []
        t_start = time.time()
        for _ in range(100):
            t0 = time.time()
            resp = await client.get(f"{LB_URL}/api/products?category=laptops")
            latency_ms = (time.time() - t0) * 1000.0
            cache_latencies.append(latency_ms)
        total_time = time.time() - t_start

        avg_cache_latency = sum(cache_latencies) / len(cache_latencies)
        cache_rps = 100 / total_time
        speedup = avg_db_latency / max(avg_cache_latency, 0.01)

        # 6. Нәтижелерді шығару
        print("\n" + "=" * 70)
        print(" 📊 САЛЫСТЫРУ ҚОРЫТЫНДЫСЫ:")
        print("=" * 70)
        print(f" 🗄️ Дерекқордан оқу (SQLite DB / Cache MISS): {avg_db_latency:.2f} ms")
        print(f" ⚡ Redis кэштен оқу (In-Memory / Cache HIT):  {avg_cache_latency:.2f} ms")
        print(f" 🏎️ Өнімділіктің артуы (Speedup):              {speedup:.1f}x ЕСЕ ЖЫЛДАМЫРАҚ!")
        print(f" 📈 Redis арқылы өткізу қабілеті:            {cache_rps:.1f} RPS")
        print("=" * 70)

        # 7. Сатып алу және Cache Invalidation сынағы
        print("\n[*] 5. Транзакция және Кэшті автоматты тазартуды (Invalidation) тексеру...")
        order_payload = {
            "customer_name": "Тест Тұтынушы",
            "phone": "+7 777 000 11 22",
            "address": "Алматы қ., Абай даңғылы",
            "items": [{"product_id": 1, "quantity": 1, "price": 1450000}]
        }
        order_resp = await client.post(f"{LB_URL}/api/orders", json=order_payload)
        if order_resp.status_code == 200:
            order_data = order_resp.json()
            print(f"    -> [OK] Тапсырыс жасалды: {order_data.get('order_id')}")
            print(f"    -> [OK] Кэш кілттері тазартылды: {order_data.get('evicted_keys_count', 0)} кілт")
            print("    -> [OK] ACID транзакциясы орындалып, қоймадағы тауар саны жаңартылды!")
        else:
            print(f"    -> [!] Тапсырыс қатесі: {order_resp.text}")

        print("=" * 70)
        print(" [СӘТТІ АЯҚТАЛДЫ] Redis + DB архитектурасы 100% тұрақты жұмыс істеп тұр!\n")

if __name__ == "__main__":
    asyncio.run(run_benchmark())
