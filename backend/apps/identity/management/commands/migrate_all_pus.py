"""Management command: migrate_all_pus

Applies Django schema migrations to the Central Control DB ('default') and
every isolated Production Unit SQLite database under `data/pus/<pu_code>/pu.db`.
"""
from django.core.management import call_command
from django.core.management.base import BaseCommand

from backend.apps.identity.models import ProductionUnit
from backend.masar_core.managers.database_manager import DatabaseManager


class Command(BaseCommand):
    help = 'Apply Django migrations to default DB and all Production Unit SQLite databases.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--provision-missing',
            action='store_true',
            help='Create and migrate pu.db for any ProductionUnit missing its isolated directory.',
        )

    def handle(self, *args, **options):
        provision_missing = bool(options.get('provision_missing'))
        self.stdout.write('=== Migrating central database (default) ===')
        call_command('migrate', database='default', interactive=False)

        pus = list(ProductionUnit.objects.using('default').all().order_by('code'))
        if not pus:
            self.stdout.write('No Production Units registered in central DB.')
            return

        for pu in pus:
            db_path = DatabaseManager.get_pu_db_path(pu)
            if not db_path.exists() and not provision_missing:
                self.stdout.write(self.style.WARNING(f'  [skip] {pu.code}: {db_path} does not exist (use --provision-missing)'))
                continue
            alias = DatabaseManager.register_pu_database(pu, migrate=False)
            self.stdout.write(f'=== Migrating PU database: {pu.code} ({alias}) -> {db_path} ===')
            call_command('migrate', database=alias, interactive=False, verbosity=0)
            self.stdout.write(self.style.SUCCESS(f'  [ok] {pu.code} migrated.'))
