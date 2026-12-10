"""Observabilité réelle en mémoire pour la supervision admin.

Les journaux et métriques proviennent des requêtes réellement traitées par le
processus FastAPI. Aucune valeur n'est inventée.
"""

import hashlib
import os
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

try:  # Linux (Docker)
    import resource
except ImportError:  # Windows (développement local)
    resource = None  # type: ignore

MAX_LOGS = 1000
SESSION_TTL_SECONDS = 30 * 60

_lock = threading.Lock()
_logs: deque = deque(maxlen=MAX_LOGS)
_request_times: deque = deque()
_sessions: Dict[str, float] = {}
_log_counter = 0
PROCESS_STARTED_AT = time.time()
_cpu_sample: Tuple[float, float] = (time.process_time(), time.time())


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def log_event(level: str, service: str, message: str, request_id: Optional[str] = None) -> None:
    """Ajoute un événement réel au journal circulaire."""
    global _log_counter
    with _lock:
        _log_counter += 1
        _logs.appendleft(
            {
                "id": f"log_{_log_counter:06d}",
                "timestamp": _now_iso(),
                "level": level.upper(),
                "service": service.lower(),
                "message": message,
                "request_id": request_id,
            }
        )


def service_for_path(path: str) -> str:
    lowered = path.lower()
    if "/auth" in lowered:
        return "auth"
    if "/documents" in lowered or "/rag" in lowered:
        return "rag"
    if "/audio" in lowered or "/whisper" in lowered:
        return "whisper"
    if "/conversations" in lowered:
        return "llm"
    if "/appointments" in lowered or "/rendezvous" in lowered:
        return "appointment"
    if "/admin" in lowered:
        return "admin"
    return "api"


def record_request(
    path: str,
    method: str,
    status_code: int,
    duration_ms: int,
    request_id: Optional[str],
    authorization: Optional[str] = None,
    session_token: Optional[str] = None,
) -> None:
    """Enregistre une requête effectivement traitée et met à jour les métriques."""
    now = time.time()
    raw_token = authorization or session_token
    with _lock:
        _request_times.append(now)
        cutoff = now - 60
        while _request_times and _request_times[0] < cutoff:
            _request_times.popleft()

        if raw_token:
            key = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()[:16]
            _sessions[key] = now
        stale = [k for k, ts in _sessions.items() if now - ts > SESSION_TTL_SECONDS]
        for key in stale:
            del _sessions[key]

    level = "ERROR" if status_code >= 500 else "WARNING" if status_code >= 400 else "INFO"
    log_event(
        level,
        service_for_path(path),
        f"{method} {path} -> {status_code} ({duration_ms}ms)",
        request_id,
    )


def get_logs(
    level: Optional[str] = None,
    service: Optional[str] = None,
    offset: int = 0,
    limit: int = 20,
) -> Tuple[List[dict], int]:
    with _lock:
        items = list(_logs)
    if level:
        items = [item for item in items if item["level"] == level.upper()]
    if service:
        items = [item for item in items if item["service"] == service.lower()]
    total = len(items)
    return items[offset : offset + limit], total


def _rss_mb() -> float:
    if resource is not None:
        # ru_maxrss est en KiB sous Linux.
        return float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) / 1024.0
    try:
        import psutil  # type: ignore

        return float(psutil.Process(os.getpid()).memory_info().rss) / (1024.0 * 1024.0)
    except Exception:
        return 0.0


def _memory_limit_mb() -> Optional[float]:
    for path in (
        "/sys/fs/cgroup/memory.max",
        "/sys/fs/cgroup/memory/memory.limit_in_bytes",
    ):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                value = handle.read().strip()
            if value and value != "max":
                return float(value) / (1024.0 * 1024.0)
        except Exception:
            continue

    # Docker Desktop peut exposer "max" : on utilise la mémoire physique visible.
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        return float(pages * page_size) / (1024.0 * 1024.0)
    except Exception:
        return None


def get_metrics() -> dict:
    global _cpu_sample
    now = time.time()
    with _lock:
        recent_requests = len(_request_times)
        active_sessions = len(_sessions)

    now_cpu = time.process_time()
    prev_cpu, prev_wall = _cpu_sample
    _cpu_sample = (now_cpu, now)
    wall_delta = max(now - prev_wall, 0.001)
    cpu_percent = max(0.0, min(100.0, ((now_cpu - prev_cpu) / wall_delta) * 100.0))

    rss_mb = _rss_mb()
    limit_mb = _memory_limit_mb()
    ram_percent = 0.0 if not limit_mb else max(0.0, min(100.0, (rss_mb / limit_mb) * 100.0))

    return {
        "cpu_percent": round(cpu_percent, 1),
        "ram_percent": round(ram_percent, 1),
        "requests_per_minute": recent_requests,
        "active_sessions": active_sessions,
        "uptime_seconds": int(now - PROCESS_STARTED_AT),
    }
