from datetime import datetime
import pytest
from app import create_app


class MutableClock:
    def __init__(self, initial: datetime):
        self.now = initial

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture()
def test_env(tmp_path):
    db_file = str(tmp_path / "test_skillswap.db")
    clock = MutableClock(datetime(2026, 12, 14, 10, 0, 0))
    app = create_app(db_path=db_file, clock=clock)
    app.config["TESTING"] = True
    client = app.test_client()
    return app, client, clock, db_file
