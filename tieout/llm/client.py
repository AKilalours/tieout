"""One client for every model call, against any OpenAI-compatible chat endpoint.

Modes (env TIEOUT_LLM_MODE):
  replay  (default) answer from evals/recordings; a missing recording is an error, so CI is exact
  record  call the model and save every answer, so CI can replay exactly what it said
  live    call the model, save nothing
  off     no model: callers fall back to rules and say so

Settings: LLM_BASE_URL (e.g. http://localhost:11434/v1 for Ollama), LLM_MODEL, LLM_API_KEY.
Every call is traced (agent, tokens, seconds, cache hit) for the cost and speed reports.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

RECORDINGS = Path(os.environ.get("TIEOUT_RECORDINGS", "evals/recordings"))


class LLMError(RuntimeError):
    pass


@dataclass(frozen=True)
class ModelConfig:
    base_url: str
    model: str
    api_key: str = ""
    # Price per million tokens, for the cost report. 0 for local models.
    usd_per_m_input: float = 0.0
    usd_per_m_output: float = 0.0

    @classmethod
    def from_env(cls) -> ModelConfig:
        return cls(base_url=os.environ.get("LLM_BASE_URL", "http://localhost:11434/v1"),
                   model=os.environ.get("LLM_MODEL", "qwen2.5:7b"),
                   api_key=os.environ.get("LLM_API_KEY", ""),
                   usd_per_m_input=float(os.environ.get("LLM_USD_PER_M_INPUT", 0)),
                   usd_per_m_output=float(os.environ.get("LLM_USD_PER_M_OUTPUT", 0)))


@dataclass
class Call:
    agent: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    seconds: float
    replayed: bool
    ok: bool


@dataclass
class LLM:
    config: ModelConfig = field(default_factory=ModelConfig.from_env)
    mode: str = field(default_factory=lambda: os.environ.get("TIEOUT_LLM_MODE", "replay"))
    trace: list[Call] = field(default_factory=list)

    @property
    def enabled(self) -> bool:
        return self.mode != "off"

    def _key(self, messages: list[dict], json_mode: bool) -> str:
        blob = json.dumps({"model": self.config.model, "messages": messages, "json": json_mode},
                          sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()[:24]

    def chat(self, agent: str, messages: list[dict], json_mode: bool = False,
             temperature: float = 0.0, max_tokens: int = 800) -> str:
        if not self.enabled:
            raise LLMError("model calls are off")
        key = self._key(messages, json_mode)
        rec = RECORDINGS / self.config.model.replace("/", "_").replace(":", "_") / f"{key}.json"
        t0 = time.time()
        # record mode reuses what it already saved, so an interrupted run resumes instead of
        # paying for every call again.
        if self.mode == "replay" or (self.mode == "record" and rec.exists()):
            if not rec.exists():
                raise LLMError(f"no recording for {agent} ({rec.name}); run with TIEOUT_LLM_MODE=record")
            data = json.loads(rec.read_text())
            self.trace.append(Call(agent, self.config.model, data["usage"].get("prompt_tokens", 0),
                                   data["usage"].get("completion_tokens", 0), data["seconds"], True,
                                   True))
            return data["content"]
        body = {"model": self.config.model, "messages": messages, "temperature": temperature,
                "max_tokens": max_tokens}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        req = urllib.request.Request(
            self.config.base_url.rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json",
                     **({"Authorization": f"Bearer {self.config.api_key}"} if self.config.api_key else {})})
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                out = json.loads(resp.read())
        except (urllib.error.URLError, TimeoutError) as e:
            self.trace.append(Call(agent, self.config.model, 0, 0, time.time() - t0, False, False))
            raise LLMError(f"model call failed: {e}") from e
        content = out["choices"][0]["message"]["content"] or ""
        usage = out.get("usage") or {}
        secs = time.time() - t0
        self.trace.append(Call(agent, self.config.model, usage.get("prompt_tokens", 0),
                               usage.get("completion_tokens", 0), secs, False, True))
        if self.mode == "record":
            rec.parent.mkdir(parents=True, exist_ok=True)
            rec.write_text(json.dumps({"agent": agent, "messages": messages, "content": content,
                                       "usage": usage, "seconds": round(secs, 3)}, indent=2))
        return content

    def chat_json(self, agent: str, messages: list[dict], retries: int = 1, **kw) -> dict:
        """JSON answers, with one corrective retry that tells the model what was wrong."""
        msgs = list(messages)
        for attempt in range(retries + 1):
            text = self.chat(agent, msgs, json_mode=True, **kw)
            try:
                return json.loads(_strip_fences(text))
            except json.JSONDecodeError as e:
                if attempt == retries:
                    raise LLMError(f"{agent}: not JSON after {retries + 1} tries") from e
                msgs = msgs + [{"role": "assistant", "content": text},
                               {"role": "user", "content": f"That was not valid JSON ({e}). "
                                                           "Reply with the JSON object only."}]
        raise AssertionError("unreachable")

    def usage(self) -> dict:
        p = sum(c.prompt_tokens for c in self.trace)
        c = sum(c.completion_tokens for c in self.trace)
        return {"calls": len(self.trace), "prompt_tokens": p, "completion_tokens": c,
                "seconds": round(sum(x.seconds for x in self.trace), 2),
                "usd": round(p / 1e6 * self.config.usd_per_m_input
                             + c / 1e6 * self.config.usd_per_m_output, 4),
                "by_agent": _by_agent(self.trace)}


def _by_agent(trace: list[Call]) -> dict:
    out: dict[str, dict] = {}
    for c in trace:
        a = out.setdefault(c.agent, {"calls": 0, "tokens": 0, "seconds": 0.0})
        a["calls"] += 1
        a["tokens"] += c.prompt_tokens + c.completion_tokens
        a["seconds"] = round(a["seconds"] + c.seconds, 3)
    return out


def _strip_fences(t: str) -> str:
    t = t.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t
        t = t.rsplit("```", 1)[0]
    return t.strip()


class FakeLLM(LLM):
    """For tests: answers from a function, records the trace like the real client."""

    def __init__(self, answer):
        super().__init__(config=ModelConfig("http://fake", "fake"), mode="live")
        self._answer = answer

    def chat(self, agent, messages, json_mode=False, **kw):
        out = self._answer(agent, messages)
        self.trace.append(Call(agent, "fake", 100, 50, 0.01, False, True))
        return out if isinstance(out, str) else json.dumps(out)
