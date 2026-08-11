import asyncio
import os
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, Depends, WebSocket, WebSocketDisconnect
from fastapi.responses import Response, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from models import get_db, SessionLocal, Violation, TrafficLog, AccidentEvent
DEMO_MODE = os.getenv("TRAFFIC_DEMO_MODE", "false").lower() in {"1", "true", "yes"}
if DEMO_MODE:
    import demo_engine as vision_engine
else:
    import vision_engine
from ml_predictor import get_risk_assessment, retrain_predictor


# ---------------------------------------------------------------------------
# WebSocket connection manager
# ---------------------------------------------------------------------------

class _WSManager:
    def __init__(self):
        self._connections: list[WebSocket] = []
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket):
        await ws.accept()
        async with self._lock:
            self._connections.append(ws)

    async def disconnect(self, ws: WebSocket):
        async with self._lock:
            self._connections = [c for c in self._connections if c is not ws]

    async def broadcast(self, payload: dict):
        async with self._lock:
            dead = []
            for ws in self._connections:
                try:
                    await ws.send_json(payload)
                except Exception:
                    dead.append(ws)
            self._connections = [c for c in self._connections if c not in dead]


ws_manager = _WSManager()
retrain_stop = threading.Event()


# ---------------------------------------------------------------------------
# Background ML retraining (every 30 minutes)
# ---------------------------------------------------------------------------

def _retrain_loop():
    """Daemon thread: retrain the ML model on real DB data every 30 minutes."""
    while not retrain_stop.wait(1800):
        db = SessionLocal()
        try:
            retrain_predictor(db)
        finally:
            db.close()


# ---------------------------------------------------------------------------
# Application lifespan
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Load YOLO model and start vision worker thread.
    vision_engine.start_engine()
    worker = threading.Thread(
        target=vision_engine.generate_stream, daemon=True, name="VisionWorker"
    )
    worker.start()
    app.state.vision_worker = worker

    # Real vision mode can learn from accumulated observations. Demo mode must
    # remain independent of local database state.
    if not DEMO_MODE:
        db = SessionLocal()
        try:
            retrain_predictor(db)
        finally:
            db.close()
        retrain_stop.clear()
        retrain_thread = threading.Thread(target=_retrain_loop, daemon=True, name="MLRetrain")
        retrain_thread.start()

    yield

    # Shutdown
    vision_engine.stop_engine()
    retrain_stop.set()
    worker.join(timeout=3.0)


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------

app = FastAPI(title="Traffic Intelligence API", version="0.2.0", lifespan=lifespan)

cors_origins = [origin.strip() for origin in os.getenv(
    "CORS_ORIGINS", "http://localhost:3030"
).split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _risk_for_stats(stats: dict) -> dict:
    if DEMO_MODE:
        return {
            "score": 62.0,
            "level": "Medium",
            "trained_on_real_data": False,
            "factors": {"density": stats["density"], "violation_rate": 0.1, "source": "demo"},
        }
    violation_rate = 0.2 if stats["vehicle_count"] > 10 else 0.0
    return get_risk_assessment(stats["density"], violation_rate)


# ---------------------------------------------------------------------------
# MJPEG video stream
# ---------------------------------------------------------------------------

def _video_gen():
    while not vision_engine.stop_event.is_set():
        frame = vision_engine.get_latest_frame()
        if frame is not None:
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n" + frame + b"\r\n"
            )
        else:
            time.sleep(0.03)


@app.get("/video_feed")
def video_feed():
    if DEMO_MODE:
        return Response(vision_engine.get_demo_svg(), media_type="image/svg+xml")
    return StreamingResponse(
        _video_gen(),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


@app.get("/health")
def health():
    return {"status": "healthy", "mode": "demo" if DEMO_MODE else "vision"}


# ---------------------------------------------------------------------------
# WebSocket — real-time stats push
# ---------------------------------------------------------------------------

@app.websocket("/ws/stats")
async def websocket_stats(websocket: WebSocket):
    """Push a stats+risk+class_history snapshot every ~1 s (only when changed)."""
    await ws_manager.connect(websocket)
    last_sig = None
    try:
        while True:
            stats = vision_engine.get_latest_stats()
            risk = _risk_for_stats(stats)
            class_hist = vision_engine.get_class_history()

            payload = {
                "stats":         stats,
                "risk":          risk,
                "class_history": class_hist[-40:],
            }

            # Only push when something actually changed (compare vehicle count + density)
            sig = (stats["vehicle_count"], round(stats["density"], 2), stats["violations"])
            if sig != last_sig:
                await websocket.send_json(payload)
                last_sig = sig

            await asyncio.sleep(0.8)

    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await ws_manager.disconnect(websocket)


# ---------------------------------------------------------------------------
# REST endpoints (kept for compatibility + density history which needs DB)
# ---------------------------------------------------------------------------

@app.get("/api/stats/live")
def get_live_stats():
    stats = vision_engine.get_latest_stats()
    return {"stats": stats, "risk": _risk_for_stats(stats)}


@app.get("/api/classes/history")
def get_class_history():
    return vision_engine.get_class_history()[-40:]


@app.get("/api/violations/recent")
def get_recent_violations(db: Session = Depends(get_db)):
    return db.query(Violation).order_by(Violation.id.desc()).limit(10).all()


@app.get("/api/density/history")
def get_density_history(db: Session = Depends(get_db)):
    if DEMO_MODE:
        now = datetime.now(timezone.utc)
        values = [0.34, 0.41, 0.48, 0.57, 0.65, 0.72, 0.68, 0.74, 0.7, 0.64]
        return [
            {"id": index + 1, "timestamp": now - timedelta(seconds=(len(values) - index) * 5), "lane_id": 0, "vehicle_count": round(value * 25), "congestion_level": value}
            for index, value in enumerate(values)
        ]
    logs = db.query(TrafficLog).order_by(TrafficLog.id.desc()).limit(20).all()
    return list(reversed(logs))


@app.get("/api/accidents/recent")
def get_recent_accidents(db: Session = Depends(get_db)):
    return db.query(AccidentEvent).order_by(AccidentEvent.id.desc()).limit(5).all()
