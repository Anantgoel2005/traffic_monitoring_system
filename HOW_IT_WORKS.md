# How It Works: Traffic Intelligence Dashboard

> **Scope note:** Violation and accident outputs are experimental image-coordinate heuristics for demonstrating an analytics pipeline. They are not calibrated measurements, legal determinations, or emergency alerts. The safe demo uses synthetic telemetry; full vision mode requires authorized local footage.

This document explains the internal architecture, data flow, and logic of the Traffic Monitoring System. It is intended for developers, evaluators, or anyone who wants to understand how the system processes raw video footage into real-time traffic intelligence.

---

## 1. System Architecture

The system is split into two main layers, communicating primarily over WebSockets for low latency:

1. **Backend (Python / FastAPI)**: Handles heavy lifting—video decoding, AI inference, tracking, database operations, and serving the API.
2. **Frontend (React / Vite)**: A lightweight, responsive dashboard that consumes real-time telemetry and renders charts, metrics, and the live video feed.

### Core Backend Components
- **Vision Engine (`vision_engine.py`)**: A daemon thread that constantly reads video frames, runs the YOLO object detector, tracks vehicles using ByteTrack, and calculates density, violations, and accidents.
- **ML Predictor (`ml_predictor.py`)**: A Machine Learning module (Random Forest) that predicts a "Risk Score" based on current congestion, violation rates, and time of day. It trains itself on historical database records.
- **FastAPI App (`main.py`)**: Serves the REST API, manages WebSocket connections to push data to the frontend, and streams the MJPEG video feed.
- **Database (`models.py`)**: A SQLite database (via SQLAlchemy) that persistently logs traffic density (`TrafficLog`), violations (`Violation`), and accidents (`AccidentEvent`).

---

## 2. Step-by-Step Data Flow

Here is the exact lifecycle of a single video frame as it travels through the system:

### Phase A: Vision Processing (Every Frame)
1. **Frame Capture**: `vision_engine.generate_stream()` reads a frame from the video source.
2. **AI Detection**: The frame is resized and passed to the **YOLO-World** model. YOLO-World is an open-vocabulary detector, meaning it uses CLIP text embeddings to detect Indian-specific classes like "auto rickshaw", "tuk tuk", and "scooter", alongside standard cars and buses.
3. **Tracking**: The detected bounding boxes are passed to **ByteTrack**. ByteTrack assigns a unique, persistent ID to each vehicle (e.g., Car #45). This allows the system to follow a vehicle across multiple frames to calculate speed and direction.
4. **Metric Calculation**:
   - **Counting**: The system counts active tracks to determine the total number of vehicles.
   - **Density**: Total vehicles divided by the `DENSITY_SCALE` (configurable) yields a congestion percentage.
   - **Line Crossing**: As a track's centroid moves from the top half of the screen to the bottom (or vice versa), a line-crossing event (N→S or S→N) is recorded.
   - **Quality**: The frame is analyzed for blur (Laplacian variance) and brightness.

### Phase B: Safety Event Detection (Every Frame)
With tracked bounding boxes and speed history, the engine checks for safety events:
1. **Speeding**: Calculates the pixel-per-second speed of every vehicle. If a vehicle is moving >2.5x faster than the *average* speed of traffic, a Speeding violation is flagged.
2. **Stationary / Broken Down**: If traffic is generally moving, but a specific vehicle has barely moved (<1.5 px/s) over the last 15 frames, it is flagged as a potential accident/breakdown.
3. **Collisions**: If two bounding boxes overlap significantly (Intersection over Union > 35%), it is flagged as an accident.
*(Note: To prevent spamming the database, per-vehicle cooldowns of 12-15 seconds are applied after logging an event).*

### Phase C: Data Distribution (Every 3 Seconds & On Change)
1. **Database Logging**: Every 3 seconds, a snapshot of the current vehicle count and density is committed to the SQLite database. Any newly detected violations or accidents are also committed.
2. **Frame Encoding**: The annotated frame (with bounding boxes drawn) is compressed to JPEG and stored in a shared memory buffer (`latest_frame`), protected by a thread lock.
3. **WebSocket Push**: In `main.py`, a background async loop constantly checks the `latest_stats`. If the vehicle count or density has changed since the last check, it requests a fresh risk prediction from the ML Predictor, bundles the stats and risk data, and pushes it instantly to all connected UI clients via WebSockets.

### Phase D: Frontend Rendering
1. **Live Feed**: An `<img>` tag constantly fetches the `/video_feed` endpoint, which streams the shared JPEG buffer as a continuous MJPEG (Motion JPEG) stream.
2. **Live Data**: The React app receives the WebSocket payload and instantly updates the KPI cards, the vehicle breakdown list, and the risk progress bar.
3. **Historical Charts**: The density chart polls the database every 5 seconds to draw a historical trend line of congestion over the last few minutes.

---

## 3. The ML Risk Predictor Deep Dive

The `RiskPredictor` class demonstrates how the system learns from its own collected data.

1. **Initialization**: On startup, it attempts to load up to 3,000 of the most recent `TrafficLog` rows from the database.
2. **Labeling**: It automatically labels historical rows based on congestion thresholds (e.g., density > 70% is "High Risk").
3. **Training**: It trains a `RandomForestClassifier` using `StandardScaler` for feature normalization. The features used are:
   - Time of day (Hour)
   - Traffic Density
   - Violation Rate (approximated by high vehicle volumes)
4. **Fallback**: If the database is brand new and has fewer than 30 records, it falls back to a hardcoded synthetic baseline model so the system functions immediately on day one.
5. **Continuous Learning**: A daemon thread in `main.py` calls `retrain_predictor()` every 30 minutes, ensuring the model adapts to new traffic patterns over time.

---

## 4. Design Decisions & Optimizations

- **Why WebSockets?** Originally, the dashboard polled the backend via HTTP every 2 seconds. This caused overlapping requests and lag. WebSockets ensure data is pushed *only when it changes*, reducing network overhead and providing sub-100ms UI updates.
- **Why YOLO-World?** Standard YOLOv8 models (trained on the COCO dataset) do not know what an auto-rickshaw is. YOLO-World allows us to define classes purely by text prompt, drastically improving accuracy on Indian roads without requiring a massive custom dataset training loop.
- **Why Thread Locks?** The Vision Engine writes frames and stats at its own pace (e.g., 22 FPS), while the API reads them whenever a network request or WebSocket tick happens. `threading.Lock()` ensures that a frame isn't read halfway through being written, preventing corrupted jpegs or race conditions.
