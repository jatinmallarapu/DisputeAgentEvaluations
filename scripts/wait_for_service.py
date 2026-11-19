"""Bound CI readiness without confusing an unavailable queue with an empty evaluation."""

import time

import httpx

for _ in range(30):
    try:
        httpx.get("http://127.0.0.1:8000/health", timeout=2).raise_for_status()
        break
    except httpx.HTTPError:
        time.sleep(1)
else:
    raise RuntimeError("API/Redis readiness deadline exceeded")
