"""
High-Load Scalable Architecture - Benchmark Runner Shortcut
Стресс-тестіні бірден бастауға арналған ыңғайлы скрипт.
"""

import asyncio
import sys
import os

# tests каталогын қосу
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "tests"))
from compare_architectures import run_comparison

if __name__ == "__main__":
    print("🔬 Жоғары жүктемелі веб-қосымшаның масштабталуын зерттеу басталуда...")
    asyncio.run(run_comparison())
