"""Genera tráfico contra la API desplegada (para ver dashboard, DynamoDB y autoescalado).
Uso: python3 scripts/load_test.py http://<alb>/ --n 2000 --workers 20
"""
import argparse
import json
import random
import sys
import time
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from data.generate_data import generate  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("url")
ap.add_argument("--n", type=int, default=1000)
ap.add_argument("--workers", type=int, default=10)
ap.add_argument("--drift", action="store_true")
a = ap.parse_args()
df = generate(a.n, seed=random.randint(100, 10_000), drift=a.drift).drop(columns=["es_fraude"])
df["ciudad"] = df["ciudad"].fillna("Otra")
df["monto_promedio_30d"] = df["monto_promedio_30d"].fillna(df["monto"])
df = df.fillna(0)
rows = df.to_dict("records")


def send(r):
    req = urllib.request.Request(a.url.rstrip("/") + "/predict", data=json.dumps(r).encode(),
                                 headers={"Content-Type": "application/json"})
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read())["decision"], time.perf_counter() - t
    except Exception as e:  # contar errores en vez de abortar
        return f"ERROR {getattr(e, 'code', type(e).__name__)}", time.perf_counter() - t


t0 = time.time()
with ThreadPoolExecutor(a.workers) as ex:
    res = list(ex.map(send, rows))
lat = sorted(x[1] for x in res)
print(Counter(x[0] for x in res), f"{len(res)/(time.time()-t0):.1f} req/s",
      f"p50={lat[len(lat)//2]*1000:.0f}ms p95={lat[int(len(lat)*.95)]*1000:.0f}ms")
