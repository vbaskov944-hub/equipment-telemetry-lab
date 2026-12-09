# Equipment Telemetry Lab

## Overview

Explore the readings of a fictional industrial bench fleet. The dashboard compares temperature, voltage, and power draw with documented thresholds and shows anomalous readings in their time window.

## Features

- Generate bounded synthetic batches with reproducible values for a given seed.
- Ingest and validate timestamped readings through a REST API.
- Store and query readings in SQLite. Retain the newest event by event time when readings arrive out of order.
- Inspect Chart.js trends and high/low thresholds interactively.
- Filter by equipment and time window. Review the latest status and threshold event history.
- Switch between light and dark themes.

## Screenshots

![Industrial equipment dashboard with metric cards, temperature trend, and anomaly history](docs/screenshot.jpg)

## Technology Stack

Python 3.12, FastAPI, Pydantic, SQLite, HTML, CSS, vanilla JavaScript, Chart.js, pytest, Ruff, Docker Compose, and GitHub Actions.

## Architecture

FastAPI serves the dashboard and API from one origin. Pydantic validates new measurements and timezones before SQLite writes. A composite primary key prevents duplicate timestamps for the same device. The database stores UTC timestamps at fixed precision so range queries and ordering are consistent. The query compares measurements with simple thresholds and returns chart points, the newest event by event time, and threshold events. Chart.js is vendored so the dashboard works without an external CDN.

Initial data is generated once on an empty database. The Docker volume persists readings across restarts. The demo has no authentication and binds to loopback in Compose. It has no automated retention or production monitoring and serves at most 600 readings per query.

## Getting Started

From the repository root:

```sh
docker compose up --build
```

Open [localhost:8102](http://127.0.0.1:8102). Pick a device and time window, or generate a batch. To override the published port, set `APP_PORT` in a local `.env` file.

For a native run with Python 3.12:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
TELEMETRY_DB=./data/telemetry.db python -m uvicorn app.main:app --port 8102
```

## API Documentation

Open [Swagger UI](http://127.0.0.1:8102/docs). The OpenAPI document is at `/openapi.json`.

| Request | Response |
| --- | --- |
| `GET /api/devices` | Device identifiers, names, and metric thresholds |
| `GET /api/readings?device_id=pump-01&hours=6` | Ascending points, newest reading, descending anomaly events, and truncation flag |
| `POST /api/readings` | HTTP 201 and the normalized reading with anomalies, 409 for a duplicate, or 422 for invalid input |
| `POST /api/simulation` | Number of inserted synthetic readings and the device identifier |

```sh
curl -fsS -H 'Content-Type: application/json' --data @data/sample-reading.json \
  http://127.0.0.1:8102/api/readings
curl -fsS -H 'Content-Type: application/json' \
  --data '{"device_id":"pump-01","points":18,"seed":42}' http://127.0.0.1:8102/api/simulation
curl -fsS 'http://127.0.0.1:8102/api/readings?device_id=pump-01&hours=6'
```

The sample file has a fixed timestamp for repeatable API validation. It will fall outside current dashboard windows. Use the simulation endpoint for recent data.

```json
{
  "device_id": "pump-01",
  "recorded_at": "2025-01-15T10:00:00.000000+00:00",
  "temperature_c": 72.2,
  "voltage_v": 24.1,
  "power_w": 124.5,
  "anomalies": ["temperature_c"]
}
```

| Metric | Accepted input | Normal range (inclusive) |
| --- | --- | --- |
| Temperature | −50 to 200 °C | 15 to 70 °C |
| Voltage | 0 to 120 V | 21 to 27 V |
| Power draw | 0 to 5,000 W | 20 to 230 W |

A timezone is mandatory. Readings more than five minutes in the future are rejected. Simulations take 1–120 points and place them at five-minute intervals. The time filter accepts 1–168 hours.

## Testing

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m ruff check app tests
python -m ruff format --check app tests
```

The test suite checks startup, persistence, invalid values, duplicate timestamps, out-of-order ingestion, generation, and time filtering. CI also builds the Compose image and verifies readings over HTTP.

## Project Structure

| Location | Contents |
| --- | --- |
| `app/main.py` | API, SQLite storage, simulation, and threshold rules |
| `app/static/` | Dashboard and vendored Chart.js |
| `data/sample-reading.json` | Example API payload |
| `tests/` | API and persistence tests |
| `docs/` | Screenshot from the running app |

## Synthetic Data Disclaimer

All telemetry data is synthetic and was generated for this demo. It was not collected from onboard systems. This independent project demonstrates software engineering skills using fictional equipment and thresholds.

## License

[MIT](LICENSE). The vendored Chart.js distribution retains its [MIT notice](app/static/chart.LICENSE.md).
