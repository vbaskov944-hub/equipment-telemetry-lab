from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEMETRY_DB", str(tmp_path / "readings.db"))
    with TestClient(app) as session:
        yield session


def sample(**changes):
    result = {
        "device_id": "pump-01",
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "temperature_c": 82,
        "voltage_v": 24,
        "power_w": 130,
    }
    return result | changes


def read(client, device_id="pump-01", hours=6):
    return client.get(
        "/api/readings", params={"device_id": device_id, "hours": hours}
    ).json()


def test_startup_seed_and_window(client):
    assert len(client.get("/api/devices").json()["devices"]) == 3
    six = read(client)
    one = read(client, hours=1)
    assert 0 < len(one["points"]) < len(six["points"])
    assert six["events"]
    assert all(point["device_id"] == "pump-01" for point in six["points"])
    assert six["latest"] == six["points"][-1]
    assert client.get("/").status_code == 200
    assert client.get("/assets/chart.umd.js").status_code == 200


def test_ingestion_anomaly_and_duplicate(client):
    payload = sample(voltage_v=15, power_w=240)
    first = client.post("/api/readings", json=payload)
    assert first.status_code == 201
    assert first.json()["anomalies"] == ["temperature_c", "voltage_v", "power_w"]
    same_instant = datetime.fromisoformat(payload["recorded_at"]).astimezone(
        timezone(timedelta(hours=3))
    )
    assert (
        client.post(
            "/api/readings", json=payload | {"recorded_at": same_instant.isoformat()}
        ).status_code
        == 409
    )
    assert read(client)["latest"] == first.json()


def test_out_of_order_readings_and_restart(client):
    payload = sample()
    newest = client.post("/api/readings", json=payload).json()
    past = (datetime.now(timezone.utc) - timedelta(minutes=3)).isoformat()
    assert (
        client.post(
            "/api/readings", json=sample(recorded_at=past, temperature_c=40)
        ).status_code
        == 201
    )
    assert read(client)["latest"] == newest
    with TestClient(app) as restarted:
        assert read(restarted)["latest"] == newest


@pytest.mark.parametrize(
    "changes",
    [
        {"device_id": "unknown"},
        {"temperature_c": 201},
        {"voltage_v": "12.5"},
        {"power_w": -1},
        {"recorded_at": "2025-01-15T10:00:00"},
        {"recorded_at": 1660000000},
    ],
)
def test_invalid_readings(client, changes):
    assert client.post("/api/readings", json=sample(**changes)).status_code == 422


def test_future_and_invalid_filters(client):
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    assert (
        client.post("/api/readings", json=sample(recorded_at=future)).status_code == 422
    )
    assert client.get("/api/readings?device_id=pump-01&hours=0").status_code == 422
    assert client.get("/api/readings?device_id=unknown").status_code == 422


def test_generation_isolated_and_bounded(client):
    before_pump = len(read(client)["points"])
    before_fan = len(read(client, "fan-02")["points"])
    generated = client.post(
        "/api/simulation", json={"device_id": "fan-02", "seed": 12, "points": 18}
    )
    assert generated.json() == {"inserted": 18, "device_id": "fan-02"}
    assert len(read(client, "fan-02")["points"]) == before_fan + 18
    assert len(read(client)["points"]) == before_pump
    assert (
        client.post(
            "/api/simulation", json={"device_id": "fan-02", "points": 121}
        ).status_code
        == 422
    )


def test_non_finite_metric_returns_a_json_validation_error(client):
    import json

    response = client.post(
        "/api/readings",
        content=json.dumps(sample(voltage_v=float("nan"))),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "voltage_v"]
