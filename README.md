# Traffic Intelligence Dashboard

[![CI](https://github.com/Anantgoel2005/traffic_monitoring_system/actions/workflows/ci.yml/badge.svg)](https://github.com/Anantgoel2005/traffic_monitoring_system/actions/workflows/ci.yml)
[![CodeQL](https://github.com/Anantgoel2005/traffic_monitoring_system/actions/workflows/codeql.yml/badge.svg)](https://github.com/Anantgoel2005/traffic_monitoring_system/actions/workflows/codeql.yml)
[![Release](https://img.shields.io/github/v/release/Anantgoel2005/traffic_monitoring_system?display_name=tag&sort=semver)](https://github.com/Anantgoel2005/traffic_monitoring_system/releases/latest)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](backend/requirements.txt)
[![React 18](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)](frontend/package.json)

> **Real-time computer-vision traffic analytics with a zero-asset safe demo.**

Traffic Intelligence Dashboard detects and tracks road vehicles, estimates congestion, surfaces heuristic safety events, and streams telemetry to a responsive React console. The repository includes a deterministic demo mode, so reviewers can experience the complete dashboard without downloading model weights or supplying traffic footage.

![Traffic Intelligence Dashboard running its deterministic safe demo](docs/assets/dashboard.png)

## What it demonstrates

| Capability | Portfolio signal |
| --- | --- |
| YOLO / YOLO-World detection | Practical computer-vision inference on Indian road classes |
| ByteTrack identities | Multi-object tracking and directional line-crossing counts |
| Live dashboard | MJPEG video, WebSockets, REST history, and responsive charts |
| Safety heuristics | Explainable relative-speed and collision-candidate detection |
| Risk baseline | Reproducible Random Forest inference with optional retraining from observations |
| Safe demo | Animated synthetic road feed and deterministic telemetry with no large assets |

> [!IMPORTANT]
> Accident and violation outputs are experimental heuristic indicators, not legal determinations or emergency alerts. They require camera calibration, validation data, and human review before any operational use.

## Architecture

```mermaid
flowchart LR
    Video["Traffic video"] --> Vision["YOLO + ByteTrack engine"]
    Demo["Safe demo engine"] --> API["FastAPI control plane"]
    Vision --> API
    API --> DB[("SQLite telemetry")]
    API --> Stream["MJPEG + WebSocket + REST"]
    Stream --> UI["React analyst dashboard"]
```

The demo and vision engines implement the same dashboard-facing interface. Demo mode is intended for evaluation and CI; vision mode is intended for controlled local footage.

## Quick start: safe demo

The fastest path requires Docker with Compose v2:

```powershell
git clone https://github.com/Anantgoel2005/traffic_monitoring_system.git
cd traffic_monitoring_system
docker compose up --build
```

Open [http://localhost:3030](http://localhost:3030). The safe demo is the default and does not download models, contact external services, or require camera footage.

For a native setup, use Python 3.10–3.12 and Node.js 22:

```powershell
git clone https://github.com/Anantgoel2005/traffic_monitoring_system.git
cd traffic_monitoring_system

python -m venv backend\venv
backend\venv\Scripts\python -m pip install -r backend\requirements.txt
cd frontend
npm ci
cd ..

run_system.bat
```

Open [http://localhost:3030](http://localhost:3030).

### Manual startup

```powershell
$env:TRAFFIC_DEMO_MODE="true"
cd backend
.\venv\Scripts\python -m uvicorn main:app --host 127.0.0.1 --port 8000

# In a second terminal:
cd frontend
npm run dev -- --port 3030 --host 127.0.0.1
```

## Full vision mode

Install the optional vision dependencies:

```powershell
backend\venv\Scripts\python -m pip install -r backend\requirements-vision.txt
```

Place locally obtained assets in `backend/`:

- `yolov8s-world.pt` for open-vocabulary vehicle classes, or `yolov8n.pt` for the COCO fallback
- `traffic_video_highres.mp4`, or `traffic_video.mp4` as the fallback

Then start with vision mode explicitly enabled:

```powershell
$env:TRAFFIC_DEMO_MODE="false"
.\run_system.bat
```

Model weights, footage, and the local database are deliberately excluded from Git.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `TRAFFIC_DEMO_MODE` | `true` in `run_system.bat` | Use deterministic synthetic telemetry |
| `TRAFFIC_PROFILE` | `balanced` | `fast`, `balanced`, or `accurate` inference profile |
| `TRAFFIC_DENSITY_SCALE` | `20` | Vehicle count representing 100% congestion |
| `TRAFFIC_DATABASE_URL` | `sqlite:///./traffic_system.db` | SQLAlchemy database URL |
| `CORS_ORIGINS` | `http://localhost:3030` | Comma-separated trusted browser origins |
| `VITE_API_BASE_URL` | `http://localhost:8000` | Frontend REST and video origin |
| `VITE_WS_URL` | derived from API URL | Frontend WebSocket endpoint |

Copy `.env.example` as a reference. Vite-specific overrides belong in `frontend/.env.local`.

## API

| Endpoint | Description |
| --- | --- |
| `GET /health` | Health and active engine mode |
| `GET /video_feed` | MJPEG vision stream or animated demo SVG |
| `WS /ws/stats` | Live statistics, risk, and class history |
| `GET /api/stats/live` | Current statistics snapshot |
| `GET /api/density/history` | Recent density observations |
| `GET /api/violations/recent` | Recent heuristic violation candidates |
| `GET /api/accidents/recent` | Recent collision candidates |
| `GET /docs` | OpenAPI explorer |

## Validation

```powershell
cd backend
.\venv\Scripts\python -m pip install -r requirements-dev.txt
$env:TRAFFIC_DEMO_MODE="true"
$env:TRAFFIC_DATABASE_URL="sqlite://"
.\venv\Scripts\python -m pytest -q

cd ..\frontend
npm ci
npm run build
npm audit --audit-level=high
```

CI repeats the backend tests, compile checks, frontend production build, and dependency audit on every pull request.

Application containers run without model weights or video mounts, and the backend container uses an unprivileged user. Dependabot tracks Python, npm, and GitHub Actions updates.

## Responsible scope

This is a portfolio and research prototype. The included over-speed and overlap rules operate in image coordinates and are useful for demonstrating an event pipeline, but they are not calibrated speed measurement or validated accident detection. See [HOW_IT_WORKS.md](HOW_IT_WORKS.md) for the processing path and current limitations.

The API and video feed do not implement authentication. Bind the project to localhost or a trusted lab network; do not expose this prototype directly to the public internet. See [SECURITY.md](SECURITY.md) for reporting and deployment boundaries.
