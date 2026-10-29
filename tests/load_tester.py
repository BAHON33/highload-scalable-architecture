"""
High-Load Scalable Architecture - Asynchronous Benchmark Suite
Жоғары жүктемелі веб-қосымша кластерін зерттеуге арналған стресс-тест құралы.
Throughput (RPS), Latency percentiles (p50, p95, p99), Error Rate, Node distribution.
"""

import argparse
import asyncio
import collections
import statistics
import sys
import time
from typing import Dict, List

try:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

import httpx

async def run_worker(
    worker_id: int,
    queue: asyncio.Queue,
    client: httpx.AsyncClient,
    target_url: str,
    results: List[dict]
):
    while not queue.empty():
        try:
            req_id = await queue.get()
        except asyncio.QueueEmpty:
            break

        start_time = time.perf_counter()
        node_name = "Unknown"
        status_code = 0
        is_success = False

        try:
            resp = await client.get(target_url, params={"request_id": f"bench-{req_id}"})
            status_code = resp.status_code
            node_name = resp.headers.get("x-handled-by-node", "Direct-or-Unknown")
            if resp.status_code == 200:
                is_success = True
        except Exception as e:
            status_code = 0
            node_name = f"Error: {type(e).__name__}"

        latency_ms = (time.perf_counter() - start_time) * 1000.0

        results.append({
            "req_id": req_id,
            "status_code": status_code,
            "latency_ms": latency_ms,
            "node_name": node_name,
            "is_success": is_success
        })

        queue.task_done()

async def benchmark(
    url: str,
    total_requests: int = 500,
    concurrency: int = 25,
    timeout: float = 10.0
):
    print("=" * 70)
    print(" 🚀 ЖОҒАРЫ ЖҮКТЕМЕЛІ ВЕБ-ҚОСЫМШАНЫ СЫНАУ (LOAD TESTING)")
    print("=" * 70)
    print(f" Мақсатты мекенжай: {url}")
    print(f" Жалпы сұраныстар:  {total_requests}")
    print(f" Параллельдік:      {concurrency} ағын")
    print("-" * 70)

    queue = asyncio.Queue()
    for i in range(1, total_requests + 1):
        queue.put_nowait(i)

    results: List[dict] = []

    limits = httpx.Limits(max_keepalive_connections=concurrency * 2, max_connections=concurrency * 4)
    async with httpx.AsyncClient(limits=limits, timeout=timeout) as client:
        start_ts = time.perf_counter()
        
        # Параллель жұмысшыларды жіберу
        workers = [
            asyncio.create_task(run_worker(i, queue, client, url, results))
            for i in range(concurrency)
        ]
        
        await asyncio.gather(*workers)
        total_time = time.perf_counter() - start_ts

    # Нәтижелерді талдау
    success_count = sum(1 for r in results if r["is_success"])
    failed_count = len(results) - success_count
    latencies = [r["latency_ms"] for r in results]
    latencies.sort()

    rps = len(results) / total_time if total_time > 0 else 0
    avg_latency = statistics.mean(latencies) if latencies else 0
    min_latency = latencies[0] if latencies else 0
    max_latency = latencies[-1] if latencies else 0
    
    # Процентильдер
    p50 = statistics.median(latencies) if latencies else 0
    p90 = latencies[int(len(latencies) * 0.90)] if latencies else 0
    p95 = latencies[int(len(latencies) * 0.95)] if latencies else 0
    p99 = latencies[int(len(latencies) * 0.99)] if latencies else 0

    # Серверлер арасында таралу үлесі
    distribution = collections.Counter(r["node_name"] for r in results)

    print("\n📊 СЫНАҚ НӘТИЖЕЛЕРІ ЖӘНЕ МЕТРИКАЛАР:")
    print(f"  • Орындалу уақыты:        {total_time:.2f} секунд")
    print(f"  • Өткізу қабілеті (RPS):  {rps:.2f} сұраныс/сек")
    print(f"  • Сәтті сұраныстар:       {success_count} ({success_count / len(results) * 100:.1f}%)")
    print(f"  • Сәтсіз сұраныстар:      {failed_count} ({failed_count / len(results) * 100:.1f}%)")
    print("\n⏱️ КІДІРІС КӨРСЕТКІШТЕРІ (LATENCY, MS):")
    print(f"  • Минималды кідіріс:      {min_latency:.2f} ms")
    print(f"  • Орташа кідіріс:         {avg_latency:.2f} ms")
    print(f"  • Медиана (p50):          {p50:.2f} ms")
    print(f"  • 90%-дық процентиль(p90):{p90:.2f} ms")
    print(f"  • 95%-дық процентиль(p95):{p95:.2f} ms")
    print(f"  • 99%-дық процентиль(p99):{p99:.2f} ms")
    print(f"  • Максималды кідіріс:     {max_latency:.2f} ms")

    print("\n🖥️ ЖҮКТЕМЕНІҢ СЕРВЕРЛЕРГЕ БӨЛІНУІ (NODE DISTRIBUTION):")
    for node, count in distribution.most_common():
        pct = (count / len(results)) * 100
        bar = "█" * int(pct / 3)
        print(f"  • {node:<22}: {count:>4} сұраныс ({pct:>5.1f}%) {bar}")
    print("=" * 70)

    return {
        "rps": rps,
        "avg_latency": avg_latency,
        "p95": p95,
        "p99": p99,
        "success_rate": (success_count / len(results)) * 100,
        "distribution": dict(distribution)
    }

def main():
    parser = argparse.ArgumentParser(description="High-Load Benchmark Runner")
    parser.add_argument("--url", default="http://127.0.0.1:8000/api/work?delay=0.015", help="Нысаналы URL")
    parser.add_argument("--requests", type=int, default=300, help="Жалпы сұраныстар саны")
    parser.add_argument("--concurrency", type=int, default=15, help="Параллель ағындар саны")
    parser.add_argument("--algo", type=str, default=None, choices=["round_robin", "weighted_round_robin", "least_connections", "random", "ip_hash"], help="Алгоритмді автоматты ауыстыру")
    parser.add_argument("--kill-server", type=int, default=None, help="Серверді сынақ үшін өшіру (0, 1 немесе 2)")
    parser.add_argument("--restore-all", action="store_true", help="Барлық серверлерді қалпына келтіру")
    args = parser.parse_args()

    if args.restore_all:
        try:
            with httpx.Client(timeout=3.0) as client:
                client.post("http://127.0.0.1:8000/lb/chaos/reset_all")
                print("✅ Барлық серверлер қалыпты режимге қайтарылды.")
        except Exception as e:
            print(f"⚠️ Қалпына келтіру қатесі: {e}")

    if args.kill_server is not None:
        try:
            with httpx.Client(timeout=3.0) as client:
                resp = client.post("http://127.0.0.1:8000/lb/chaos", json={"server_index": args.kill_server, "status": "dead"})
                print(f"💥 Сервер [{args.kill_server}] апаттық түрде өшірілді (DEAD / 503 симуляциясы).")
        except Exception as e:
            print(f"⚠️ Chaos қатесі: {e}")

    if args.algo:
        try:
            with httpx.Client(timeout=3.0) as client:
                resp = client.post("http://127.0.0.1:8000/lb/algorithm", json={"algorithm": args.algo})
                if resp.status_code == 200:
                    print(f"🔄 Балансировка алгоритмі ауыстырылды: {args.algo.upper()}")
        except Exception as e:
            print(f"⚠️ Алгоритмді ауыстыру ескертуі: {e}")

    asyncio.run(benchmark(args.url, args.requests, args.concurrency))

if __name__ == "__main__":
    main()
