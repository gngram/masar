"""Management command: split_pu_databases

Idempotent migration tool that splits existing PU-scoped rows out of the single
central SQLite database (`data/masar.db`) into isolated per-PU SQLite databases
(`data/pus/<pu_code>/pu.db`) and moves each PU's uploaded PDFs into its directory.

Central tables (`org_production_units`, `users`, `user_roles`, `api_tokens`,
`audit_events`, `contact_inquiries`) remain in `data/masar.db`.
"""
import shutil
import sqlite3
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand

from backend.apps.identity.models import ProductionUnit
from backend.masar_core.managers.database_manager import DatabaseManager

# Ordered so FK dependencies within the PU DB copy cleanly.
PU_TABLES = [
    'pu_tracking_parameters',
    'master_bom_components',
    'pu_pipeline_stages',
    'pu_stage_finished_products',
    'pu_component_pdf_attachments',
    'stock_locations',
    'stock_items',
    'stock_tracking',
    'companies',
    'purchase_orders',
    'build_orders',
    'hardware_production_units',
]

PU_SCOPED_TABLES = {
    'pu_tracking_parameters',
    'master_bom_components',
    'pu_pipeline_stages',
    'pu_stage_finished_products',
    'pu_component_pdf_attachments',
    'stock_items',
    'purchase_orders',
    'hardware_production_units',
}


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _table_columns(conn: sqlite3.Connection, table_name: str) -> list[str]:
    return [r[1] for r in conn.execute(f'PRAGMA table_info("{table_name}")').fetchall()]


class Command(BaseCommand):
    help = 'Split existing Production Unit data from data/masar.db into data/pus/<pu_code>/pu.db.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--copy-files',
            action='store_true',
            default=True,
            help='Copy/relocate PDF assets from data/stage_instructions & data/component_pdfs into data/pus/<pu_code>/.',
        )

    def handle(self, *args, **options):
        central_path = DatabaseManager.get_active_db_path()
        if not central_path.is_file():
            self.stderr.write(f'Central DB not found: {central_path}')
            return

        # First ensure central DB has latest migrations (db_constraint=False)
        call_command('migrate', database='default', interactive=False, verbosity=0)

        pus = list(ProductionUnit.objects.using('default').all().order_by('code'))
        if not pus:
            self.stdout.write('No Production Units found to split.')
            return

        src_conn = sqlite3.connect(str(central_path))
        src_conn.row_factory = sqlite3.Row
        data_dir = Path(settings.DATA_DIR)

        try:
            for pu in pus:
                pu_id_hex = pu.id.hex
                pu_id_str = str(pu.id)
                alias = DatabaseManager.register_pu_database(pu, migrate=True)
                dest_path = DatabaseManager.get_pu_db_path(pu)
                pu_dir = DatabaseManager.get_pu_dir(pu, create=True)
                self.stdout.write(f'=== Splitting {pu.code} ({alias}) -> {dest_path} ===')

                dest_conn = sqlite3.connect(str(dest_path))
                try:
                    dest_conn.execute('PRAGMA foreign_keys=OFF;')
                    total_rows = 0
                    for table in PU_TABLES:
                        if not _table_exists(src_conn, table) or not _table_exists(dest_conn, table):
                            continue
                        src_cols = _table_columns(src_conn, table)
                        dst_cols = _table_columns(dest_conn, table)
                        common_cols = [c for c in src_cols if c in dst_cols]
                        if not common_cols:
                            continue

                        col_list = ', '.join(f'"{c}"' for c in common_cols)
                        placeholders = ', '.join('?' for _ in common_cols)
                        if table in PU_SCOPED_TABLES and 'production_unit_id' in src_cols:
                            rows = src_conn.execute(
                                f'SELECT {col_list} FROM "{table}" WHERE production_unit_id IN (?, ?)',
                                (pu_id_hex, pu_id_str),
                            ).fetchall()
                        else:
                            # Shared lookup/child tables: copy stock_tracking only for copied stock items
                            if table == 'stock_tracking':
                                rows = src_conn.execute(
                                    f'SELECT {col_list} FROM stock_tracking WHERE stock_item_id IN '
                                    f'(SELECT id FROM stock_items WHERE production_unit_id IN (?, ?))',
                                    (pu_id_hex, pu_id_str),
                                ).fetchall()
                            elif table == 'build_orders':
                                rows = src_conn.execute(
                                    f'SELECT {col_list} FROM build_orders WHERE bom_component_id IN '
                                    f'(SELECT id FROM master_bom_components WHERE production_unit_id IN (?, ?))',
                                    (pu_id_hex, pu_id_str),
                                ).fetchall()
                            else:
                                rows = src_conn.execute(f'SELECT {col_list} FROM "{table}"').fetchall()

                        if rows:
                            dest_conn.executemany(
                                f'INSERT OR REPLACE INTO "{table}" ({col_list}) VALUES ({placeholders})',
                                [tuple(r) for r in rows],
                            )
                            total_rows += len(rows)
                    dest_conn.commit()
                    dest_conn.execute('PRAGMA foreign_keys=ON;')
                    self.stdout.write(self.style.SUCCESS(f'  [db] Copied {total_rows} row(s) into {dest_path}'))
                finally:
                    dest_conn.close()

                # Copy PU PDF directories into data/pus/<pu_code>/
                if options.get('copy_files', True):
                    for legacy_name, target_name in (
                        ('stage_instructions', 'stage_instructions'),
                        ('component_pdfs', 'parameter_pdfs'),
                    ):
                        legacy_pu_dir = data_dir / legacy_name / pu_id_str
                        target_pu_dir = pu_dir / target_name
                        if legacy_pu_dir.is_dir():
                            target_pu_dir.mkdir(parents=True, exist_ok=True)
                            copied = 0
                            for item in legacy_pu_dir.iterdir():
                                if item.name.endswith('_slides'):
                                    continue
                                dest_item = target_pu_dir / item.name
                                if item.is_file() and not dest_item.exists():
                                    shutil.copy2(item, dest_item)
                                    copied += 1
                            if copied:
                                self.stdout.write(f'  [files] Copied {copied} PDF(s) to {target_pu_dir}')
        finally:
            src_conn.close()

        self.stdout.write(self.style.SUCCESS('All Production Units split successfully into data/pus/<pu_code>/.'))
