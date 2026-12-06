#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${PST_PORT:-8765}"

cd "$ROOT_DIR"

# Build frontend if dist doesn't exist yet
if [ ! -f "$ROOT_DIR/frontend/dist/index.html" ]; then
  echo "Building frontend bundle..."
  npm --prefix "$ROOT_DIR/frontend" install --no-audit --no-fund
  npm --prefix "$ROOT_DIR/frontend" run build
fi

LOCAL_IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo '127.0.0.1')"

echo ""
echo "=========================================================="
echo "  FramePick — Smart Photo Selection & iPhone-to-Mac Sync  "
echo "=========================================================="
echo "  Mac URL:    http://127.0.0.1:${PORT}"
echo "  iPhone URL: http://${LOCAL_IP}:${PORT}  (or scan QR in Sync Hub)"
echo "=========================================================="
echo ""

exec uv run uvicorn backend.main:app --host 0.0.0.0 --port "$PORT"
