import pytest


@pytest.fixture(autouse=True)
def _own_ikea_db(tmp_path, monkeypatch):
    """Every test gets its own empty IKEA database: none may touch the real one under .woodpecker/."""
    monkeypatch.setenv("WOODPECKER_IKEA_DB", str(tmp_path / "ikea-test.sqlite"))
