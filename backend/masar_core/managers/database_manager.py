"""DatabaseManager — centralizes DB health, default DB bootstrap, template loading, backups, and transactions.

Client-side state mirror: frontend/js/core/StateStore.js.
"""
import json
import os
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.db import connection, transaction


class DatabaseManager:
    """Manages SQLite/ORM database lifecycle, health checks, backups, and PU template reads."""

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
        """Run a lightweight connectivity check against the configured database."""
        try:
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1')
                cursor.fetchone()
            return True, 'ok'
        except Exception:
            return False, 'error'

    @classmethod
    def atomic(cls):
        """Return a Django atomic transaction context manager."""
        return transaction.atomic()

    @classmethod
    def backup_database(cls, backup_dir: str | Path | None = None) -> Path:
        """Create a consistent timestamped SQLite backup using sqlite3 backup API."""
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
        """Return row counts for core traceability tables."""
        from backend.apps.identity.models import (
            AuditEvent,
            MasterBomComponent,
            PipelineStage,
            ProductionUnit,
            StageFinishedProduct,
            TenantUser,
            TrackingParameter,
        )
        return {
            'production_units': ProductionUnit.objects.count(),
            'work_units': PipelineStage.objects.count(),
            'bom_components': MasterBomComponent.objects.count(),
            'parameters': TrackingParameter.objects.count(),
            'tracked_components': StageFinishedProduct.objects.count(),
            'users': TenantUser.objects.count(),
            'audit_events': AuditEvent.objects.count(),
        }
