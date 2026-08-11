import os

os.environ["TRAFFIC_DEMO_MODE"] = "true"
os.environ["TRAFFIC_DATABASE_URL"] = "sqlite://"

from fastapi.testclient import TestClient

from main import app


def test_health_and_live_stats_in_demo_mode():
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "healthy", "mode": "demo"}

        response = client.get("/api/stats/live")
        assert response.status_code == 200
        assert response.json()["stats"]["mode"] == "demo"


def test_demo_video_feed_is_svg():
    with TestClient(app) as client:
        response = client.get("/video_feed")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("image/svg+xml")
        assert b"SAFE DEMO FEED" in response.content
