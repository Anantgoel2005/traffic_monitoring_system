"""Deterministic traffic telemetry for demos, tests, and contributor setup."""

import copy
import math
import threading
import time
from collections import deque

IS_DEMO = True
stop_event = threading.Event()
stats_lock = threading.Lock()
class_history: deque = deque(maxlen=120)

latest_stats = {
    "vehicle_count": 18, "violations": 2, "accidents": 0, "density": 0.72,
    "vehicle_breakdown": {"bike": 7, "auto": 3, "car": 6, "bus": 1, "truck": 1},
    "tracking_enabled": True, "profile": "deterministic demo", "mode": "demo",
    "line_crossings": {"north_to_south": 31, "south_to_north": 24},
    "alerts": [{"type": "moderate_congestion", "severity": "medium", "message": "Congestion building up"}],
    "quality": {"score": 92.0, "blur": 184.0, "brightness": 126.0},
}


def start_engine() -> None:
    stop_event.clear()


def stop_engine() -> None:
    stop_event.set()


def generate_stream() -> None:
    """Produce repeatable, gently changing telemetry without models or footage."""
    tick = 0
    while not stop_event.wait(0.8):
        density = 0.64 + 0.12 * math.sin(tick / 4)
        breakdown = {"bike": 7 + (tick // 2) % 3, "auto": 3, "car": 6 + tick % 3, "bus": 1, "truck": 1}
        with stats_lock:
            latest_stats.update({"vehicle_count": sum(breakdown.values()), "density": round(density, 3), "vehicle_breakdown": breakdown})
            class_history.append({"timestamp": time.time(), "vehicle_breakdown": dict(breakdown), "density": round(density, 3)})
        tick += 1


def get_latest_frame() -> None:
    return None


def get_latest_stats() -> dict:
    with stats_lock:
        return copy.deepcopy(latest_stats)


def get_class_history() -> list:
    with stats_lock:
        return list(class_history)


def get_demo_svg() -> str:
    """Return a lightweight animated road scene for the dashboard feed."""
    return """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">
<defs><linearGradient id="sky" x2="0" y2="1"><stop stop-color="#111827"/><stop offset="1" stop-color="#1e293b"/></linearGradient></defs>
<rect width="1280" height="720" fill="url(#sky)"/><rect x="260" width="760" height="720" fill="#172033"/>
<path d="M640 0v720" stroke="#f8fafc" stroke-width="6" stroke-dasharray="34 30" opacity=".65"/><path d="M420 0v720M860 0v720" stroke="#fbbf24" stroke-width="4" opacity=".8"/>
<g fill="#60a5fa"><rect x="485" y="100" width="105" height="58" rx="14"><animate attributeName="y" from="-80" to="760" dur="5.5s" repeatCount="indefinite"/></rect><rect x="700" y="520" width="105" height="58" rx="14"><animate attributeName="y" from="760" to="-80" dur="6.5s" repeatCount="indefinite"/></rect></g>
<g fill="#34d399"><rect x="480" y="420" width="70" height="42" rx="12"><animate attributeName="y" from="-60" to="760" dur="4.4s" repeatCount="indefinite"/></rect><rect x="730" y="180" width="70" height="42" rx="12"><animate attributeName="y" from="760" to="-60" dur="4.8s" repeatCount="indefinite"/></rect></g>
<g fill="none" stroke="#818cf8" stroke-width="3"><rect x="468" y="85" width="135" height="88" rx="8"/><rect x="687" y="505" width="135" height="88" rx="8"/></g>
<text x="42" y="62" fill="#e2e8f0" font-family="system-ui" font-size="28" font-weight="700">SAFE DEMO FEED</text><text x="42" y="98" fill="#94a3b8" font-family="system-ui" font-size="20">Deterministic synthetic telemetry · no camera required</text>
</svg>"""
