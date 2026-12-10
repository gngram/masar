#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys


def main():
    """Run administrative tasks."""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'masar_backend.settings')
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc

    from pathlib import Path
    import shutil

    base_dir = Path(__file__).resolve().parent
    data_dir = os.environ.get('DATA_DIR', os.path.join(base_dir, 'data'))
    os.makedirs(data_dir, exist_ok=True)
    db_path = os.path.join(data_dir, 'masar.db')
    default_db = os.path.join(base_dir, 'customization', 'defaults', 'masar_default.db')

    # If active database file is not present, initialize from clean default template if available
    if not os.path.exists(db_path) and os.path.exists(default_db):
        print(f"[*] Initializing database from default template: {default_db} -> {db_path}")
        shutil.copyfile(default_db, db_path)

    # On server startup (main foreground process only, avoiding autoreloader double-prompt):
    # use existing admin account from database if available, otherwise prompt on terminal to create one.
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

        from identity.seed import ensure_admin_account_interactive
        ensure_admin_account_interactive()

    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
