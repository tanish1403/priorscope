import pytest
from priorscope.db import make_engine, make_sessionmaker


@pytest.fixture()
def sm(tmp_path):
    return make_sessionmaker(make_engine(tmp_path / "t.db"))


@pytest.fixture(autouse=True)
def no_rate_limit_sleep(monkeypatch):
    """Tests must not wait on real rate limits (arXiv asks for 3 s between calls)."""
    from priorscope.sources import base
    monkeypatch.setattr(base, "limiter_for", lambda name, interval: base.RateLimiter(0))


@pytest.fixture(autouse=True)
def no_provider_retry_sleep(monkeypatch):
    """Provider retries (429 and friends) must not make tests wait."""
    from priorscope.llm import adapters
    monkeypatch.setattr(adapters, "_sleep", lambda s: None)
