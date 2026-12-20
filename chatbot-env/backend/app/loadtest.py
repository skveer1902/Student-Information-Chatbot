"""Concurrency test for /chat with a simulated model delay (no API key needed).

    python loadtest.py --users 100 --delay 0.8

Logs in N students, sends N chat questions at once, and reports latency.
The model is replaced by an async stand-in that waits --delay seconds,
so results measure the app, not OpenAI.
"""

import argparse
import asyncio
import os
import statistics
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tests"))
os.environ.setdefault("DATABASE_URL", f"sqlite:///{os.path.join(tempfile.mkdtemp(), 'load.db')}")

import httpx  # noqa: E402

import load_data  # noqa: E402
import main  # noqa: E402
from fake_llm import FakeLLM  # noqa: E402

QUESTIONS = ["What is my GPA?", "Show my tuition balance",
             "When was my ID card issued?", "Show the academic calendar"]


async def run(users: int, delay: float):
    load_data.load()
    main.set_llm(FakeLLM(delay=delay))
    students = list(load_data.read_csv(os.path.join(load_data.DATA_DIR, "students.csv")))
    students = (students * (users // len(students) + 1))[:users]

    async with main.lifespan(main.app):
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=120) as c:
            tokens = []
            for s in students:
                r = await c.post("/login", json={"role": "student", "user_id": s["id_number"], "password": s["password"]})
                tokens.append(r.json()["token"])

            async def one(i):
                t = time.perf_counter()
                r = await c.post("/chat", json={"message": QUESTIONS[i % 4]},
                                 headers={"Authorization": f"Bearer {tokens[i]}"})
                ok = r.status_code == 200 and not r.json()["response"].startswith(("⚠", "🔒", "Sorry"))
                return time.perf_counter() - t, ok

            start = time.perf_counter()
            results = await asyncio.gather(*[one(i) for i in range(users)])
            wall = time.perf_counter() - start

    lat = sorted(r[0] for r in results)
    ok = sum(r[1] for r in results)
    p = lambda q: lat[min(len(lat) - 1, int(q * len(lat)))]
    print(f"users={users} model_delay={delay}s ok={ok}/{users} "
          f"p50={statistics.median(lat):.2f}s p95={p(0.95):.2f}s max={lat[-1]:.2f}s wall={wall:.2f}s")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--users", type=int, default=100)
    ap.add_argument("--delay", type=float, default=0.8)
    a = ap.parse_args()
    asyncio.run(run(a.users, a.delay))
