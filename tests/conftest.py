"""Tests never touch real usage data: not the private events repository, not the local log.

Dec 17 2026: the app test opened a deal and the app logged it to the real events file, so the
friction report counted 29 test runs as 29 real users who left. Each test now gets its own log.
"""

import pytest


@pytest.fixture(autouse=True)
def no_private_event_store(monkeypatch):
    """Tests never write to the real private events repository, even when its token is set
    on the machine running them. Tests that need a store pass a fake one explicitly."""
    import tieout.events as ev

    monkeypatch.delenv("TIEOUT_EVENTS_TOKEN", raising=False)
    monkeypatch.delenv("TIEOUT_EVENTS_REPO", raising=False)
    monkeypatch.setattr(ev, "default_store", lambda: None)


@pytest.fixture(autouse=True)
def isolated_events_log(tmp_path, monkeypatch):
    monkeypatch.setenv("TIEOUT_EVENTS_LOG", str(tmp_path / "events.jsonl"))
