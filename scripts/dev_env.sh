#!/usr/bin/env bash
# Ubuntu / Linux developer shell helper mirroring shell.nix convenience commands.
# Usage: source scripts/dev_env.sh

if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    echo "Please source this script instead of executing it:"
    echo "  source scripts/dev_env.sh"
    exit 1
fi

MASAR_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

clear
echo "Welcome to Masar development environment!"
if [[ ! -d "$MASAR_ROOT/.venv" ]]; then
    echo "[!] Virtual environment not found at $MASAR_ROOT/.venv"
    echo "    Creating it..."
    python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
fi

# shellcheck disable=SC1091
source "$MASAR_ROOT/.venv/bin/activate"
export PYTHONPATH="$MASAR_ROOT${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1

# Load optional .env file if present
if [[ -f "$MASAR_ROOT/.env" ]]; then
    set -a
    # shellcheck disable=SC1091
    source "$MASAR_ROOT/.env"
    set +a
fi

run() { python "$MASAR_ROOT/manage.py" runserver 0.0.0.0:8080 "$@"; }
run-server() { python "$MASAR_ROOT/manage.py" runserver 0.0.0.0:8080 "$@"; }
migrate() { python "$MASAR_ROOT/manage.py" migrate "$@"; }
makemigrations() { python "$MASAR_ROOT/manage.py" makemigrations "$@"; }
masar-test() { python "$MASAR_ROOT/manage.py" test "$@"; }
django-shell() { python "$MASAR_ROOT/manage.py" shell "$@"; }
db-browse() {
    local db_file="${DATA_DIR:-$MASAR_ROOT/data}/masar.db"
    sqlite3 "$db_file" "$@"
}

echo "=================================================="
echo "             MASAR UBUNTU DEV SHELL"
echo "  Virtual Environment: .venv ($(python --version))"
echo "  Commands: run | migrate | makemigrations |"
echo "            masar-test | django-shell | db-browse"
echo "=================================================="
