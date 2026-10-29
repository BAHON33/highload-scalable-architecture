"""
High-Load Scalable Architecture - Cluster Master Launcher
Бір командамен бүкіл кластерді іске қосу менеджері:
- Server-1 (Порт 8001)
- Server-2 (Порт 8002)
- Server-3 (Порт 8003)
- Smart Load Balancer (Порт 8000) + Web Dashboard
"""

import os
import signal
import subprocess
import sys
import time
import webbrowser

# UTF-8 консоль үйлесімділігі
try:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
PYTHON_EXE = sys.executable

processes = []

def start_process(cmd, name):
    print(f"  [+] {name} іске қосылуда...")
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.Popen(cmd, cwd=PROJECT_ROOT, env=env)
    processes.append((name, p))
    return p

def main():
    print("=" * 70)
    print(" [CLUSTER START] БҰЛТТЫҚ ЖОҒАРЫ ЖҮКТЕМЕЛІ ВЕБ-ҚОСЫМША КЛАСТЕРІ")
    print("=" * 70)

    try:
        # 0. Redis Server Engine (In-Memory / Real Redis)
        start_process(
            [PYTHON_EXE, "backend/redis_service.py"],
            "Redis Cache Server (Порт 6379)"
        )
        time.sleep(1.0)

        # 1. Сервер 1 (Alpha)
        start_process(
            [PYTHON_EXE, "backend/app.py", "--id", "Server-1 (Alpha)", "--port", "8001", "--weight", "1"],
            "Server-1 (Порт 8001, Салмақ 1)"
        )
        time.sleep(0.5)

        # 2. Сервер 2 (Beta)
        start_process(
            [PYTHON_EXE, "backend/app.py", "--id", "Server-2 (Beta)", "--port", "8002", "--weight", "2"],
            "Server-2 (Порт 8002, Салмақ 2)"
        )
        time.sleep(0.5)

        # 3. Сервер 3 (Gamma)
        start_process(
            [PYTHON_EXE, "backend/app.py", "--id", "Server-3 (Gamma)", "--port", "8003", "--weight", "3"],
            "Server-3 (Порт 8003, Салмақ 3)"
        )
        time.sleep(0.5)

        # 4. Smart Load Balancer
        lb_port = int(os.getenv("PORT", "8000"))
        start_process(
            [PYTHON_EXE, "load_balancer/balancer.py"],
            f"Smart Load Balancer (Порт {lb_port})"
        )

        time.sleep(2.0)

        dashboard_url = f"http://127.0.0.1:{lb_port}/dashboard"
        shop_url = f"http://127.0.0.1:{lb_port}/"
        print("\n" + "=" * 70)
        print(" [OK] БАРЛЫҚ ҚЫЗМЕТТЕР СӘТТІ ІСКЕ ҚОСЫЛДЫ!")
        print("=" * 70)
        print(f" [*] ⚡ Redis Cache Server:               http://127.0.0.1:6379")
        print(f" [*] 🛍️ Интернет-Дүкен (Клиенттер үшін): {shop_url}")
        print(f" [*] ⚙️ Басқару / Мониторинг Панелі (Админ): {dashboard_url}")
        print(f" [*] Load Balancer API:                  http://127.0.0.1:8000/api/work")
        print(f" [*] Backend Server 1:                   http://127.0.0.1:8001/api/info")
        print(f" [*] Backend Server 2:                   http://127.0.0.1:8002/api/info")
        print(f" [*] Backend Server 3:                   http://127.0.0.1:8003/api/info")
        print("-" * 70)
        print(" [!] Кластерді тоқтату үшін: осы терминалда Ctrl+C басыңыз.")
        print("=" * 70 + "\n")

        # Браузерді ашу
        try:
            webbrowser.open(dashboard_url)
        except Exception:
            pass

        # Процестерді қадағалау
        while True:
            for name, p in processes:
                if p.poll() is not None:
                    print(f"[!] Ескерту: {name} тоқтады (Exit code: {p.returncode})")
            time.sleep(2)

    except KeyboardInterrupt:
        print("\n[STOP] Кластер тоқтатылуда...")
    finally:
        for name, p in processes:
            try:
                p.terminate()
                p.wait(timeout=2)
            except Exception:
                p.kill()
        print("[OK] Барлық процестер толық өшірілді.")

if __name__ == "__main__":
    main()
