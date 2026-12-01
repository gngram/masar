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

    # If database file is not present, restore from default template or migrate
    from pathlib import Path
    import shutil
    base_dir = Path(__file__).resolve().parent
    data_dir = os.environ.get('DATA_DIR', os.path.join(base_dir, 'data'))
    os.makedirs(data_dir, exist_ok=True)
    db_path = os.path.join(data_dir, 'masar.db')
    default_db = os.path.join(base_dir, 'customization', 'defaults', 'masar_default.db')

    if not os.path.exists(db_path):
        if os.path.exists(default_db):
            print(f"[*] Initializing database from default template: {default_db} -> {db_path}")
            shutil.copyfile(default_db, db_path)
        else:
            is_runserver = len(sys.argv) > 1 and sys.argv[1] in ('runserver', 'run') and 'test' not in sys.argv
            if is_runserver:
                print("[*] Masar database not found. Applying migrations...")
                import django
                django.setup()
                from django.core.management import call_command
                call_command('migrate', interactive=False)
                from identity.seed import prompt_interactive_admin_creation
                prompt_interactive_admin_creation()

    execute_from_command_line(sys.argv)

if __name__ == '__main__':
    main()
