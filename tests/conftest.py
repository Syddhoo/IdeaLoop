import pytest

from ideapool import db


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """Point the app at a fresh, seeded database in a temp folder."""
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "test.db")
    db.init_db()
    return tmp_path / "test.db"
