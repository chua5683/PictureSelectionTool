"""Configuration and directory paths for PictureSelectionTool."""

from __future__ import annotations

import os
import secrets
import socket
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("PST_DATA_DIR", BASE_DIR / "data")).resolve()

INBOX_DIR = DATA_DIR / "inbox"
CURATED_DIR = DATA_DIR / "curated"
ARCHIVE_DIR = DATA_DIR / "archive"
THUMBS_DIR = DATA_DIR / "thumbnails"
DB_PATH = DATA_DIR / "library.db"
TOKEN_FILE = DATA_DIR / ".sync_token"
FRONTEND_DIST_DIR = BASE_DIR / "frontend" / "dist"

SUPPORTED_IMAGE_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".heic",
    ".heif",
    ".tif",
    ".tiff",
    ".bmp",
}

DEFAULT_PORT = int(os.environ.get("PST_PORT", "8765"))


def ensure_directories() -> None:
    """Create required application storage directories if they don't exist."""
    for directory in (DATA_DIR, INBOX_DIR, CURATED_DIR, ARCHIVE_DIR, THUMBS_DIR):
        directory.mkdir(parents=True, exist_ok=True)


def get_or_create_sync_token() -> str:
    """Return a persistent local Wi-Fi pairing token for iPhone sync."""
    ensure_directories()
    if TOKEN_FILE.exists():
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if token:
            return token
    token = secrets.token_urlsafe(12)
    TOKEN_FILE.write_text(token, encoding="utf-8")
    return token


def get_local_ip() -> str:
    """Best-effort detection of this Mac's LAN IPv4 address for iPhone QR pairing."""
    import subprocess

    for iface in ("en0", "en1"):
        try:
            proc = subprocess.run(
                ["ipconfig", "getifaddr", iface],
                capture_output=True,
                text=True,
                timeout=2,
            )
            ip = proc.stdout.strip()
            if ip and not ip.startswith("127."):
                return ip
        except Exception:
            pass

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    try:
        hostname_ip = socket.gethostbyname(socket.gethostname())
        if hostname_ip:
            return hostname_ip
    except OSError:
        pass
    return "127.0.0.1"
