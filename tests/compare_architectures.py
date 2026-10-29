"""
Scientific Architecture Comparison:
1. Standalone Single Server (Масштабталмаған жалғыз сервер)
2. Clustered Multi-Node + Load Balancer (Масштабталған 3-түйінді кластер)
Нәтижелерді салыстырмалы график ретінде сақтайды.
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

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from load_tester import benchmark

async def run_comparison():
    print("=" * 75)
    print(" 🔬 ҒЫЛЫМИ САЛЫСТЫРМАЛЫ ЭКСПЕРИМЕНТ: БІР СЕРВЕР VS LOAD BALANCER КЛАСТЕРІ")
    print("=" * 75)

    test_requests = 300
    test_concurrency = 25
    workload_param = "delay=0.02&cpu_intensity=50"

    # 1-кезең: Жалғыз серверді тікелей жүктеу (Port 8001)
    print("\n[ЭКСПЕРИМЕНТ 1] Жалғыз дербес серверге жүктеме түсіру...")
    single_res = await benchmark(
        url=f"http://127.0.0.1:8001/api/work?{workload_param}",
        total_requests=test_requests,
        concurrency=test_concurrency
    )

    await asyncio.sleep(2)

    # 2-кезең: Масштабталған кластерге жүктеме түсіру (Port 8000)
    print("\n[ЭКСПЕРИМЕНТ 2] Load Balancer + 3 серверлік кластерге жүктеме түсіру...")
    cluster_res = await benchmark(
        url=f"http://127.0.0.1:8000/api/work?{workload_param}",
        total_requests=test_requests,
        concurrency=test_concurrency
    )

    # Салыстырмалы кесте
    rps_gain = ((cluster_res["rps"] - single_res["rps"]) / single_res["rps"]) * 100 if single_res["rps"] > 0 else 0
    lat_reduction = ((single_res["avg_latency"] - cluster_res["avg_latency"]) / single_res["avg_latency"]) * 100 if single_res["avg_latency"] > 0 else 0

    print("\n" + "=" * 75)
    print(" 🏆 САЛЫСТЫРМАЛЫ ҚОРЫТЫНДЫ (COMPARISON SUMMARY)")
    print("=" * 75)
    print(f" Метрика                         | 1 Сервер        | 3-Сервер Кластер | Айырмашылық")
    print("-" * 75)
    print(f" Өткізу қабілеті (RPS)           | {single_res['rps']:>8.2f} req/s | {cluster_res['rps']:>10.2f} req/s | +{rps_gain:>5.1f}% Өсім")
    print(f" Орташа кідіріс (Avg Latency)    | {single_res['avg_latency']:>8.2f} ms    | {cluster_res['avg_latency']:>10.2f} ms    | -{lat_reduction:>5.1f}% Төмендеу")
    print(f" 95%-дық кідіріс (p95 Latency)   | {single_res['p95']:>8.2f} ms    | {cluster_res['p95']:>10.2f} ms    | Жылдамырақ")
    print(f" Сәтті сұраныс үлесі             | {single_res['success_rate']:>8.1f} %     | {cluster_res['success_rate']:>10.1f} %    | Тұрақтылық")
    print("=" * 75)

    # График салу
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))
    fig.patch.set_facecolor('#0f172a')
    
    categories = ['Жалғыз сервер', '3-Сервер Кластер\n(Load Balancer)']
    colors = ['#ef4444', '#10b981']

    # 1. Throughput (RPS) графигі
    ax1.set_facecolor('#1e293b')
    bars1 = ax1.bar(categories, [single_res['rps'], cluster_res['rps']], color=colors, width=0.5)
    ax1.set_title('Өткізу қабілеті (RPS - Неғұрлым көп, соғұрлым жақсы)', color='white', fontsize=12, pad=12)
    ax1.set_ylabel('Requests per Second', color='#94a3b8')
    ax1.tick_params(colors='#94a3b8')
    for bar in bars1:
        yval = bar.get_height()
        ax1.text(bar.get_x() + bar.get_width()/2.0, yval + 1, f'{yval:.1f} RPS', ha='center', va='bottom', color='white', fontweight='bold')

    # 2. Latency графигі
    ax2.set_facecolor('#1e293b')
    bars2 = ax2.bar(categories, [single_res['avg_latency'], cluster_res['avg_latency']], color=colors, width=0.5)
    ax2.set_title('Орташа кідіріс (Latency, ms - Неғұрлым аз, соғұрлым жақсы)', color='white', fontsize=12, pad=12)
    ax2.set_ylabel('Кідіріс (Миллисекунд)', color='#94a3b8')
    ax2.tick_params(colors='#94a3b8')
    for bar in bars2:
        yval = bar.get_height()
        ax2.text(bar.get_x() + bar.get_width()/2.0, yval + 1, f'{yval:.1f} ms', ha='center', va='bottom', color='white', fontweight='bold')

    plt.tight_layout()
    chart_path = os.path.join(os.path.dirname(__file__), "architecture_benchmark_comparison.png")
    plt.savefig(chart_path, dpi=200, facecolor=fig.get_facecolor(), edgecolor='none')
    print(f"📊 График сәтті сақталды: {chart_path}")

if __name__ == "__main__":
    asyncio.run(run_comparison())
