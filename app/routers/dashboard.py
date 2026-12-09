from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

STATIC_DIR = Path(__file__).resolve().parent.parent / "static" / "dashboard"

router = APIRouter()


@router.get("/dashboard", include_in_schema=False)
def dashboard():
    return FileResponse(STATIC_DIR / "index.html")


# Mounted on the app in main.py (routers cannot mount sub-apps).
assets = StaticFiles(directory=STATIC_DIR)
