"""Usage events survive restarts of the hosted app (private repo), never crash the app, never
carry personal data, and the weekly friction report reads real sessions only."""

import base64
import hashlib
import json
import time

import pytest

from tieout import events, friction
from tieout.events import GitHubStore

TOKEN = "test-token-not-real"
REPO = "owner/tieout-events"


class FakeGitHub:
    """Just enough of the GitHub contents, trees and blobs API to test the store. No network."""

    def __init__(self, fail: list[int] | None = None):
        self.files: dict[str, tuple[str, bytes]] = {}
        self.fail = list(fail or [])
        self.calls: list[tuple[str, str, dict | None]] = []

    def __call__(self, method, url, token, body, timeout):
        assert token == TOKEN
        self.calls.append((method, url, body))
        base = f"https://api.github.com/repos/{REPO}/"
        assert url.startswith(base), url
        rest = url[len(base):]
        if method == "PUT" and rest.startswith("contents/"):
            if self.fail:
                return self.fail.pop(0), {"message": "server error"}
            path = rest[len("contents/"):]
            have = self.files.get(path)
            if have and body.get("sha") != have[0]:
                return 409, {"message": "sha mismatch"}
            if not have and body.get("sha"):
                return 422, {"message": "no such file"}
            data = base64.b64decode(body["content"])
            sha = hashlib.sha1(data).hexdigest()
            self.files[path] = (sha, data)
            return (200 if have else 201), {"content": {"sha": sha, "path": path}}
        if method == "GET" and rest.startswith("contents/"):
            path = rest[len("contents/"):].split("?")[0]
            if path in self.files:
                return 200, {"sha": self.files[path][0]}
            return 404, {}
        if method == "GET" and rest.startswith("git/trees/"):
            if not self.files:
                return 409, {"message": "Git Repository is empty."}
            return 200, {"tree": [{"path": p, "type": "blob", "sha": s} for p, (s, _) in self.files.items()]}
        if method == "GET" and rest.startswith("git/blobs/"):
            sha = rest[len("git/blobs/"):]
            for s, data in self.files.values():
                if s == sha:
                    return 200, {"content": base64.b64encode(data).decode(), "encoding": "base64"}
            return 404, {}
        return 404, {}


def store(gh):
    return GitHubStore(REPO, TOKEN, transport=gh, background=False)


def test_no_secrets_means_local_file_only():
    assert GitHubStore.from_env({}) is None
    assert GitHubStore.from_env({"TIEOUT_EVENTS_REPO": REPO}) is None
    assert GitHubStore.from_env({"TIEOUT_EVENTS_TOKEN": TOKEN, "TIEOUT_EVENTS_REPO": "no-slash"}) is None
    s = GitHubStore.from_env({"TIEOUT_EVENTS_TOKEN": TOKEN, "TIEOUT_EVENTS_REPO": REPO})
    assert s.repo == REPO and s.branch == "main"
    assert TOKEN not in repr(s)


def test_each_session_lands_in_its_own_private_file(tmp_path):
    gh, local = FakeGitHub(), tmp_path / "events.jsonl"
    st = store(gh)
    ts = 1_765_800_000.0  # 2025-12-15 UTC
    events.log("aaaaaaaaaaaa", "open_deal", target="deal_07", path=local, ts=ts, store=st)
    events.log("aaaaaaaaaaaa", "reject_email", "outreach", "b1", path=local, ts=ts + 5, store=st)
    events.log("bbbbbbbbbbbb", "open_deal", target="deal_03", path=local, ts=ts + 9, store=st)

    day = "sessions/2025-12-15/"
    assert set(gh.files) == {day + "aaaaaaaaaaaa.jsonl", day + "bbbbbbbbbbbb.jsonl"}
    a = [json.loads(x) for x in gh.files["sessions/2025-12-15/aaaaaaaaaaaa.jsonl"][1].decode().splitlines()]
    assert [e["type"] for e in a] == ["open_deal", "reject_email"]
    assert all(set(e) == set(events.FIELDS) for e in a)
    assert len(events.read(local)) == 3  # the local file is still written
    second_put = [b for m, u, b in gh.calls if m == "PUT" and "aaaaaaaaaaaa" in u][1]
    assert second_put["sha"]  # an update names the version it replaces
    assert st.saved == 3 and st.last_error == ""


def test_token_and_email_addresses_never_stored(tmp_path):
    gh = FakeGitHub()
    events.log("cccccccccccc", "ask", "orchestrator", text="send it to jo.smith+cre@example.co.uk now",
               path=tmp_path / "e.jsonl", store=store(gh))
    stored = b"".join(d for _, d in gh.files.values()) + (tmp_path / "e.jsonl").read_bytes()
    assert b"example.co.uk" not in stored and b"[email]" in stored
    for _, url, body in gh.calls:
        assert TOKEN not in url and TOKEN not in json.dumps(body or {})


class NetworkDownOnce:
    def __init__(self, gh):
        self.gh, self.n = gh, 0

    def __call__(self, *a):
        self.n += 1
        if self.n == 1:
            raise OSError("network down")
        return self.gh(*a)


@pytest.mark.parametrize("failure", ["network", "http"])
def test_a_failed_write_never_crashes_and_is_repaired_by_the_next(tmp_path, failure):
    gh = FakeGitHub(fail=[503] if failure == "http" else [])
    st = GitHubStore(REPO, TOKEN, transport=NetworkDownOnce(gh) if failure == "network" else gh,
                     background=False)
    local = tmp_path / "e.jsonl"
    events.log("dddddddddddd", "open_deal", path=local, ts=1.0, store=st)
    assert st.last_error and st.saved == 0
    assert len(events.read(local)) == 1  # nothing lost locally
    events.log("dddddddddddd", "done", path=local, ts=2.0, store=st)
    assert st.saved == 1 and st.last_error == ""
    (content,) = [d for _, d in gh.files.values()]
    assert [json.loads(x)["type"] for x in content.decode().splitlines()] == ["open_deal", "done"]


def test_version_conflict_takes_the_stored_version_and_retries():
    gh = FakeGitHub()
    st = store(gh)
    events.log("eeeeeeeeeeee", "open_deal", ts=1.0, store=st, path=_devnull())
    st._sha["eeeeeeeeeeee"] = "stale"
    assert events.log("eeeeeeeeeeee", "done", ts=2.0, store=st, path=_devnull())
    assert st.saved == 2 and st.last_error == ""


def test_background_writes_finish():
    gh = FakeGitHub()
    st = GitHubStore(REPO, TOKEN, transport=gh, background=True)
    for i in range(5):
        events.log("ffffffffffff", "ask", text=f"q{i}", ts=float(i), store=st, path=_devnull())
    deadline = time.time() + 5
    while time.time() < deadline:
        files = list(gh.files.values())
        if files and len(files[0][1].decode().splitlines()) == 5:
            break
        time.sleep(0.02)
    assert len(list(gh.files.values())[0][1].decode().splitlines()) == 5


def test_read_back_from_the_private_repo_filters_by_day():
    gh = FakeGitHub()
    st = store(gh)
    events.log("111111111111", "open_deal", ts=1_765_800_000.0, store=st, path=_devnull())  # 2025-12-15
    events.log("222222222222", "open_deal", ts=1_765_000_000.0, store=st, path=_devnull())  # 2025-12-06
    assert {e["session"] for e in st.read_all()} == {"111111111111", "222222222222"}
    assert {e["session"] for e in st.read_all("2025-12-10")} == {"111111111111"}
    assert GitHubStore(REPO, TOKEN, transport=FakeGitHub(), background=False).read_all() == []


def test_weekly_report_counts_real_sessions_only():
    import random

    from evals.friction_sim import session

    now = 2_000_000_000.0
    real = [events.log("abcabcabcabc", t, "outreach", f"b{i}", ts=now - 3600 + i, path=_devnull())
            for i, t in enumerate(["reject_email"] * 3 + ["open_deal"])]
    old = [events.log("0123456789ab", "open_deal", ts=now - 30 * 86400, path=_devnull())]
    simulated, _ = session("s0001", "email_picky", random.Random(1))
    rep = friction.weekly(real + old + simulated + real, now=now, days=7)  # real read twice: counted once
    assert rep["sessions"] == 1 and rep["events"] == 4
    assert rep["ignored_not_app"] == len(simulated)
    assert {(f["session"], f["signal"]) for f in rep["findings"]} == {
        ("abcabcabcabc", "email_rejections"), ("abcabcabcabc", "abandoned")}
    assert friction.weekly(real + old, now=now, days=None)["sessions"] == 2


def test_friction_command_prints_from_a_folder(tmp_path, capsys):
    folder = tmp_path / "events-repo" / "sessions" / "2026-12-15"
    now = time.time()
    events.log("a1b2c3d4e5f6", "open_deal", ts=now - 60, path=folder / "a1b2c3d4e5f6.jsonl")
    events.log("a1b2c3d4e5f6", "thumbs_down", "deck", ts=now - 30, path=folder / "a1b2c3d4e5f6.jsonl")
    (folder / "broken.jsonl").write_text("{not json\n")
    assert friction.main(["--from", str(tmp_path / "events-repo")]) == 0
    out = capsys.readouterr().out
    assert "real app sessions only" in out and "Sessions: 1" in out and "negative_feedback" in out

    assert friction.main(["--from", str(tmp_path / "nothing-here.jsonl")]) == 0
    assert "No real sessions in this window" in capsys.readouterr().out


def _devnull():
    import os
    from pathlib import Path

    return Path(os.devnull)
