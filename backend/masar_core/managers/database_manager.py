"""DatabaseManager — centralizes DB health, per-PU SQLite isolation, bootstrap, template loading, backups, and transactions.

Client-side state mirror: frontend/js/core/StateStore.js.
"""
import json
import re
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.db import connection, connections, transaction

from backend.masar_core.managers.pu_db_context import PuDbContext

_SAFE_CODE_RE = re.compile(r'[^A-Za-z0-9_-]+')


class DatabaseManager:
    """Manages Central & per-PU SQLite/ORM database lifecycles, health checks, backups, and template reads."""

    DEFAULT_DB_REL = Path('backend') / 'defaults' / 'masar_default.db'
    PU_TEMPLATE_REL = Path('backend') / 'defaults' / 'pu_base_template.db'

    @classmethod
    def get_active_db_path(cls) -> Path:
        return Path(settings.DATA_DIR) / 'masar.db'

    @classmethod
    def get_default_db_path(cls) -> Path:
        return Path(settings.BASE_DIR) / cls.DEFAULT_DB_REL

    @classmethod
    def get_pu_template_path(cls) -> Path:
        return Path(settings.BASE_DIR) / cls.PU_TEMPLATE_REL

    @classmethod
    def get_pus_root(cls) -> Path:
        root = Path(settings.DATA_DIR) / 'pus'
        root.mkdir(parents=True, exist_ok=True)
        return root

    @classmethod
    def sanitize_pu_code(cls, pu_code: str) -> str:
        cleaned = _SAFE_CODE_RE.sub('_', str(pu_code or '').strip()).strip('_')
        return cleaned.upper() or 'PU'

    @classmethod
    def get_pu_alias(cls, pu_or_code) -> str:
        code = getattr(pu_or_code, 'code', pu_or_code)
        return f'pu_{cls.sanitize_pu_code(str(code)).lower()}'

    @classmethod
    def get_pu_dir(cls, pu_or_code, create: bool = False) -> Path:
        code = getattr(pu_or_code, 'code', pu_or_code)
        d = cls.get_pus_root() / cls.sanitize_pu_code(str(code))
        if create:
            d.mkdir(parents=True, exist_ok=True)
            (d / 'stage_instructions').mkdir(parents=True, exist_ok=True)
            (d / 'parameter_pdfs').mkdir(parents=True, exist_ok=True)
        return d

    @classmethod
    def get_pu_db_path(cls, pu_or_code) -> Path:
        return cls.get_pu_dir(pu_or_code, create=False) / 'pu.db'

    @classmethod
    def _build_sqlite_config(cls, db_path: Path) -> dict:
        return {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': str(db_path),
            'ATOMIC_REQUESTS': False,
            'AUTOCOMMIT': True,
            'CONN_MAX_AGE': 0,
            'CONN_HEALTH_CHECKS': False,
            'OPTIONS': {'timeout': 20},
            'TIME_ZONE': None,
            'TEST': {'CHARSET': None, 'COLLATION': None, 'MIGRATE': True, 'MIRROR': None, 'NAME': None},
        }

    @classmethod
    def register_pu_database(cls, pu_or_code, migrate: bool = False) -> str:
        """Ensure a PU's isolated directory and SQLite connection alias are registered."""
        alias = cls.get_pu_alias(pu_or_code)
        pu_dir = cls.get_pu_dir(pu_or_code, create=True)
        db_path = pu_dir / 'pu.db'

        if alias not in connections.databases:
            connections.databases[alias] = cls._build_sqlite_config(db_path)
            settings.DATABASES[alias] = connections.databases[alias]
        elif str(connections.databases[alias].get('NAME')) != str(db_path):
            try:
                connections[alias].close()
            except Exception:
                pass
            connections.databases[alias] = cls._build_sqlite_config(db_path)
            settings.DATABASES[alias] = connections.databases[alias]

        if migrate:
            from django.core.management import call_command
            call_command('migrate', database=alias, verbosity=0, interactive=False)
        return alias

    @classmethod
    def ensure_all_pu_databases_registered(cls, migrate_missing: bool = False) -> list[str]:
        """Discover all existing `data/pus/*/pu.db` files on disk and register aliases (no DB queries during app init)."""
        if getattr(settings, 'IS_TESTING', False):
            return []
        registered = []
        pus_root = Path(settings.DATA_DIR) / 'pus'
        if not pus_root.is_dir():
            return []
        for child in sorted(pus_root.iterdir()):
            if not child.is_dir():
                continue
            db_path = child / 'pu.db'
            if db_path.is_file():
                registered.append(cls.register_pu_database(child.name, migrate=False))
        return registered

    @classmethod
    def iter_pu_aliases(cls) -> list[tuple[str, str]]:
        """Return list of `(pu_id_str, db_alias)` for all registered PU databases (or default if none)."""
        try:
            from backend.apps.identity.models import ProductionUnit
            pairs = []
            for pu in ProductionUnit.objects.using('default').all().order_by('code'):
                alias = cls.resolve_pu_alias_by_id(pu.id)
                pairs.append((str(pu.id), alias or 'default'))
            return pairs
        except Exception:
            return []

    @classmethod
    def resolve_pu_alias_by_id(cls, pu_id) -> str | None:
        """Look up a ProductionUnit's isolated DB alias from 'default' (returns None if not provisioned as separate file)."""
        if not pu_id:
            return None
        if getattr(settings, 'IS_TESTING', False):
            # In tests, only return an explicit alias if a test has registered one for this PU
            try:
                from backend.apps.identity.models import ProductionUnit
                pu = ProductionUnit.objects.using('default').filter(id=pu_id).first()
                if pu:
                    alias = cls.get_pu_alias(pu)
                    if alias in connections.databases:
                        return alias
            except Exception:
                return None
            return None
        try:
            from backend.apps.identity.models import ProductionUnit
            pu = ProductionUnit.objects.using('default').filter(id=pu_id).first()
            if not pu:
                return None
            db_path = cls.get_pu_db_path(pu)
            if db_path.exists():
                return cls.register_pu_database(pu, migrate=False)
            return None
        except Exception:
            return None

    @classmethod
    def resolve_pu_code_by_id(cls, pu_id) -> str | None:
        if not pu_id:
            return None
        try:
            from backend.apps.identity.models import ProductionUnit
            row = ProductionUnit.objects.using('default').filter(id=pu_id).values_list('code', flat=True).first()
            return str(row) if row else None
        except Exception:
            return None

    @classmethod
    def delete_pu_database(cls, pu_or_code) -> None:
        """Close the PU's SQLite connection, deregister alias, and remove its isolated directory."""
        alias = cls.get_pu_alias(pu_or_code)
        try:
            if alias in connections.databases:
                connections[alias].close()
                del connections.databases[alias]
        except Exception:
            pass
        settings.DATABASES.pop(alias, None)
        pu_dir = cls.get_pu_dir(pu_or_code, create=False)
        if pu_dir.exists():
            shutil.rmtree(pu_dir, ignore_errors=True)

    @classmethod
    def rename_pu_database(cls, old_code: str, new_pu) -> str | None:
        """Rename a PU's isolated directory and update its registered connection alias."""
        old_alias = cls.get_pu_alias(old_code)
        old_dir = cls.get_pu_dir(old_code, create=False)
        new_dir = cls.get_pu_dir(new_pu, create=False)
        if old_dir == new_dir or not old_dir.exists():
            return cls.register_pu_database(new_pu, migrate=False) if new_dir.exists() else None
        try:
            if old_alias in connections.databases:
                connections[old_alias].close()
                del connections.databases[old_alias]
        except Exception:
            pass
        settings.DATABASES.pop(old_alias, None)
        shutil.move(str(old_dir), str(new_dir))
        return cls.register_pu_database(new_pu, migrate=False)

    @classmethod
    def ensure_default_database(cls, data_dir: str | Path | None = None, base_dir: str | Path | None = None) -> bool:
        """Copy default SQLite database to DATA_DIR if absent. Returns True if copied."""
        base = Path(base_dir) if base_dir else Path(settings.BASE_DIR)
        d_dir = Path(data_dir) if data_dir else Path(settings.DATA_DIR)
        d_dir.mkdir(parents=True, exist_ok=True)
        target = d_dir / 'masar.db'
        source = base / cls.DEFAULT_DB_REL
        if not target.exists() and source.exists():
            shutil.copyfile(source, target)
            return True
        return False

    @classmethod
    def check_health(cls) -> tuple[bool, str]:
        """Run a lightweight connectivity check against the configured central database."""
        try:
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1')
                cursor.fetchone()
            return True, 'ok'
        except Exception:
            return False, 'error'

    @classmethod
    def atomic(cls, using: str | None = None):
        """Return a Django atomic transaction context manager (defaulting to active PU alias if none supplied)."""
        if using:
            return transaction.atomic(using=using)
        active = PuDbContext.get_alias()
        return transaction.atomic(using=active or 'default')

    @classmethod
    def set_rollback(cls, rollback: bool = True, using: str | None = None) -> None:
        """Mark the active PU transaction (or specified alias) for rollback."""
        target = using or PuDbContext.get_alias() or 'default'
        transaction.set_rollback(rollback, using=target)

    @classmethod
    def atomic_for_pu(cls, pu_id=None):
        """Return a Django atomic transaction bound to the PU's isolated database alias."""
        alias = PuDbContext.get_alias()
        if not alias and pu_id:
            alias = cls.resolve_pu_alias_by_id(pu_id)
        return transaction.atomic(using=alias or 'default')

    @classmethod
    def backup_database(cls, backup_dir: str | Path | None = None) -> Path:
        """Create a consistent timestamped SQLite backup of the central database using sqlite3 backup API."""
        src_path = cls.get_active_db_path()
        if not src_path.exists():
            raise FileNotFoundError(f'Database file not found: {src_path}')
        dest_dir = Path(backup_dir) if backup_dir else (Path(settings.DATA_DIR) / 'backups')
        dest_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
        dest_path = dest_dir / f'masar_backup_{ts}.db'
        src_conn = sqlite3.connect(str(src_path))
        dest_conn = sqlite3.connect(str(dest_path))
        try:
            src_conn.backup(dest_conn)
        finally:
            dest_conn.close()
            src_conn.close()
        return dest_path

    @classmethod
    def backup_pu_database(cls, pu_or_code, backup_dir: str | Path | None = None) -> Path:
        """Create a consistent timestamped SQLite backup of a single PU's pu.db."""
        code = cls.sanitize_pu_code(getattr(pu_or_code, 'code', str(pu_or_code)))
        src_path = cls.get_pu_db_path(code)
        if not src_path.exists():
            raise FileNotFoundError(f'PU database file not found: {src_path}')
        dest_dir = Path(backup_dir) if backup_dir else (Path(settings.DATA_DIR) / 'backups' / code)
        dest_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
        dest_path = dest_dir / f'{code}_pu_backup_{ts}.db'
        src_conn = sqlite3.connect(str(src_path))
        dest_conn = sqlite3.connect(str(dest_path))
        try:
            src_conn.backup(dest_conn)
        finally:
            dest_conn.close()
            src_conn.close()
        return dest_path

    @classmethod
    def load_pu_template_units(cls, template_path: str | Path | None = None) -> list[dict]:
        """Read baseline Divisions & Work Centers from pu_base_template.db (read-only)."""
        path = Path(template_path) if template_path else cls.get_pu_template_path()
        if not path.is_file():
            return []
        conn = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                """
                SELECT stage_key, name, sequence_num, description, unit_category,
                       parent_stage_key, stage_role, allow_drop_faulty,
                       source_stages, intermediate_statuses, enabled_widgets
                FROM pu_pipeline_stages
                ORDER BY sequence_num, stage_key
                """
            ).fetchall()
            result = []
            for r in rows:
                allow_raw = r['allow_drop_faulty']
                result.append({
                    'stage_key': r['stage_key'],
                    'name': r['name'],
                    'sequence_num': int(r['sequence_num'] or 0),
                    'description': r['description'] or '',
                    'unit_category': r['unit_category'] or 'WORK_CENTER',
                    'parent_stage_key': r['parent_stage_key'] or '',
                    'stage_role': r['stage_role'] or 'GENERAL',
                    'allow_drop_faulty': None if allow_raw is None else bool(allow_raw),
                    'source_stages': json.loads(r['source_stages']) if r['source_stages'] else [],
                    'intermediate_statuses': json.loads(r['intermediate_statuses']) if r['intermediate_statuses'] else [],
                    'enabled_widgets': json.loads(r['enabled_widgets']) if r['enabled_widgets'] else {},
                })
            return result
        finally:
            conn.close()

    @classmethod
    def table_counts(cls) -> dict[str, int]:
        """Return row counts for core traceability tables (aggregating across registered PU DBs)."""
        from backend.apps.identity.models import (
            AuditEvent,
            MasterBomComponent,
            PipelineStage,
            ProductionUnit,
            StageFinishedProduct,
            TenantUser,
            TrackingParameter,
        )
        seen_aliases = set()
        work_units = bom_components = parameters = tracked_components = 0
        pairs = cls.iter_pu_aliases()
        if not pairs:
            work_units = PipelineStage.objects.count()
            bom_components = MasterBomComponent.objects.count()
            parameters = TrackingParameter.objects.count()
            tracked_components = StageFinishedProduct.objects.count()
        else:
            for pu_id, alias in pairs:
                if alias == 'default' and 'default' in seen_aliases:
                    continue
                seen_aliases.add(alias)
                with PuDbContext.use(alias, pu_id=pu_id):
                    work_units += PipelineStage.objects.using(alias).count()
                    bom_components += MasterBomComponent.objects.using(alias).count()
                    parameters += TrackingParameter.objects.using(alias).count()
                    tracked_components += StageFinishedProduct.objects.using(alias).count()
        return {
            'production_units': ProductionUnit.objects.using('default').count(),
            'work_units': work_units,
            'bom_components': bom_components,
            'parameters': parameters,
            'tracked_components': tracked_components,
            'users': TenantUser.objects.using('default').count(),
            'audit_events': AuditEvent.objects.using('default').count(),
        }
