import asyncio
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from models import get_db, SessionLocal, Violation, TrafficLog, AccidentEvent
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


# ---------------------------------------------------------------------------
# Background ML retraining (every 30 minutes)
# ---------------------------------------------------------------------------

def _retrain_loop():
    """Daemon thread: retrain the ML model on real DB data every 30 minutes."""
    while True:
        time.sleep(1800)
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

    # 2. Initial ML retraining on real DB data.
    db = SessionLocal()
    try:
        retrain_predictor(db)
    finally:
        db.close()

    # 3. Background ML retraining thread (every 30 min).
    retrain_thread = threading.Thread(target=_retrain_loop, daemon=True, name="MLRetrain")
    retrain_thread.start()

    yield

    # Shutdown
    vision_engine.stop_engine()
    worker.join(timeout=3.0)


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------

app = FastAPI(title="Traffic AI API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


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
    return StreamingResponse(
        _video_gen(),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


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
            violation_rate = 0.2 if stats["vehicle_count"] > 10 else 0.0
            risk = get_risk_assessment(stats["density"], violation_rate)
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
    violation_rate = 0.2 if stats["vehicle_count"] > 10 else 0.0
    risk = get_risk_assessment(stats["density"], violation_rate)
    return {"stats": stats, "risk": risk}


@app.get("/api/classes/history")
def get_class_history():
    return vision_engine.get_class_history()[-40:]


@app.get("/api/violations/recent")
def get_recent_violations(db: Session = Depends(get_db)):
    return db.query(Violation).order_by(Violation.id.desc()).limit(10).all()


@app.get("/api/density/history")
def get_density_history(db: Session = Depends(get_db)):
    logs = db.query(TrafficLog).order_by(TrafficLog.id.desc()).limit(20).all()
    return list(reversed(logs))


@app.get("/api/accidents/recent")
def get_recent_accidents(db: Session = Depends(get_db)):
    return db.query(AccidentEvent).order_by(AccidentEvent.id.desc()).limit(5).all()
