"""Every step of the app renders on a built deal, with no model connected."""

import json
import shutil

import pytest

pytest.importorskip("streamlit")
needs_office = pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")),
                                  reason="LibreOffice renders slides")


@needs_office
def test_every_step_renders(tmp_path, monkeypatch):
    from pathlib import Path

    from streamlit.testing.v1 import AppTest

    from tests.test_data_build import FIXTURE
    from tieout.data.build import build_all

    build_all(FIXTURE[:2], tmp_path / "deals", n_errors=1)
    monkeypatch.setenv("TIEOUT_DEALS", str(tmp_path / "deals"))
    monkeypatch.setenv("TIEOUT_WORK", str(tmp_path / "work"))
    monkeypatch.setenv("TIEOUT_LLM_MODE", "off")
    monkeypatch.chdir(Path(__file__).parent.parent)
    at = AppTest.from_file(str(Path("streamlit_app.py").resolve()), default_timeout=240).run()
    assert not at.exception, at.exception
    assert json.loads((tmp_path / "work" / "deal_01" / "review_sheet.json").read_text())["status"]
    assert at.tabs and len(at.tabs) == 3


def test_tests_never_write_to_the_real_events_log():
    """The app's log path must be the test's own file; the real log is for real people only."""
    import os
    from pathlib import Path

    from tieout import events

    assert events.log_path() != events.LOG
    before = events.LOG.read_text() if events.LOG.exists() else None
    events.log("abc123def456", "open_deal", target="deal_01")
    assert Path(os.environ["TIEOUT_EVENTS_LOG"]).exists()
    assert (events.LOG.read_text() if events.LOG.exists() else None) == before
