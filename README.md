# Traffic Intelligence Dashboard

A real-time AI traffic monitoring system for Indian urban roads. Detects vehicles, estimates congestion, flags violations and accidents, and streams everything to a live web dashboard.

---

## Features

- **Live MJPEG video stream** with bounding-box overlays
- **YOLO-World detection** — car, bus, truck, bike, auto rickshaw, tuk tuk, scooter, rickshaw, van
- **ByteTrack multi-object tracking** with per-vehicle IDs and line-crossing counts
- **Real-time WebSocket dashboard** — sub-second updates, no polling lag
- **Violation detection** — relative over-speed flagged and logged to DB
- **Accident detection** — stationary-in-traffic and bounding-box overlap
- **ML risk predictor** — RandomForest trained on live DB data, retrained every 30 min
- **Feed quality scoring** — blur and brightness analysis per frame

---

## Project Structure

```
traffic_monitoring_system/
├── backend/
│   ├── main.py            # FastAPI app — REST + WebSocket endpoints
│   ├── vision_engine.py   # YOLO inference, tracking, detection loop
│   ├── ml_predictor.py    # Risk predictor (trains on real DB data)
│   ├── models.py          # SQLAlchemy DB models
│   └── requirements.txt   # Python dependencies
├── frontend/
│   ├── src/
│   │   ├── App.jsx        # Main React dashboard component
│   │   ├── index.css      # Global styles
│   │   └── main.jsx       # React entry point
│   ├── index.html
│   └── package.json
├── run_system.bat         # Start both servers (Windows)
└── stop_system.bat        # Stop both servers (Windows)
```

---

## Setup

### Prerequisites
- Python 3.10+
- Node.js 18+
- Git

### Backend

```bash
cd backend
python -m venv venv
venv\Scripts\activate          # Windows
pip install -r requirements.txt
```

**YOLO model weights** — download and place in `backend/`:
- [`yolov8s-world.pt`](https://github.com/ultralytics/assets/releases) — YOLO-World (recommended)
- [`yolov8n.pt`](https://github.com/ultralytics/assets/releases) — COCO fallback (auto-downloaded by Ultralytics)

**Video source** — place your traffic footage at:
```
backend/traffic_video_highres.mp4
```
Fallback: `backend/traffic_video.mp4`

### Frontend

```bash
cd frontend
npm install
```

---

## Running

### One-click (Windows)
```
run_system.bat
```
This starts the backend on **:8000** and frontend on **:3030**.

### Manual
```bash
# Terminal 1 — Backend
cd backend
set TRAFFIC_PROFILE=balanced
venv\Scripts\python -m uvicorn main:app --host 0.0.0.0 --port 8000

# Terminal 2 — Frontend
cd frontend
npx vite --port 3030 --host 0.0.0.0
```

### Stop
```
stop_system.bat
```

---

## Configuration

All tunable via environment variables — no code changes needed.

| Variable | Default | Description |
|---|---|---|
| `TRAFFIC_PROFILE` | `balanced` | `fast` / `balanced` / `accurate` |
| `TRAFFIC_DENSITY_SCALE` | `20` | Vehicles at 100% congestion |
| `YOLO_AUTOINSTALL` | `False` | Prevent Ultralytics auto-downloads |

---

## API Endpoints

| Endpoint | Description |
|---|---|
| `GET /video_feed` | MJPEG live stream |
| `WS  /ws/stats` | WebSocket — real-time stats push |
| `GET /api/stats/live` | Current stats snapshot (REST fallback) |
| `GET /api/density/history` | Last 20 DB traffic log entries |
| `GET /api/classes/history` | Last 40 in-memory class snapshots |
| `GET /api/violations/recent` | Last 10 violation records |
| `GET /api/accidents/recent` | Last 5 accident records |
| `GET /docs` | Interactive Swagger UI |

---

## Tech Stack

| Layer | Technology |
|---|---|
| Vision AI | Ultralytics YOLOv8 / YOLO-World + ByteTrack |
| Backend | FastAPI + SQLAlchemy (SQLite) |
| ML | scikit-learn RandomForestClassifier |
| Frontend | React 18 + Chart.js + Vite |
| Streaming | MJPEG over HTTP + WebSocket (FastAPI) |
