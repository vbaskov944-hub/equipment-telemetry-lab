"""Persist and query a synthetic bench fleet with explicit anomaly thresholds."""

import math
import os
import random
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

ROOT = Path(__file__).resolve().parents[1]
DEVICES = {
    "pump-01": ("Circulation pump", 50, 24.0, 115),
    "fan-02": ("Exhaust fan", 36, 24.1, 74),
    "belt-03": ("Transfer conveyor", 42, 23.9, 155),
}
LIMITS = {"temperature_c": (15, 70), "voltage_v": (21, 27), "power_w": (20, 230)}
MAX_POINTS = 600


class Reading(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: Literal["pump-01", "fan-02", "belt-03"]
    recorded_at: AwareDatetime
    temperature_c: Annotated[
        float, Field(strict=True, ge=-50, le=200, allow_inf_nan=False)
    ]
    voltage_v: Annotated[float, Field(strict=True, ge=0, le=120, allow_inf_nan=False)]
    power_w: Annotated[float, Field(strict=True, ge=0, le=5000, allow_inf_nan=False)]

    @field_validator("recorded_at", mode="before")
    @classmethod
    def require_date_string(cls, value):
        if not isinstance(value, str) or "T" not in value:
            raise ValueError("Use an ISO 8601 timestamp with an explicit timezone.")
        return value

    @field_validator("recorded_at")
    @classmethod
    def normalize_date(cls, value):
        try:
            return value.astimezone(timezone.utc)
        except OverflowError as error:
            raise ValueError("Timestamp is outside the UTC date range.") from error


class Generation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: Literal["pump-01", "fan-02", "belt-03"]
    points: Annotated[int, Field(strict=True, ge=1, le=120)] = 18
    seed: Annotated[int, Field(strict=True, ge=0, le=99999)] = 42


@contextmanager
def database():
    path = Path(os.getenv("TELEMETRY_DB", "data/telemetry.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def timestamp(value):
    return value.isoformat(timespec="microseconds")


def classify(row):
    return [key for key, (low, high) in LIMITS.items() if not low <= row[key] <= high]


def display(row):
    if row is None:
        return None
    data = dict(row)
    data["anomalies"] = classify(row)
    return data


def values(reading):
    return (
        reading.device_id,
        timestamp(reading.recorded_at),
        reading.temperature_c,
        reading.voltage_v,
        reading.power_w,
    )


def simulate(device_id, count, seed, end):
    rng = random.Random(seed)
    _, temperature, voltage, power = DEVICES[device_id]
    for index in range(count):
        wave = math.sin(index / 6)
        yield (
            device_id,
            timestamp(end - timedelta(minutes=5 * (count - index - 1))),
            round(
                temperature
                + 3 * wave
                + rng.uniform(-0.9, 0.9)
                + (33 if index % 19 == 11 else 0),
                2,
            ),
            round(
                voltage
                + 0.4 * wave
                + rng.uniform(-0.2, 0.2)
                - (4 if index % 23 == 15 else 0),
                2,
            ),
            round(
                power
                + 12 * wave
                + rng.uniform(-4, 4)
                + (160 if index % 31 == 24 else 0),
                2,
            ),
        )


@asynccontextmanager
async def lifespan(_):
    with database() as connection:
        connection.execute("""CREATE TABLE IF NOT EXISTS readings (
            device_id TEXT, recorded_at TEXT, temperature_c REAL NOT NULL,
            voltage_v REAL NOT NULL, power_w REAL NOT NULL,
            PRIMARY KEY (device_id, recorded_at)
        )""")
        if connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0] == 0:
            end = datetime.now(timezone.utc).replace(second=0, microsecond=0)
            for index, device_id in enumerate(DEVICES):
                connection.executemany(
                    "INSERT OR IGNORE INTO readings VALUES (?, ?, ?, ?, ?)",
                    simulate(device_id, 145, 41 + index, end),
                )
    yield


app = FastAPI(title="Equipment Telemetry Lab", version="1.0.0", lifespan=lifespan)
app.mount("/assets", StaticFiles(directory=ROOT / "app" / "static"), name="assets")


@app.exception_handler(RequestValidationError)
async def request_error(_, error):
    detail = [
        {key: issue[key] for key in ("loc", "msg", "type")} for issue in error.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": detail})


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(ROOT / "app" / "static" / "index.html")


@app.get("/api/devices")
def devices():
    return {
        "devices": [{"id": key, "name": item[0]} for key, item in DEVICES.items()],
        "limits": LIMITS,
    }


@app.get("/api/readings")
def readings(
    device_id: Literal["pump-01", "fan-02", "belt-03"],
    hours: Annotated[int, Query(ge=1, le=168)] = 6,
):
    cutoff = timestamp(datetime.now(timezone.utc) - timedelta(hours=hours))
    with database() as connection:
        rows = connection.execute(
            "SELECT * FROM readings WHERE device_id = ? AND recorded_at >= ? "
            "ORDER BY recorded_at DESC LIMIT ?",
            (device_id, cutoff, MAX_POINTS + 1),
        ).fetchall()
    points = [display(row) for row in reversed(rows[:MAX_POINTS])]
    return {
        "latest": points[-1] if points else None,
        "points": points,
        "events": [row for row in reversed(points) if row["anomalies"]],
        "truncated": len(rows) > MAX_POINTS,
    }


@app.post("/api/readings", status_code=201)
def ingest(reading: Reading):
    if reading.recorded_at > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise HTTPException(422, "Timestamp may be at most five minutes in the future.")
    payload = values(reading)
    try:
        with database() as connection:
            connection.execute("INSERT INTO readings VALUES (?, ?, ?, ?, ?)", payload)
    except sqlite3.IntegrityError as error:
        raise HTTPException(
            409, "A reading already exists for this device and timestamp."
        ) from error
    return display(
        dict(zip(("device_id", "recorded_at", *LIMITS), payload, strict=True))
    )


@app.post("/api/simulation")
def generate(request: Generation):
    # Microsecond offsets prevent the new batch from replacing baseline readings.
    end = datetime.now(timezone.utc)
    with database() as connection:
        cursor = connection.executemany(
            "INSERT OR IGNORE INTO readings VALUES (?, ?, ?, ?, ?)",
            simulate(request.device_id, request.points, request.seed, end),
        )
    return {"inserted": cursor.rowcount, "device_id": request.device_id}
