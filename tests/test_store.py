"""Database operations finish their transactions and release connections."""
import sqlite3

import pytest

from backend.app.store import Store


def test_connection_commits_and_closes(tmp_path):
    store = Store(tmp_path / 'reviews.sqlite3')

    with store.connect() as connection:
        connection.execute("INSERT INTO runs VALUES (?, ?)", ('saved', '{}'))

    with pytest.raises(sqlite3.ProgrammingError, match='closed database'):
        connection.execute('SELECT 1')

    with store.connect() as reopened:
        assert reopened.execute('SELECT id FROM runs').fetchone()['id'] == 'saved'


def test_failed_operation_rolls_back_and_closes(tmp_path):
    store = Store(tmp_path / 'reviews.sqlite3')

    with pytest.raises(ValueError, match='operation failed'):
        with store.connect() as connection:
            connection.execute("INSERT INTO runs VALUES (?, ?)", ('discarded', '{}'))
            raise ValueError('operation failed')

    with pytest.raises(sqlite3.ProgrammingError, match='closed database'):
        connection.execute('SELECT 1')

    with store.connect() as reopened:
        assert reopened.execute('SELECT count(*) FROM runs').fetchone()[0] == 0
