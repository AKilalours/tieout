import pytest


@pytest.fixture(autouse=True)
def no_private_event_store(monkeypatch):
    """Tests never write to the real private events repository, even when its token is set
    on the machine running them. Tests that need a store pass a fake one explicitly."""
    import tieout.events as ev

    monkeypatch.delenv("TIEOUT_EVENTS_TOKEN", raising=False)
    monkeypatch.delenv("TIEOUT_EVENTS_REPO", raising=False)
    monkeypatch.setattr(ev, "default_store", lambda: None)
