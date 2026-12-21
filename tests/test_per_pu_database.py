"""Tests for physical per-Production-Unit SQLite database & directory isolation."""
import sqlite3
import tempfile
from pathlib import Path

from django.db import connections
from django.test import TestCase, override_settings

from backend.apps.identity.models import (
    MasterBomComponent,
    PipelineStage,
    ProductionUnit,
    TrackingParameter,
)
from backend.config.db_router import PuDatabaseRouter
from backend.masar_core.managers.database_manager import DatabaseManager
from backend.masar_core.managers.pu_db_context import PuDbContext


class PerPuDatabaseIsolationTests(TestCase):
    databases = '__all__'

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name)
        self._settings_override = override_settings(DATA_DIR=str(self.data_dir))
        self._settings_override.enable()

        self.pu_alpha = ProductionUnit.objects.using('default').create(code='PU_ALPHA', name='Alpha Line')
        self.pu_beta = ProductionUnit.objects.using('default').create(code='PU_BETA', name='Beta Line')

    def tearDown(self):
        DatabaseManager.delete_pu_database(self.pu_alpha)
        DatabaseManager.delete_pu_database(self.pu_beta)
        self._settings_override.disable()
        self._tmp.cleanup()

    def test_pu_router_routes_central_vs_pu_scoped_models(self):
        router = PuDatabaseRouter()
        self.assertEqual(router.db_for_read(ProductionUnit), 'default')
        self.assertEqual(router.db_for_write(ProductionUnit), 'default')
        with PuDbContext.use('pu_pu_alpha', pu_id=str(self.pu_alpha.id)):
            self.assertEqual(router.db_for_read(PipelineStage), 'pu_pu_alpha')
            self.assertEqual(router.db_for_write(MasterBomComponent), 'pu_pu_alpha')
            self.assertEqual(router.db_for_write(TrackingParameter), 'pu_pu_alpha')
            # Central model always stays on 'default'
            self.assertEqual(router.db_for_read(ProductionUnit), 'default')

    def test_isolated_sqlite_files_and_zero_cross_pu_leakage(self):
        alias_a = DatabaseManager.register_pu_database(self.pu_alpha, migrate=False)
        alias_b = DatabaseManager.register_pu_database(self.pu_beta, migrate=False)

        path_a = DatabaseManager.get_pu_db_path(self.pu_alpha)
        path_b = DatabaseManager.get_pu_db_path(self.pu_beta)

        self.assertTrue(DatabaseManager.get_pu_dir(self.pu_alpha).is_dir())
        self.assertTrue(DatabaseManager.get_pu_dir(self.pu_beta).is_dir())
        self.assertNotEqual(path_a, path_b)
        self.assertTrue((DatabaseManager.get_pu_dir(self.pu_alpha) / 'stage_instructions').is_dir())
        self.assertTrue((DatabaseManager.get_pu_dir(self.pu_alpha) / 'parameter_pdfs').is_dir())

        # Create isolated SQLite files directly to verify physical separation & backup API
        for db_path, comp_code in ((path_a, 'ALPHA-001'), (path_b, 'BETA-999')):
            conn = sqlite3.connect(str(db_path))
            conn.execute('CREATE TABLE sample_bom (code TEXT PRIMARY KEY)')
            conn.execute('INSERT INTO sample_bom (code) VALUES (?)', (comp_code,))
            conn.commit()
            conn.close()

        conn_a = sqlite3.connect(str(path_a))
        conn_b = sqlite3.connect(str(path_b))
        self.assertEqual([r[0] for r in conn_a.execute('SELECT code FROM sample_bom').fetchall()], ['ALPHA-001'])
        self.assertEqual([r[0] for r in conn_b.execute('SELECT code FROM sample_bom').fetchall()], ['BETA-999'])
        conn_a.close()
        conn_b.close()

        # Backup single PU DB works cleanly
        backup_path = DatabaseManager.backup_pu_database(self.pu_alpha)
        self.assertTrue(backup_path.is_file())
        self.assertGreater(backup_path.stat().st_size, 0)

        # Deleting PU_ALPHA removes its isolated directory without affecting PU_BETA
        DatabaseManager.delete_pu_database(self.pu_alpha)
        self.assertFalse(DatabaseManager.get_pu_dir(self.pu_alpha).exists())
        self.assertTrue(path_b.is_file())
        self.assertNotIn(alias_a, connections.databases)
        self.assertIn(alias_b, connections.databases)
