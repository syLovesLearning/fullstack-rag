#!/usr/bin/env bash
set -euo pipefail

ZIP_PATH="${1:-/tmp/fullstack-rag-prod.zip}"
TARGET="/opt/fullstack-rag-prod"
TMP_DIR="/tmp/rag_unpack"

if [ ! -f "$ZIP_PATH" ]; then
  echo "[error] 未找到安装包: $ZIP_PATH"
  exit 1
fi

rm -rf "$TMP_DIR"
unzip -oq "$ZIP_PATH" -d "$TMP_DIR"
SRC="$TMP_DIR/fullstack-rag-prod"

mkdir -p "$TARGET/backend" "$TARGET/frontend"
rm -rf "$TARGET/frontend/dist"
cp -r "$SRC/frontend/dist" "$TARGET/frontend/dist"

for item in src scripts pyproject.toml .env.example; do
  if [ -e "$SRC/backend/$item" ]; then
    rm -rf "$TARGET/backend/$item"
    cp -r "$SRC/backend/$item" "$TARGET/backend/$item"
  fi
done
cp "$SRC/start_prod.py" "$TARGET/start_prod.py"
[ -f "$SRC/nginx.location.conf" ] && cp "$SRC/nginx.location.conf" "$TARGET/nginx.location.conf"
[ -f "$SRC/backend/.env" ] && cp "$SRC/backend/.env" "$TARGET/backend/.env"

VPY="$TARGET/backend/.venv/bin/python"
if [ ! -x "$VPY" ]; then
  python3 -m venv "$TARGET/backend/.venv"
  "$VPY" -m pip install -e "$TARGET/backend"
fi

cd "$TARGET/backend"
PYTHONPATH="$TARGET/backend" "$VPY" "$TARGET/backend/src/infra/migrate.py"

if [ -f /etc/systemd/system/fullstack-rag.service ]; then
  systemctl restart fullstack-rag
fi
nginx -t && systemctl reload nginx || true
rm -rf "$TMP_DIR" "$ZIP_PATH"
echo "[deploy] fullstack-rag 发布完成"
