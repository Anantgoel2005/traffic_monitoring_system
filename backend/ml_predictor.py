import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import StandardScaler
from datetime import datetime
import threading

RISK_LABELS = {0: "Low", 1: "Medium", 2: "High"}


class RiskPredictor:
    """Random-Forest risk predictor that trains on real DB traffic logs
    and falls back to a synthetic baseline when not enough data exists."""

    def __init__(self):
        self._lock = threading.Lock()
        self.trained_on_real_data = False
        self._build_baseline()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _build_baseline(self):
        """Synthetic baseline — used until ≥30 real DB records exist."""
        X = np.array([
            [2,  0.05, 0.00],
            [6,  0.30, 0.05],
            [8,  0.70, 0.15],
            [9,  0.85, 0.30],
            [12, 0.50, 0.10],
            [14, 0.40, 0.05],
            [17, 0.80, 0.25],
            [18, 0.95, 0.40],
            [20, 0.60, 0.20],
            [22, 0.30, 0.30],
            [23, 0.20, 0.35],
            [0,  0.10, 0.00],
        ])
        y = np.array([0, 0, 1, 2, 0, 0, 2, 2, 1, 1, 1, 0])
        scaler = StandardScaler()
        model = RandomForestClassifier(
            n_estimators=50, random_state=42, class_weight="balanced"
        )
        model.fit(scaler.fit_transform(X), y)
        self.model = model
        self.scaler = scaler
        self.classes_ = model.classes_

    def _label_from_density(self, density: float) -> int:
        if density < 0.4:
            return 0
        if density < 0.7:
            return 1
        return 2

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def train_from_db(self, db_session) -> bool:
        """Retrain on real TrafficLog rows.  Returns True if successful."""
        from models import TrafficLog  # local import to avoid circular dep

        try:
            logs = (
                db_session.query(TrafficLog)
                .order_by(TrafficLog.id.desc())
                .limit(3000)
                .all()
            )
            if len(logs) < 30:
                print(f"ML predictor: only {len(logs)} records — keeping baseline model.")
                return False

            X, y = [], []
            for log in logs:
                hour = log.timestamp.hour if log.timestamp else 12
                density = float(log.congestion_level or 0.0)
                vrate = 0.2 if (log.vehicle_count or 0) > 10 else 0.0
                X.append([hour, density, vrate])
                y.append(self._label_from_density(density))

            X = np.array(X)
            y = np.array(y)

            if len(np.unique(y)) < 2:
                print("ML predictor: training data has fewer than 2 risk classes — skipping.")
                return False

            new_scaler = StandardScaler()
            new_model = RandomForestClassifier(
                n_estimators=100, random_state=42, class_weight="balanced"
            )
            new_model.fit(new_scaler.fit_transform(X), y)

            with self._lock:
                self.model = new_model
                self.scaler = new_scaler
                self.classes_ = new_model.classes_
                self.trained_on_real_data = True

            print(f"ML predictor: retrained on {len(logs)} real traffic records.")
            return True

        except Exception as exc:
            print(f"ML predictor: training error — {exc}")
            return False

    def predict_risk(self, density: float, violation_rate: float) -> dict:
        hour = datetime.now().hour
        features = np.array([[hour, density, violation_rate]])

        with self._lock:
            scaled = self.scaler.transform(features)
            prediction = int(self.model.predict(scaled)[0])
            raw_prob = self.model.predict_proba(scaled)[0]
            classes = self.classes_

        # Map probabilities to a fixed 3-class array (model may see fewer classes)
        prob = np.zeros(3)
        for idx, cls in enumerate(classes):
            prob[cls] = raw_prob[idx]

        score = round(min(100.0, float(prob[2] * 100 + prob[1] * 50)), 2)

        return {
            "score": score,
            "level": RISK_LABELS[prediction],
            "trained_on_real_data": self.trained_on_real_data,
            "factors": {
                "density": density,
                "violation_rate": violation_rate,
                "hour": hour,
            },
        }


# Module-level singleton
predictor = RiskPredictor()


def get_risk_assessment(density: float, violation_rate: float) -> dict:
    return predictor.predict_risk(density, violation_rate)


def retrain_predictor(db_session) -> bool:
    """Retrain the singleton predictor. Safe to call from any thread."""
    return predictor.train_from_db(db_session)
