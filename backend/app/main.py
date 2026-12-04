"""FireGuard 360 FastAPI application."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import building_routes, core_routes, emergency_routes, ops_routes
from app.core.config import get_settings
from app.database.migrate import run_migrations
from app.database.seed import run_seed
from app.database.session import SessionLocal
from app.ml.model_loader import load_models
from app.notifications.delivery_tracking import worker as delivery_worker
from app.services.realtime import hub
from app.services.settings_service import clear_cache, get_thresholds
from app.simulation.engine import engine

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
log = logging.getLogger("fireguard")


def bootstrap() -> None:
    """Migrate, seed, load models and the simulation state (idempotent)."""
    run_migrations()
    with SessionLocal() as db:
        run_seed(db)
        clear_cache()
        get_thresholds(db)
        load_models()
        engine.load(db)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await asyncio.to_thread(bootstrap)
    hub.bind_loop(asyncio.get_running_loop())
    if get_settings().simulation_enabled:
        engine.start_loop()
    if get_settings().notification_worker_enabled:
        delivery_worker.start()
    yield
    delivery_worker.stop()
    await engine.stop_loop()


settings = get_settings()
app = FastAPI(
    title="FireGuard 360 API",
    version="1.0.0",
    description=(
        "AI-powered smart fire safety management platform (hackathon prototype). "
        "All sensor data is SIMULATED; this is not a certified fire alarm or life-safety system."
    ),
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(core_routes.router)
app.include_router(ops_routes.router)
app.include_router(building_routes.router)
app.include_router(emergency_routes.router)


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    # `ctx` may hold the raised ValueError, which is not JSON serializable.
    errors = jsonable_encoder(exc.errors(), custom_encoder={Exception: str})
    return JSONResponse(status_code=422, content={"detail": "Validation error", "errors": errors})


@app.exception_handler(Exception)
async def unhandled_handler(_: Request, exc: Exception):
    log.exception("Unhandled error: %s", exc)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await hub.connect(ws)
    try:
        await ws.send_json(engine.snapshot_message())
        while True:
            msg = await ws.receive_text()  # client pings keep the connection alive
            if msg == "ping":
                await ws.send_text('{"type":"pong"}')
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        hub.disconnect(ws)


# ---------------------------------------------------------------- single-origin frontend
dist = Path(settings.frontend_dist)
if (dist / "index.html").exists():
    if (dist / "assets").exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str):
        if full_path.startswith(("api/", "ws", "docs", "openapi.json", "redoc")):
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        candidate = (dist / full_path).resolve()
        if full_path and candidate.is_file() and dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(dist / "index.html")
else:

    @app.get("/", include_in_schema=False)
    async def root():
        return {"name": "FireGuard 360 API", "docs": "/docs",
                "note": "Frontend build not found; run `npm run build` in frontend/ or use the Vite dev server."}
