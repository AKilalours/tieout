"""Product events. The app writes one line per user action; the friction detector reads them.

No personal data: a random session id, the action, the agent it concerns, and a time. Email
addresses typed into free text are replaced before anything is written.

Where events are kept:
- Always: data/events/events.jsonl on the machine running the app (as before).
- Also, when TIEOUT_EVENTS_REPO and TIEOUT_EVENTS_TOKEN are set (the hosted app's Secrets): one
  file per session in a private GitHub repository, because the hosted app's disk is wiped on
  every restart. Each session writes only its own file, so two testers never overwrite each other.

Logging must never break the app: if the token is missing, the network is down or GitHub refuses
a write, the event still lands in the local file and the app carries on.
"""

from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

LOG = Path("data/events/events.jsonl")


def log_path() -> Path:
    """Where events go, read when each event is written, so tests and tools can point it elsewhere
    (TIEOUT_EVENTS_LOG). Test runs once wrote 29 one-click "sessions" into the real log."""
    return Path(os.environ.get("TIEOUT_EVENTS_LOG") or LOG)
TYPES = {"open_deal", "step_view", "regenerate", "edit_text", "override_number", "download_xlsx",
         "download_pptx", "upload_edited_xlsx", "thumbs_up", "thumbs_down", "feedback",
         "approve_email", "reject_email", "edit_email", "change_input", "ask", "done"}
FIELDS = ("session", "ts", "type", "agent", "target", "text")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
SESSION_ID = re.compile(r"^[0-9a-f]{12}$")


def new_session() -> str:
    return uuid.uuid4().hex[:12]


def scrub(text: str) -> str:
    """Free text is kept for the detector, but never an email address."""
    return EMAIL.sub("[email]", text or "")[:500]


def log(session: str, type_: str, agent: str = "", target: str = "", text: str = "",
        path: Path | None = None, ts: float | None = None, store: GitHubStore | None = None) -> dict:
    path = path or log_path()
    if type_ not in TYPES:
        raise ValueError(type_)
    e = {"session": session, "ts": ts if ts is not None else time.time(), "type": type_,
         "agent": agent, "target": target, "text": scrub(text)}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as f:
            f.write(json.dumps(e) + "\n")
    except OSError:
        pass
    remote = store if store is not None else default_store()
    if remote is not None:
        remote.add(e)
    return e


def read(path: Path | None = None) -> list[dict]:
    """Events from one .jsonl file, or from every .jsonl file under a folder (a clone of the
    private events repo). Unreadable lines are skipped, never guessed."""
    path = path or log_path()
    if not path.exists():
        return []
    files = sorted(path.rglob("*.jsonl")) if path.is_dir() else [path]
    out = []
    for p in files:
        out += _parse(p.read_text())
    return out


def is_app_session(e: dict) -> bool:
    """True for events the app wrote: a 12-character random id and a known action.
    Simulated sessions (ids like s0001) never pass, so they cannot leak into real results."""
    return bool(SESSION_ID.match(str(e.get("session", "")))) and e.get("type") in TYPES


def _parse(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(e, dict) and isinstance(e.get("ts"), (int, float)):
            out.append({k: e.get(k, "") for k in FIELDS})
    return out


# ---------------------------------------------------------------- private store that survives restarts

Transport = Callable[[str, str, str, "dict | None", float], "tuple[int, dict]"]


def _http(method: str, url: str, token: str, body: dict | None, timeout: float) -> tuple[int, dict]:
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {token}",
                                          "Accept": "application/vnd.github+json",
                                          "X-GitHub-Api-Version": "2022-11-28",
                                          "User-Agent": "tieout-events"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as err:
        try:
            return err.code, json.loads(err.read() or b"{}")
        except (json.JSONDecodeError, OSError):
            return err.code, {}


class GitHubStore:
    """One file per session, sessions/<UTC day>/<session>.jsonl, in a private repository.

    Every write sends the session's whole file, so a write that failed is repaired by the next one.
    """

    API = "https://api.github.com"

    def __init__(self, repo: str, token: str, branch: str = "main", transport: Transport | None = None,
                 background: bool = True, timeout: float = 8.0):
        self.repo, self.branch, self.background, self.timeout = repo, branch, background, timeout
        self._token = token
        self._send = transport or _http
        self._data = threading.Lock()
        self._write = threading.Lock()
        self._events: dict[str, list[dict]] = {}
        self._paths: dict[str, str] = {}
        self._sha: dict[str, str] = {}
        self.saved = 0
        self.last_error = ""

    def __repr__(self) -> str:  # never print the token
        return f"GitHubStore({self.repo!r}, branch={self.branch!r})"

    @classmethod
    def from_env(cls, env: dict | None = None, **kw) -> GitHubStore | None:
        env = os.environ if env is None else env
        repo = str(env.get("TIEOUT_EVENTS_REPO", "")).strip()
        token = str(env.get("TIEOUT_EVENTS_TOKEN", "")).strip()
        if not token or repo.count("/") != 1:
            return None
        return cls(repo, token, str(env.get("TIEOUT_EVENTS_BRANCH", "") or "main").strip(), **kw)

    @staticmethod
    def path_for(session: str, ts: float) -> str:
        return f"sessions/{datetime.fromtimestamp(ts, timezone.utc):%Y-%m-%d}/{session}.jsonl"

    def add(self, e: dict) -> None:
        sid = e["session"]
        with self._data:
            self._events.setdefault(sid, []).append(e)
            self._paths.setdefault(sid, self.path_for(sid, e["ts"]))
        if self.background:
            threading.Thread(target=self.save, args=(sid,), daemon=True).start()
        else:
            self.save(sid)

    def save(self, session: str) -> bool:
        """Write the session's file. Returns False on any failure; never raises."""
        try:
            with self._write:
                return self._put(session)
        except Exception as err:  # logging must never take the app down
            self.last_error = type(err).__name__
            return False

    def _url(self, path: str) -> str:
        return f"{self.API}/repos/{self.repo}/contents/{path}"

    def _put(self, session: str) -> bool:
        with self._data:
            events = list(self._events.get(session, []))
            path, sha = self._paths[session], self._sha.get(session)
        content = "".join(json.dumps(e) + "\n" for e in events)
        body = {"message": f"session {session}", "branch": self.branch,
                "content": base64.b64encode(content.encode()).decode()}
        for attempt in (1, 2):
            if sha:
                body["sha"] = sha
            status, data = self._send("PUT", self._url(path), self._token, body, self.timeout)
            if status in (200, 201):
                with self._data:
                    self._sha[session] = data.get("content", {}).get("sha", "")
                self.saved += 1
                self.last_error = ""
                return True
            if status in (409, 422) and attempt == 1:  # file exists in another version: take its version
                got, cur = self._send("GET", f"{self._url(path)}?ref={self.branch}", self._token, None,
                                      self.timeout)
                if got == 200 and cur.get("sha"):
                    sha = cur["sha"]
                    continue
            self.last_error = f"HTTP {status}"
            return False
        return False

    def put_file(self, path: str, text: str, message: str = "update") -> bool:
        """Write one whole file (used for testers' labels). Never raises; False on failure."""
        try:
            with self._write:
                sha = None
                got, cur = self._send("GET", f"{self._url(path)}?ref={self.branch}", self._token, None,
                                      self.timeout)
                if got == 200:
                    sha = cur.get("sha")
                body = {"message": message, "branch": self.branch,
                        "content": base64.b64encode(text.encode()).decode()}
                if sha:
                    body["sha"] = sha
                status, _ = self._send("PUT", self._url(path), self._token, body, self.timeout)
                self.last_error = "" if status in (200, 201) else f"HTTP {status}"
                return status in (200, 201)
        except Exception as err:
            self.last_error = type(err).__name__
            return False

    def read_files(self, folder: str) -> dict[str, str]:
        """Every file directly under folder/, as {path: text}. Empty when the folder is missing."""
        status, tree = self._send("GET", f"{self.API}/repos/{self.repo}/git/trees/{self.branch}?recursive=1",
                                  self._token, None, self.timeout)
        if status != 200:
            if status in (404, 409):
                return {}
            raise RuntimeError(f"could not list the events repository (HTTP {status})")
        out = {}
        for item in tree.get("tree", []):
            p = item.get("path", "")
            if item.get("type") == "blob" and p.startswith(folder.rstrip("/") + "/") and p.count("/") == 1:
                got, blob = self._send("GET", f"{self.API}/repos/{self.repo}/git/blobs/{item['sha']}",
                                       self._token, None, self.timeout)
                if got == 200:
                    out[p] = base64.b64decode(blob.get("content", "")).decode()
        return out

    def read_all(self, since_day: str = "") -> list[dict]:
        """Every stored event, optionally only from sessions that started on or after since_day
        (YYYY-MM-DD). An empty or missing repository gives an empty list."""
        status, tree = self._send("GET", f"{self.API}/repos/{self.repo}/git/trees/{self.branch}?recursive=1",
                                  self._token, None, self.timeout)
        if status != 200:
            if status in (404, 409):
                return []
            raise RuntimeError(f"could not list the events repository (HTTP {status})")
        out = []
        for item in tree.get("tree", []):
            p = item.get("path", "")
            parts = p.split("/")
            if item.get("type") != "blob" or len(parts) != 3 or parts[0] != "sessions" \
                    or not p.endswith(".jsonl") or parts[1] < since_day:
                continue
            got, blob = self._send("GET", f"{self.API}/repos/{self.repo}/git/blobs/{item['sha']}",
                                   self._token, None, self.timeout)
            if got == 200:
                out += _parse(base64.b64decode(blob.get("content", "")).decode())
        return out


_DEFAULT: list[GitHubStore | None] = []
_DEFAULT_LOCK = threading.Lock()


def default_store() -> GitHubStore | None:
    """The private store from the environment (the app copies its Secrets there), built once."""
    with _DEFAULT_LOCK:
        if not _DEFAULT:
            _DEFAULT.append(GitHubStore.from_env())
        return _DEFAULT[0]
