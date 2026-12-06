"""Main FastAPI application entry point for PictureSelectionTool."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend import config
from backend.database import init_db
from backend.routers import groups, preferences, sync, trips


@asynccontextmanager
async def lifespan(_app: FastAPI):
    config.ensure_directories()
    config.get_or_create_sync_token()
    init_db()
    yield


app = FastAPI(
    title="FramePick — Photo Selection & iPhone-to-Mac Sync",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(trips.router)
app.include_router(groups.router)
app.include_router(sync.router)
app.include_router(preferences.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "app": "FramePick"}


# Serve built React frontend in production/standalone mode
@app.get("/{full_path:path}")
def serve_spa(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API endpoint not found")
    dist_dir = config.FRONTEND_DIST_DIR
    if not dist_dir.exists():
        raise HTTPException(status_code=404, detail="Frontend not built yet. Run ./start.sh or npm run build in frontend/.")
    candidate = (dist_dir / full_path).resolve()
    if full_path and str(candidate).startswith(str(dist_dir.resolve())) and candidate.exists() and candidate.is_file():
        return FileResponse(candidate)
    index_html = dist_dir / "index.html"
    if index_html.exists():
        return FileResponse(index_html)
    raise HTTPException(status_code=404, detail="Frontend index.html missing")
