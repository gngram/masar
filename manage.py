#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys


def main():
    """Run administrative tasks."""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.config.settings')
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc

    from pathlib import Path
    from backend.masar_core.managers.database_manager import DatabaseManager

    base_dir = Path(__file__).resolve().parent
    data_dir = os.environ.get('DATA_DIR', os.path.join(base_dir, 'data'))
    DatabaseManager.ensure_default_database(data_dir=data_dir, base_dir=base_dir)

    # On server startup (main foreground process only, avoiding autoreloader double-prompt):
    # apply pending migrations if needed and ensure a Server Admin account exists.
    is_runserver = (
        len(sys.argv) > 1
        and sys.argv[1] in ('runserver', 'run')
        and 'test' not in sys.argv
        and os.environ.get('RUN_MAIN') != 'true'
    )
    if is_runserver:
        import django
        django.setup()
        from django.db import connection
        from django.core.management import call_command

        existing_tables = set(connection.introspection.table_names())
        if 'users' not in existing_tables:
            print("[*] Masar database schema not initialized. Applying migrations...")
            call_command('migrate', interactive=False)

        from backend.masar_core.managers.user_manager import UserManager
        UserManager.ensure_default_admin()

    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
