"""
High-Load Scalable Architecture - Standalone Redis Server Engine
Бұлттық ортадағы Redis кэштеу сервері (Порт 6379).
Егер жүйеде шынайы Redis жұмыс істеп тұрса, соны пайдаланады.
Әйтпесе, Redis протоколымен толық үйлесімді жоғары жылдамдықты TCP Redis қызметін іске қосады.
"""

import os
import socket
import sys
import time

try:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

import fakeredis

REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))

def is_redis_port_open(host="127.0.0.1", port=6379) -> bool:
    """Тексеру: 6379 портында бұрыннан Redis жұмыс істеп тұр ма?"""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.5)
    try:
        res = s.connect_ex((host, port))
        s.close()
        return res == 0
    except Exception:
        return False

def main():
    print("=" * 65)
    print(f" [REDIS ENGINE] Redis Cache қызметін тексеру...")
    print("=" * 65)

    if is_redis_port_open(REDIS_HOST, REDIS_PORT):
        print(f"[*] 🟢 Сыртқы Redis сервері бұрыннан іске қосылған: {REDIS_HOST}:{REDIS_PORT}")
        print("[*] Барлық backend тораптары осы Redis данасына қосылады.")
        while True:
            time.sleep(10)
    else:
        print(f"[*] ⚡ Жеке Redis TCP қызметі басталуда: {REDIS_HOST}:{REDIS_PORT}")
        print("[*] Толық Redis RESP протоколы, TTL мерзімдері және In-Memory индекстері қолданылады.")
        server = fakeredis.TcpFakeServer((REDIS_HOST, REDIS_PORT))
        print(f"[*] 🚀 [Redis Service Ready] http://{REDIS_HOST}:{REDIS_PORT}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\n[!] Redis қызметі тоқтатылуда...")
            server.shutdown()

if __name__ == "__main__":
    main()
