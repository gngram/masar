#!/usr/bin/env bash
# Masar CI / Quality Gate verification script
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${ROOT_DIR}/.venv/bin/python"
RUFF="${ROOT_DIR}/.venv/bin/ruff"

if [[ ! -x "$PY" ]]; then
    PY="$(command -v python3)"
fi

cd "$ROOT_DIR"

echo "=== 1. Django System & Migration Checks ==="
"$PY" manage.py check
"$PY" manage.py makemigrations --check --dry-run

echo "=== 2. Django Production Deploy Check ==="
DEBUG=False \
SECRET_KEY="$( "$PY" -c 'import secrets; print(secrets.token_urlsafe(64))' )" \
ALLOWED_HOSTS="masar.internal,localhost" \
AUTH_BYPASS_ENABLED=false \
"$PY" manage.py check --deploy --fail-level WARNING

echo "=== 3. Static Analysis (Ruff critical checks) ==="
if [[ -x "$RUFF" ]]; then
    "$RUFF" check --select F821,E9 .
else
    echo "[skip] ruff not installed"
fi

echo "=== 4. Frontend JS Syntax Check ==="
if command -v node >/dev/null 2>&1; then
    for js_file in web/js/*.js; do
        node --check "$js_file"
    done
    echo "All web/js/*.js files parsed cleanly with Node."
else
    "$PY" -c "
import glob, re, sys
errors = []
for path in sorted(glob.glob('web/js/*.js')):
    with open(path, encoding='utf-8') as f:
        text = f.read()
    if text.count('{') != text.count('}'):
        errors.append(f'{path}: mismatched braces')
if errors:
    print('\n'.join(errors))
    sys.exit(1)
print('Basic JS brace balance check passed (install node for full syntax check).')
"
fi

echo "=== 5. Django Unit & Integration Test Suite ==="
"$PY" manage.py test --verbosity 1

echo "=== 6. End-to-End Verification Script ==="
"$PY" scripts/verify_system.py

echo "=================================================="
echo " ALL MASAR CI CHECKS PASSED"
echo "=================================================="
