import threading
import time

import demo_engine


def test_demo_engine_produces_deterministic_telemetry():
    demo_engine.start_engine()
    worker = threading.Thread(target=demo_engine.generate_stream)
    worker.start()
    time.sleep(0.9)
    demo_engine.stop_engine()
    worker.join(timeout=2)

    stats = demo_engine.get_latest_stats()
    assert stats["mode"] == "demo"
    assert stats["vehicle_count"] == sum(stats["vehicle_breakdown"].values())
    assert 0 <= stats["density"] <= 1
    assert demo_engine.get_class_history()


def test_demo_feed_is_self_contained_svg():
    svg = demo_engine.get_demo_svg()
    assert svg.startswith("<svg")
    assert "SAFE DEMO FEED" in svg
    assert "<animate" in svg
