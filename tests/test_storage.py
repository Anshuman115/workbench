import sqlite3

import pytest

from tests.test_auth import make_app


def test_startup_database_handle_is_closed_after_initialisation(tmp_path, monkeypatch):
    from workflow_app import storage
    original = storage.sqlite3.connect
    opened = []

    def tracked_connect(*args, **kwargs):
        connection = original(*args, **kwargs)
        opened.append(connection)
        return connection

    monkeypatch.setattr(storage.sqlite3, "connect", tracked_connect)
    make_app(tmp_path)
    assert opened
    for connection in opened:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            connection.execute("SELECT 1")
