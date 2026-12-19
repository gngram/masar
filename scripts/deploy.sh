#!/usr/bin/env bash
# Repeatable Ubuntu production deployment script for Masar.
# Expects /etc/masar/.env and systemd unit `masar.service`.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/masar}"
ENV_FILE="${ENV_FILE:-/etc/masar/.env}"
SERVICE_NAME="${SERVICE_NAME:-masar}"

cd "$APP_DIR"

if [[ -f "$ENV_FILE" ]]; then
    set -a
    # shellcheck disable=SC1090
    source "$ENV_FILE"
    set +a
fi

echo "=== 1. Pre-deploy Database Backup ==="
if [[ -f "${DATA_DIR:-$APP_DIR/data}/masar.db" ]]; then
    bash "$APP_DIR/scripts/backup_db.sh"
fi

echo "=== 2. Install/Update Python Dependencies ==="
"$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt"

echo "=== 3. Verify Production Configuration ==="
"$APP_DIR/.venv/bin/python" "$APP_DIR/manage.py" check --deploy --fail-level WARNING

echo "=== 4. Apply Database Migrations ==="
"$APP_DIR/.venv/bin/python" "$APP_DIR/manage.py" migrate --noinput

echo "=== 5. Restart Service & Verify Health ==="
sudo systemctl restart "$SERVICE_NAME"
sleep 2
curl -sf http://127.0.0.1:8080/healthz && echo ""
echo "[OK] Masar deployed and healthy."
