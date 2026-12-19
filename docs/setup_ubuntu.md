# Masar Setup Guide for Ubuntu

This guide covers setting up and running **Masar** (`v2.0.0-django`) on Ubuntu (verified on **Ubuntu 26.04 LTS / Python 3.14**, also compatible with Ubuntu 24.04 LTS / Python 3.12+). NixOS compatibility via [`shell.nix`](shell.nix) remains intact.

---

## 1. Install Ubuntu System Packages

Masar uses embedded SQLite (`data/masar.db`) with no external database or message-broker daemons required.

```bash
sudo apt update
sudo apt install -y \
  python3 \
  python3-venv \
  python3-pip \
  sqlite3 \
  curl \
  jq \
  git \
  build-essential \
  pkg-config
```

---

## 2. Create the Python Virtual Environment & Install Dependencies

If a `.venv/` directory was previously created on NixOS (pointing to `/nix/store/...`), remove it first:

```bash
rm -rf .venv
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
```

For development tooling (linting with `ruff`):

```bash
.venv/bin/pip install -r requirements-dev.txt
```

---

## 3. Configure Environment Variables (Optional)

Copy `.env.example` to `.env` if you want to override defaults locally (`.env` is gitignored and automatically loaded by `masar_backend/settings.py`):

```bash
cp .env.example .env
```

| Variable | Default | Description |
| :--- | :--- | :--- |
| `SECRET_KEY` | dev default | Django cryptographic secret key (override in staging/production). |
| `DEBUG` | `True` | Set to `False` in production. |
| `ALLOWED_HOSTS` | `*` | Comma-separated allowed hostnames (e.g., `localhost,127.0.0.1`). |
| `DATA_DIR` | `./data` | Directory storing `masar.db`. |
| `AUTH_BYPASS_ENABLED` | `true` | Enables developer auth bypass; set `false` in production. |
| `AUTH_BYPASS_MASTER_TOKEN` | dev default | Master token for `X-Bypass-Token` integration testing. |

---

## 4. Activate the Ubuntu Dev Shell & Run

Source [`scripts/dev_env.sh`](scripts/dev_env.sh) to activate `.venv`, load `.env`, and expose the same helper commands as `shell.nix`:

```bash
source scripts/dev_env.sh
```

Available commands once sourced:
- `run` / `run-server` — Start Django dev server on `0.0.0.0:8080`
- `migrate` — Apply database migrations
- `makemigrations` — Generate new migrations
- `masar-test` — Run Django unit tests
- `django-shell` — Open interactive Django shell
- `db-browse` — Open `data/masar.db` in `sqlite3`

### Direct Commands (without sourcing `dev_env.sh`)

```bash
# System & migration checks
.venv/bin/python manage.py check
.venv/bin/python manage.py migrate

# Start development server
.venv/bin/python manage.py runserver 0.0.0.0:8080
```

Verify the running server:

```bash
curl -s http://localhost:8080/healthz | jq .
```

Access the portal in a browser at `http://localhost:8080/`.

---

## 5. Verification & Tests

```bash
.venv/bin/python manage.py test
.venv/bin/python scripts/verify_system.py
.venv/bin/ruff check .
```

---

## 6. Optional: Production `systemd` Service Template

For persistent deployment on Ubuntu, install `gunicorn` inside `.venv` (`.venv/bin/pip install gunicorn`) and create `/etc/systemd/system/masar.service`:

```ini
[Unit]
Description=Masar Hardware Traceability Platform
After=network.target

[Service]
Type=simple
User=masar
Group=masar
WorkingDirectory=/opt/masar
EnvironmentFile=/opt/masar/.env
ExecStart=/opt/masar/.venv/bin/gunicorn masar_backend.wsgi:application \
  --bind 127.0.0.1:8080 \
  --workers 2 \
  --timeout 60
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

> **SQLite concurrency note:** When running with SQLite in production, keep `--workers` low (1–2) or migrate to PostgreSQL for concurrent multi-writer workloads. Place Nginx or Caddy in front of `127.0.0.1:8080` for TLS termination and static asset caching.
