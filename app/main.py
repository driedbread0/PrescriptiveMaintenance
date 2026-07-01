from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .database import MySqlStore
from .diagnostics import normalize_payload
from .mqtt_service import MqttIngestService
from .settings import ROOT_DIR, settings


store = MySqlStore(settings)
mqtt_service = MqttIngestService(settings, store)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.mqtt_enabled:
        mqtt_service.start()
    yield
    mqtt_service.stop()


app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True, "app": settings.app_name, "port": settings.port}


@app.get("/api/db/status")
def db_status() -> Any:
    try:
        return store.status()
    except Exception as exc:
        return JSONResponse(status_code=500, content={"connected": False, "error": str(exc)})


@app.get("/api/mqtt/status")
def mqtt_status() -> dict[str, Any]:
    return mqtt_service.status()


@app.post("/api/data")
async def ingest_http(request: Request) -> Any:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return JSONResponse(status_code=400, content={"ok": False, "error": "JSON body must be an object"})
        sample = normalize_payload(body, settings.default_device_uid)
        return store.ingest_sample(sample, source_ip=client_ip(request))
    except Exception as exc:
        return JSONResponse(status_code=500, content={"ok": False, "error": str(exc)})


@app.post("/api/mqtt/publish")
async def publish_mqtt(request: Request) -> Any:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return JSONResponse(status_code=400, content={"ok": False, "error": "JSON body must be an object"})
        device_uid = str(
            body.get("device_uid")
            or body.get("deviceUid")
            or body.get("device_id")
            or body.get("deviceId")
            or body.get("mac")
            or settings.default_device_uid
        )
        topic = settings.mqtt_publish_topic_template.format(device_uid=device_uid)
        ok = mqtt_service.publish(topic, body)
        status = 200 if ok else 503
        return JSONResponse(status_code=status, content={"ok": ok, "topic": topic, "mqtt": mqtt_service.status()})
    except Exception as exc:
        return JSONResponse(status_code=500, content={"ok": False, "error": str(exc)})


@app.get("/api/db/devices")
def get_devices() -> Any:
    return handle_store_call(store.get_devices)


@app.get("/api/db/sensor-data")
def get_sensor_data(
    limit: int = Query(default=100, ge=1, le=1000),
    device_uid: str | None = None,
    deviceUid: str | None = None,
) -> Any:
    return handle_store_call(store.get_sensor_data, limit=limit, device_uid=device_uid or deviceUid)


@app.get("/api/db/diagnostics")
def get_diagnostics(
    limit: int = Query(default=100, ge=1, le=1000),
    device_uid: str | None = None,
    deviceUid: str | None = None,
) -> Any:
    return handle_store_call(store.get_diagnostics, limit=limit, device_uid=device_uid or deviceUid)


@app.get("/api/db/fft")
def get_fft(
    limit: int = Query(default=100, ge=1, le=1000),
    device_uid: str | None = None,
    deviceUid: str | None = None,
) -> Any:
    return handle_store_call(store.get_fft, limit=limit, device_uid=device_uid or deviceUid)


@app.get("/api/db/alerts")
def get_alerts(
    limit: int = Query(default=100, ge=1, le=1000),
    device_uid: str | None = None,
    deviceUid: str | None = None,
) -> Any:
    return handle_store_call(store.get_alerts, limit=limit, device_uid=device_uid or deviceUid)


@app.get("/api/latest")
def get_latest(device_uid: str = Query(default=settings.default_device_uid)) -> Any:
    return handle_store_call(store.get_latest, device_uid)


@app.get("/api/history")
def get_history(
    device_uid: str = Query(default=settings.default_device_uid),
    limit: int = Query(default=256, ge=1, le=1000),
) -> Any:
    return handle_store_call(store.get_history, device_uid, limit=limit)


def client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


def handle_store_call(func: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return func(*args, **kwargs)
    except Exception as exc:
        return JSONResponse(status_code=500, content={"error": str(exc)})


frontend_dist = Path(ROOT_DIR / "frontend" / "dist")
if frontend_dist.exists():
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
