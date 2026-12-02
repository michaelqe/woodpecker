import pytest


@pytest.fixture(autouse=True)
def _own_ikea_db(tmp_path, monkeypatch):
    """Every test gets its own empty IKEA database: none may touch the real one under .woodpecker/."""
    monkeypatch.setenv("WOODPECKER_IKEA_DB", str(tmp_path / "ikea-test.sqlite"))


@pytest.fixture(autouse=True)
def _no_real_magpie(monkeypatch):
    """The poller's environment has a Magpie token: no test may write pages with it."""
    monkeypatch.delenv("MAGPIE_API_TOKEN", raising=False)
