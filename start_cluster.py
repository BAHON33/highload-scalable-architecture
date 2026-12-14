"""Start a local demo; stop all owned children on exit."""
import argparse
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def wait_ready(url, child, seconds=25):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if child.poll() is not None:
            raise RuntimeError(f"Process exited with code {child.returncode}: {url}")
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except Exception:
            time.sleep(0.15)
    raise RuntimeError(f"Readiness timeout: {url}")

def main():
    parser = argparse.ArgumentParser(description="CloudScale Lab local cluster")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    parser.add_argument("--redis-port", type=int, default=int(os.getenv("REDIS_PORT", "6379")))
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--stop-file", default=None, help="Exit cleanly when this file appears")
    args = parser.parse_args()
    children = []
    env = os.environ.copy()
    env.update(PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", HOST="127.0.0.1",
               PORT=str(args.port), REDIS_PORT=str(args.redis_port))
    def start(script, *arguments):
        child = subprocess.Popen([sys.executable, str(ROOT / script), *arguments], cwd=ROOT, env=env,
                                 creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        children.append(child)
        return child
    def interrupted(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupted)
    try:
        for port in range(args.port, args.port + 4):
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", port))
        if not env.get("REDIS_URL"):
            import redis
            try:
                client = redis.Redis(host="127.0.0.1", port=args.redis_port,
                                     socket_connect_timeout=0.5, socket_timeout=0.5)
                client.ping()
                env["CACHE_IMPLEMENTATION"] = "redis (external, inspect server for details)"
                client.close()
            except redis.RedisError:
                env["CACHE_IMPLEMENTATION"] = "fakeredis"
                start("backend/redis_service.py")
        urls = []
        for i in range(1, 4):
            port = args.port + i
            url = f"http://127.0.0.1:{port}"
            child = start("backend/app.py", "--id", f"Server-{i}", "--port", str(port), "--weight", str(i))
            wait_ready(url + "/health", child)
            urls.append(url)
        env["BACKEND_URLS"] = ",".join(urls)
        if os.getenv("RENDER"):
            env["HOST"] = "0.0.0.0"
        lb = start("load_balancer/balancer.py")
        base = f"http://127.0.0.1:{args.port}"
        wait_ready(base + "/ready", lb)
        print(f"CloudScale Lab READY\nShop: {base}/\nDashboard: {base}/dashboard", flush=True)
        if not args.no_browser:
            webbrowser.open(base + "/shop")
        while not (args.stop_file and Path(args.stop_file).exists()):
            for child in children:
                if child.poll() is not None:
                    raise RuntimeError(f"A cluster process exited: {child.returncode}")
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("Stopping CloudScale Lab...", flush=True)
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
        for child in reversed(children):
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)

if __name__ == "__main__":
    main()
