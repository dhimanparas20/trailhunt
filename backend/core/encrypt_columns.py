"""Encrypt the existing rows of a column that becomes an EncryptedTextField.

Use in a migration, after the ``AlterField`` operations::

    encrypt_existing("interactions", "DirectMessage", "body")

Reads and writes raw column values: through the ORM the field would try to
decrypt the old plaintext and return "". Safe to run twice.
"""

from cryptography.fernet import InvalidToken
from django.db import migrations

from core import crypto

BATCH = 500


def _is_encrypted(value: str) -> bool:
    try:
        crypto._fernet().decrypt(value.encode())
        return True
    except (InvalidToken, UnicodeError):
        return False


def _rewrite(connection, table: str, column: str, convert) -> None:
    quote = connection.ops.quote_name
    table, column = quote(table), quote(column)
    last = 0
    with connection.cursor() as cursor:
        while True:
            cursor.execute(
                f"SELECT id, {column} FROM {table} WHERE id > %s AND {column} <> '' ORDER BY id LIMIT {BATCH}", [last]
            )
            rows = cursor.fetchall()
            if not rows:
                return
            last = rows[-1][0]
            changed = [(new, pk) for pk, old in rows if (new := convert(old)) != old]
            if changed:
                cursor.executemany(f"UPDATE {table} SET {column} = %s WHERE id = %s", changed)


def encrypt_rows(connection, table: str, column: str) -> None:
    _rewrite(connection, table, column, lambda v: v if _is_encrypted(v) else crypto.encrypt_text(v))


def decrypt_rows(connection, table: str, column: str) -> None:
    _rewrite(connection, table, column, lambda v: crypto.decrypt_text(v) if _is_encrypted(v) else v)


def encrypt_existing(app_label: str, model: str, *columns: str) -> migrations.RunPython:
    def run(rewrite):
        def step(apps, schema_editor):
            table = apps.get_model(app_label, model)._meta.db_table
            for column in columns:
                rewrite(schema_editor.connection, table, column)

        return step

    return migrations.RunPython(run(encrypt_rows), run(decrypt_rows))
