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

echo "=== 4. Frontend ES6 Module & HTML Check ==="
if command -v node >/dev/null 2>&1; then
    while IFS= read -r js_file; do
        node --check "$js_file"
    done < <(find frontend/js -type f -name '*.js' | sort)
    echo "All frontend/js/**/*.js files parsed cleanly with Node."
fi
"$PY" -c "
import glob, os, re, sys

errors = []
js_files = sorted(glob.glob('frontend/js/**/*.js', recursive=True))
if not js_files:
    errors.append('No JS files found under frontend/js/')

def strip_comments_and_strings(src):
    # Strip block comments, line comments, and simple quoted literals for brace checking.
    # Preserves template literal \${...} balance reasonably well by only checking overall {}.
    out = re.sub(r'/\*[\s\S]*?\*/', '', src)
    out = re.sub(r'(^|[^:])//.*', r'\1', out, flags=re.M)
    return out

import_re = re.compile(r'''(?:import|export)\s+(?:[\s\S]*?\s+from\s+)?['\"](\.{1,2}/[^'\"]+)['\"]''')

for path in js_files:
    with open(path, encoding='utf-8') as f:
        text = f.read()
    stripped = strip_comments_and_strings(text)
    if stripped.count('{') != stripped.count('}'):
        errors.append(f'{path}: mismatched braces ({stripped.count(\"{\")} vs {stripped.count(\"}\")})')
    base_dir = os.path.dirname(path)
    for spec in import_re.findall(stripped):
        if not spec.endswith('.js'):
            errors.append(f'{path}: relative ES6 import missing .js extension: {spec}')
            continue
        target = os.path.normpath(os.path.join(base_dir, spec))
        if not os.path.isfile(target):
            errors.append(f'{path}: broken ES6 import {spec} -> {target}')

stale_re = re.compile(r'onclick=|onsubmit=|onchange=|oninput=|onkeyup=|AdminPortal\.|MasarLayout\.|MasarBarcodeTools\.|InventoryPage\.|switchSettingsTab|traceability_bg\.js')
for html_path in sorted(glob.glob('frontend/pages/*.html')):
    with open(html_path, encoding='utf-8') as f:
        for lineno, line in enumerate(f, 1):
            m = stale_re.search(line)
            if m:
                errors.append(f'{html_path}:{lineno}: stale inline handler or legacy global: {m.group(0)}')

if errors:
    print('\n'.join(errors))
    sys.exit(1)
print(f'ES6 module import/brace checks ({len(js_files)} JS files) and HTML cleanliness checks passed.')
"

echo "=== 5. Django Unit & Integration Test Suite ==="
"$PY" manage.py test --verbosity 1

echo "=== 6. End-to-End Verification Script ==="
"$PY" scripts/verify_system.py

echo "=================================================="
echo " ALL MASAR CI CHECKS PASSED"
echo "=================================================="
