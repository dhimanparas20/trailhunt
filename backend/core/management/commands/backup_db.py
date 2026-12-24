from django.core.management.base import BaseCommand, CommandError

from core import backups


class Command(BaseCommand):
    help = "Dump the database to the backup bucket now."

    def handle(self, *args, **options):
        try:
            result = backups.run_backup()
        except backups.BackupError as error:
            raise CommandError(str(error)) from error
        self.stdout.write(f"Uploaded {result['key']} ({result['bytes']} bytes)")
