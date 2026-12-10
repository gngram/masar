#!/usr/bin/env bash
# Online SQLite backup script with WAL-safe `.backup`, integrity check, and retention.
# Usage: scripts/backup_db.sh [BACKUP_DIR] [RETENTION_DAYS]
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA_DIR="${DATA_DIR:-$ROOT_DIR/data}"
DB_FILE="${DATA_DIR}/masar.db"
BACKUP_DIR="${1:-${BACKUP_DIR:-$DATA_DIR/backups}}"
RETENTION_DAYS="${2:-30}"

if [[ ! -f "$DB_FILE" ]]; then
    echo "[ERROR] Database file not found: $DB_FILE" >&2
    exit 1
fi

mkdir -p "$BACKUP_DIR"
STAMP="$(date -u +%Y%m%d_%H%M%SZ)"
TARGET="${BACKUP_DIR}/masar_${STAMP}.db"

echo "[*] Creating online SQLite backup: $DB_FILE -> $TARGET"
sqlite3 "$DB_FILE" ".timeout 20000" ".backup '$TARGET'"

echo "[*] Verifying backup integrity..."
INTEGRITY="$(sqlite3 "$TARGET" "PRAGMA integrity_check;")"
if [[ "$INTEGRITY" != "ok" ]]; then
    echo "[ERROR] Backup integrity check failed: $INTEGRITY" >&2
    rm -f "$TARGET"
    exit 1
fi

chmod 600 "$TARGET"
echo "[OK] Backup verified: $TARGET ($(du -h "$TARGET" | cut -f1))"

if [[ "$RETENTION_DAYS" -gt 0 ]]; then
    find "$BACKUP_DIR" -name 'masar_*.db' -type f -mtime +"$RETENTION_DAYS" -delete
    echo "[OK] Pruned backups older than ${RETENTION_DAYS} days."
fi
