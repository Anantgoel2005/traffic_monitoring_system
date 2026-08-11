import copy
import math
import cv2
import numpy as np
import time
import os
import importlib.util
from collections import deque
import threading

os.environ.setdefault("YOLO_AUTOINSTALL", "False")

from ultralytics import YOLO
from models import SessionLocal, TrafficLog

WORLD_CLASSES = [
    "car", "bus", "truck", "motorcycle", "bicycle",
    "auto rickshaw", "tuk tuk", "rickshaw", "scooter", "van",
]


def load_detection_model():
    """Load the best available YOLO model.

    Tries YOLO-World (requires openai-clip) for open-vocabulary Indian road
    class detection, then falls back to standard YOLOv8n (COCO classes).
    """
    clip_available = importlib.util.find_spec("clip") is not None
    if not clip_available:
        print("[Vision] CLIP not installed — using YOLOv8n (COCO classes).")
    else:
        for weight in ("yolov8s-world.pt", "yolov8n-world.pt"):
            try:
                m = YOLO(weight)
                m.set_classes(WORLD_CLASSES)
                print(f"[Vision] Loaded {weight} with {len(WORLD_CLASSES)} Indian road classes.")
                return m, True
            except Exception as e:
                print(f"[Vision] {weight} unavailable: {e}")
        print("[Vision] All YOLO-World weights failed — falling back to YOLOv8n.")

    m = YOLO("yolov8n.pt")
    print("[Vision] Loaded yolov8n.pt (COCO classes).")
    return m, False


# ---------------------------------------------------------------------------
# Profile configuration
# ---------------------------------------------------------------------------

PROFILE_PRESETS = {
    "fast": {
        "target_fps": 24, "infer_every_n": 3, "input_size": 416,
        "conf": 0.25, "stream_width": 960, "jpeg_quality": 65,
    },
    "balanced": {
        "target_fps": 22, "infer_every_n": 2, "input_size": 512,
        "conf": 0.22, "stream_width": 1280, "jpeg_quality": 70,
    },
    "accurate": {
        "target_fps": 20, "infer_every_n": 1, "input_size": 640,
        "conf": 0.2, "stream_width": 1280, "jpeg_quality": 72,
    },
}

PROFILE_NAME = os.getenv("TRAFFIC_PROFILE", "balanced").strip().lower()
if PROFILE_NAME not in PROFILE_PRESETS:
    PROFILE_NAME = "balanced"
ACTIVE_PROFILE = PROFILE_PRESETS[PROFILE_NAME]

TARGET_STREAM_FPS        = ACTIVE_PROFILE["target_fps"]
INFERENCE_EVERY_N_FRAMES = ACTIVE_PROFILE["infer_every_n"]
YOLO_INPUT_SIZE          = ACTIVE_PROFILE["input_size"]
YOLO_CONF                = ACTIVE_PROFILE["conf"]
STREAM_MAX_WIDTH         = ACTIVE_PROFILE["stream_width"]
JPEG_QUALITY             = ACTIVE_PROFILE["jpeg_quality"]
TRACKER_CONFIG           = "bytetrack.yaml"
TRACK_GRACE_SECONDS      = 0.4
TRACKING_ENABLED         = importlib.util.find_spec("lap") is not None

# Number of vehicles that represents 100 % congestion.
# Raise via TRAFFIC_DENSITY_SCALE env var for denser roads.
DENSITY_SCALE = max(1, int(os.getenv("TRAFFIC_DENSITY_SCALE", "20")))

# ---------------------------------------------------------------------------
# Global state
# ---------------------------------------------------------------------------

model: "YOLO | None" = None
is_world_model: bool = False

latest_frame: "bytes | None" = None
frame_lock = threading.Lock()

latest_stats: dict = {
    "vehicle_count": 0, "violations": 0, "accidents": 0, "density": 0.0,
    "vehicle_breakdown": {"bike": 0, "auto": 0, "car": 0, "bus": 0, "truck": 0},
    "tracking_enabled": TRACKING_ENABLED, "profile": PROFILE_NAME, "mode": "vision",
    "line_crossings": {"north_to_south": 0, "south_to_north": 0},
    "alerts": [],
    "quality": {"score": 0.0, "blur": 0.0, "brightness": 0.0},
}

class_history: deque = deque(maxlen=120)
stats_lock   = threading.Lock()
stop_event   = threading.Event()
track_prev_side: dict = {}

# Violation / accident detection state
track_history: dict        = {}   # tid -> list[(timestamp, cx, cy)]
violation_cooldowns: dict  = {}   # (tid, v_type) -> last_logged_time
acc_single_cooldowns: dict = {}   # tid -> last_logged_time
acc_pair_cooldowns: set    = set()
session_violations: int    = 0
session_accidents:  int    = 0
_HIST_MAXLEN   = 15
_VIOL_COOLDOWN = 12.0
_ACC_COOLDOWN  = 15.0

VIDEO_PATH = os.path.join(os.path.dirname(__file__), "traffic_video_highres.mp4")

# ---------------------------------------------------------------------------
# Violation / accident detection helpers
# ---------------------------------------------------------------------------

def compute_iou(b1: tuple, b2: tuple) -> float:
    ix1, iy1 = max(b1[0], b2[0]), max(b1[1], b2[1])
    ix2, iy2 = min(b1[2], b2[2]), min(b1[3], b2[3])
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    if inter == 0:
        return 0.0
    a1 = (b1[2] - b1[0]) * (b1[3] - b1[1])
    a2 = (b2[2] - b2[0]) * (b2[3] - b2[1])
    return inter / (a1 + a2 - inter + 1e-6)


def get_track_speed(tid: int, cx: int, cy: int, now: float) -> float:
    """Return pixels/second for a track, updating its centroid history."""
    hist = track_history.setdefault(tid, [])
    hist.append((now, cx, cy))
    if len(hist) > _HIST_MAXLEN:
        hist.pop(0)
    if len(hist) < 3:
        return 0.0
    t0, x0, y0 = hist[0]
    t1, x1, y1 = hist[-1]
    dt = t1 - t0
    if dt < 0.2:
        return 0.0
    return math.sqrt((x1 - x0) ** 2 + (y1 - y0) ** 2) / dt


def check_and_log_events(active_tracks: dict, now: float, density: float, db) -> None:
    """Detect violations and accidents; write new events to DB with per-track cooldowns."""
    global session_violations, session_accidents, acc_pair_cooldowns

    if not active_tracks:
        return

    speeds, centroids = {}, {}
    for tid, data in active_tracks.items():
        x1, y1, x2, y2 = data["bbox"]
        cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
        centroids[tid] = (cx, cy)
        speeds[tid] = get_track_speed(tid, cx, cy, now)

    avg_speed = sum(speeds.values()) / len(speeds) if speeds else 0.0
    new_violations, new_accidents = [], []

    # 1. Relative over-speed — vehicle moving >2.5× the average
    if avg_speed > 8:
        for tid, spd in speeds.items():
            if spd > avg_speed * 2.5:
                key = (tid, "Speeding")
                if now - violation_cooldowns.get(key, 0) > _VIOL_COOLDOWN:
                    d = active_tracks[tid]
                    new_violations.append({
                        "violation_type": "Speeding",
                        "vehicle_type":   d["type"].capitalize(),
                        "confidence":     d["conf"],
                    })
                    violation_cooldowns[key] = now

    # 2. Stationary vehicle in active traffic — potential accident
    if avg_speed > 6 and density > 0.3:
        for tid, spd in speeds.items():
            if len(track_history.get(tid, [])) >= _HIST_MAXLEN and spd < 1.5:
                if now - acc_single_cooldowns.get(tid, 0) > _ACC_COOLDOWN:
                    cx, cy = centroids[tid]
                    new_accidents.append({"location_x": cx, "location_y": cy, "severity": "Major"})
                    acc_single_cooldowns[tid] = now

    # 3. Bounding-box overlap — collision indicator
    track_list = list(active_tracks.items())
    for i in range(len(track_list)):
        for j in range(i + 1, len(track_list)):
            tid1, d1 = track_list[i]
            tid2, d2 = track_list[j]
            pair = frozenset({tid1, tid2})
            if pair in acc_pair_cooldowns:
                continue
            iou = compute_iou(d1["bbox"], d2["bbox"])
            if iou > 0.35:
                x1, y1, x2, y2 = d1["bbox"]
                new_accidents.append({
                    "location_x": (x1 + x2) // 2,
                    "location_y": (y1 + y2) // 2,
                    "severity":   "Major" if iou > 0.6 else "Minor",
                })
                acc_pair_cooldowns.add(pair)

    if len(acc_pair_cooldowns) > 300:
        acc_pair_cooldowns = set()

    if new_violations:
        try:
            from models import Violation
            for v in new_violations:
                db.add(Violation(**v, lane_id=0))
            db.commit()
            session_violations += len(new_violations)
        except Exception as e:
            db.rollback()
            print(f"[Vision] Violation DB error: {e}")

    if new_accidents:
        try:
            from models import AccidentEvent
            for a in new_accidents:
                db.add(AccidentEvent(**a, resolved=False))
            db.commit()
            session_accidents += len(new_accidents)
        except Exception as e:
            db.rollback()
            print(f"[Vision] Accident DB error: {e}")


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------

def start_engine() -> None:
    global model, is_world_model
    stop_event.clear()
    print("[Vision] Loading detection model…")
    model, is_world_model = load_detection_model()
    print("[Vision] Ready.")


def stop_engine() -> None:
    stop_event.set()


# ---------------------------------------------------------------------------
# Main processing loop (daemon thread)
# ---------------------------------------------------------------------------

def generate_stream() -> None:
    global latest_frame, latest_stats, track_prev_side

    if model is None:
        print("[Vision] Model not loaded — call start_engine() first.")
        return

    path = (
        VIDEO_PATH if os.path.exists(VIDEO_PATH)
        else os.path.join(os.path.dirname(__file__), "traffic_video.mp4")
    )
    print(f"[Vision] Opening source: {path}")

    cap = cv2.VideoCapture(path)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    if not cap.isOpened():
        print(f"[Vision] ERROR — could not open '{path}'")
        stop_event.set()
        return

    last_db_update      = time.time()
    frame_idx           = 0
    last_detections:  list = []
    last_vehicle_count  = 0
    last_vehicle_breakdown = {"bike": 0, "auto": 0, "car": 0, "bus": 0, "truck": 0}
    frame_interval      = 1.0 / TARGET_STREAM_FPS
    active_tracks: dict = {}
    line_crossings      = {"north_to_south": 0, "south_to_north": 0}
    tracking_enabled    = TRACKING_ENABLED
    coco_class_to_type  = {2: "car", 3: "bike", 5: "bus", 7: "truck"}

    if not tracking_enabled:
        print("[Vision] ByteTrack disabled (lap not found) — detection-only mode.")

    while not stop_event.is_set():
        loop_start = time.time()
        ret, frame = cap.read()
        if not ret:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            track_prev_side.clear()
            continue

        h, w = frame.shape[:2]
        scale      = YOLO_INPUT_SIZE / max(h, w)
        proc_frame = cv2.resize(frame, (0, 0), fx=scale, fy=scale)
        should_infer = (frame_idx % INFERENCE_EVERY_N_FRAMES) == 0

        current_vehicle_count = last_vehicle_count
        vehicle_breakdown     = dict(last_vehicle_breakdown)
        detections_to_draw    = last_detections

        if should_infer:
            try:
                if tracking_enabled:
                    results = model.track(
                        proc_frame, persist=True, tracker=TRACKER_CONFIG,
                        verbose=False, imgsz=YOLO_INPUT_SIZE, conf=YOLO_CONF, iou=0.6,
                    )
                else:
                    results = model(
                        proc_frame, verbose=False, imgsz=YOLO_INPUT_SIZE, conf=YOLO_CONF, iou=0.6,
                    )
            except Exception as e:
                if tracking_enabled:
                    print(f"[Vision] ByteTrack error, switching to detection-only: {e}")
                    tracking_enabled = False
                    active_tracks.clear()
                results = model(
                    proc_frame, verbose=False, imgsz=YOLO_INPUT_SIZE, conf=YOLO_CONF, iou=0.6,
                )

            now = time.time()
            detections_to_draw    = []
            current_vehicle_count = 0
            vehicle_breakdown     = {"bike": 0, "auto": 0, "car": 0, "bus": 0, "truck": 0}

            for result in results:
                for box in result.boxes:
                    cls  = int(box.cls[0])
                    conf = float(box.conf[0])

                    if is_world_model:
                        name = str(model.names.get(cls, "")).lower()
                        if any(k in name for k in ("motorcycle", "bike", "scooter", "bicycle")):
                            detected_type = "bike"
                        elif any(k in name for k in ("auto", "rickshaw", "tuk")):
                            detected_type = "auto"
                        elif "bus"   in name: detected_type = "bus"
                        elif "truck" in name: detected_type = "truck"
                        elif any(k in name for k in ("car", "van")): detected_type = "car"
                        else: continue
                    else:
                        detected_type = coco_class_to_type.get(cls)
                        if detected_type is None:
                            continue

                    x1, y1, x2, y2 = map(int, box.xyxy[0])
                    x1, x2 = int(x1 / scale), int(x2 / scale)
                    y1, y2 = int(y1 / scale), int(y2 / scale)
                    track_id = int(box.id[0]) if box.id is not None else None

                    if tracking_enabled and track_id is not None:
                        active_tracks[track_id] = {
                            "type": detected_type, "conf": conf,
                            "bbox": (x1, y1, x2, y2), "last_seen": now,
                        }
                    else:
                        current_vehicle_count += 1
                        vehicle_breakdown[detected_type] += 1
                        detections_to_draw.append((x1, y1, x2, y2, detected_type, conf, None))

            if tracking_enabled:
                stale = [tid for tid, d in active_tracks.items() if (now - d["last_seen"]) > TRACK_GRACE_SECONDS]
                for tid in stale:
                    del active_tracks[tid]

                crossing_line_y       = h // 2
                current_vehicle_count = len(active_tracks)
                vehicle_breakdown     = {"bike": 0, "auto": 0, "car": 0, "bus": 0, "truck": 0}
                detections_to_draw    = []

                for tid, data in active_tracks.items():
                    vehicle_breakdown[data["type"]] += 1
                    x1, y1, x2, y2 = data["bbox"]
                    detections_to_draw.append((x1, y1, x2, y2, data["type"], data["conf"], tid))
                    cy        = (y1 + y2) // 2
                    prev_side = track_prev_side.get(tid)
                    curr_side = "north" if cy < crossing_line_y else "south"
                    if prev_side and prev_side != curr_side:
                        key = "north_to_south" if prev_side == "north" else "south_to_north"
                        line_crossings[key] += 1
                    track_prev_side[tid] = curr_side

                for tid in [t for t in list(track_prev_side) if t not in active_tracks]:
                    del track_prev_side[tid]

            last_detections        = detections_to_draw
            last_vehicle_count     = current_vehicle_count
            last_vehicle_breakdown = dict(vehicle_breakdown)

        # Draw detections
        for x1, y1, x2, y2, dtype, conf, track_id in detections_to_draw:
            label = f"{dtype.upper()} {conf:.2f}"
            if track_id is not None:
                label = f"ID{track_id} {label}"
            color = (0, 255, 0) if conf > 0.5 else (0, 200, 255)
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            cv2.putText(frame, label, (x1, max(y1 - 8, 12)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1)

        # Compute quality metrics
        density    = min(current_vehicle_count / DENSITY_SCALE, 1.0)
        blur       = float(cv2.Laplacian(frame, cv2.CV_64F).var())
        brightness = float(np.mean(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)))

        quality_score = 100.0
        if blur < 60:        quality_score -= 35
        elif blur < 100:     quality_score -= 15
        if brightness < 45:  quality_score -= 20
        elif brightness > 215: quality_score -= 10
        quality_score = max(0.0, min(100.0, quality_score))

        alerts = []
        if density > 0.8:
            alerts.append({"type": "high_congestion",     "severity": "high",   "message": "High congestion detected"})
        elif density > 0.6:
            alerts.append({"type": "moderate_congestion", "severity": "medium", "message": "Congestion building up"})
        if quality_score < 50:
            alerts.append({"type": "poor_feed_quality",   "severity": "medium", "message": "Camera feed quality is low"})
        if vehicle_breakdown["auto"] > max(4, vehicle_breakdown["car"]):
            alerts.append({"type": "auto_surge",          "severity": "low",    "message": "Auto-rickshaw surge detected"})

        with stats_lock:
            latest_stats.update({
                "vehicle_count":     current_vehicle_count,
                "vehicle_breakdown": dict(vehicle_breakdown),
                "density":           density,
                "tracking_enabled":  tracking_enabled,
                "profile":           PROFILE_NAME,
                "line_crossings":    dict(line_crossings),
                "alerts":            alerts[:3],
                "quality":           {"score": round(quality_score, 2), "blur": round(blur, 2), "brightness": round(brightness, 2)},
                "violations":        session_violations,
                "accidents":         session_accidents,
            })
            class_history.append({
                "timestamp":         time.time(),
                "vehicle_breakdown": dict(vehicle_breakdown),
                "density":           round(density, 3),
            })

        # Periodic DB logging + violation/accident detection
        if time.time() - last_db_update > 3:
            db = SessionLocal()
            try:
                db.add(TrafficLog(lane_id=0, vehicle_count=current_vehicle_count, congestion_level=density))
                db.commit()
                if tracking_enabled and active_tracks:
                    check_and_log_events(active_tracks, time.time(), density, db)
            except Exception as e:
                db.rollback()
                print(f"[Vision] DB error: {e}")
            finally:
                db.close()
            last_db_update = time.time()

        # Encode and publish frame
        out_frame = frame
        fh, fw = frame.shape[:2]
        if fw > STREAM_MAX_WIDTH:
            out_h     = int((STREAM_MAX_WIDTH / fw) * fh)
            out_frame = cv2.resize(frame, (STREAM_MAX_WIDTH, out_h), interpolation=cv2.INTER_AREA)

        ok, buffer = cv2.imencode(".jpg", out_frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
        if ok:
            with frame_lock:
                latest_frame = buffer.tobytes()

        frame_idx += 1
        elapsed   = time.time() - loop_start
        sleep_for = max(0.0, frame_interval - elapsed)
        if sleep_for > 0:
            time.sleep(sleep_for)

    cap.release()
    print("[Vision] Stream loop exited.")


# ---------------------------------------------------------------------------
# Public API helpers
# ---------------------------------------------------------------------------

def get_latest_frame() -> "bytes | None":
    with frame_lock:
        return latest_frame


def get_latest_stats() -> dict:
    with stats_lock:
        return copy.deepcopy(latest_stats)


def get_class_history() -> list:
    with stats_lock:
        return list(class_history)
