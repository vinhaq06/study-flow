from datetime import date, timedelta

import pytest

from core import db


@pytest.fixture
def db_(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    return db


def test_usage_counts_per_model(db_):
    db_.record_usage("model-a")
    db_.record_usage("model-a")
    db_.record_usage("model-b")
    assert db_.get_usage() == {"model-a": 2, "model-b": 1}


def test_usage_resets_each_day(db_):
    yesterday = date.today() - timedelta(days=1)
    db_.record_usage("model-a", today=yesterday)
    assert db_.get_usage() == {}
    assert db_.get_usage(today=yesterday) == {"model-a": 1}