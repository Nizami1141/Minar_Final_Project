"""In-memory metrics of the running backend, read by the alert engine.

Request metrics come from the HTTP middleware in main.py; external samples (e.g. how long Sentinel-2
took to answer) are reported through POST /api/monitoring/samples. Only the last hour is kept.
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque
from dataclasses import dataclass

KEEP_SECONDS = 3600


@dataclass(frozen=True)
class RequestSample:
    at: float
    method: str
    path: str
    status: int
    latency_ms: float


class MetricsStore:
    def __init__(self, clock=time.time):
        self._clock = clock
        self._lock = threading.Lock()
        self._requests: deque[RequestSample] = deque()
        self._samples: dict[str, deque[tuple[float, float]]] = {}

    # ---------- recording ----------
    def record_request(self, method: str, path: str, status: int, latency_ms: float) -> None:
        with self._lock:
            self._requests.append(RequestSample(self._clock(), method, path, status, latency_ms))
            self._trim()

    def record_sample(self, metric: str, value: float) -> None:
        with self._lock:
            self._samples.setdefault(metric, deque()).append((self._clock(), float(value)))
            self._trim()

    def _trim(self) -> None:
        cutoff = self._clock() - KEEP_SECONDS
        while self._requests and self._requests[0].at < cutoff:
            self._requests.popleft()
        for samples in self._samples.values():
            while samples and samples[0][0] < cutoff:
                samples.popleft()

    # ---------- reading ----------
    def _recent_requests(self, window_seconds: float) -> list[RequestSample]:
        cutoff = self._clock() - window_seconds
        with self._lock:
            # Health checks and the monitoring API itself would hide real traffic, so they are left out.
            return [r for r in self._requests if r.at >= cutoff and not _is_internal(r.path)]

    def p95_latency_ms(self, window_seconds: float, min_requests: int = 5) -> float | None:
        latencies = sorted(r.latency_ms for r in self._recent_requests(window_seconds))
        if len(latencies) < min_requests:
            return None
        index = max(0, math.ceil(0.95 * len(latencies)) - 1)
        return round(latencies[index], 1)

    def count_5xx(self, window_seconds: float) -> int:
        return sum(1 for r in self._recent_requests(window_seconds) if r.status >= 500)

    def last_samples(self, metric: str, window_seconds: float, n: int) -> list[float]:
        cutoff = self._clock() - window_seconds
        with self._lock:
            values = [v for at, v in self._samples.get(metric, ()) if at >= cutoff]
        return values[-n:]

    def snapshot(self, window_seconds: float = 300) -> dict:
        requests = self._recent_requests(window_seconds)
        return {
            "window_seconds": window_seconds,
            "requests": len(requests),
            "http_5xx_count": sum(1 for r in requests if r.status >= 500),
            "api_p95_latency_ms": self.p95_latency_ms(window_seconds, min_requests=1),
            "sentinel_response_ms_last": self.last_samples("sentinel_response_ms", window_seconds, 3),
        }


def _is_internal(path: str) -> bool:
    return path in ("/", "/health") or path.startswith("/api/monitoring") or path.startswith("/docs") \
        or path == "/openapi.json"


metrics = MetricsStore()
