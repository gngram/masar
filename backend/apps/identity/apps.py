from django.apps import AppConfig


def _configure_sqlite(sender, connection, **kwargs):
    """Enable WAL mode, busy timeout, and FK enforcement on SQLite connections."""
    if connection.vendor == 'sqlite':
        with connection.cursor() as cursor:
            cursor.execute('PRAGMA journal_mode=WAL;')
            cursor.execute('PRAGMA synchronous=NORMAL;')
            cursor.execute('PRAGMA busy_timeout=20000;')
            cursor.execute('PRAGMA foreign_keys=ON;')


class IdentityConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'backend.apps.identity'
    label = 'identity'

    def ready(self):
        from django.db.backends.signals import connection_created
        connection_created.connect(_configure_sqlite)
        from backend.masar_core.managers.database_manager import DatabaseManager
        DatabaseManager.ensure_all_pu_databases_registered(migrate_missing=False)
