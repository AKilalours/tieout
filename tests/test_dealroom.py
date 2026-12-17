"""Deal room: current terms from a long thread, and a small context with reasons for what stayed out."""

from evals import dealroom
from tieout.dealroom.context import naive, own_words, pack, resolve
from tieout.dealroom.thread import build


def test_revised_terms_win_and_other_numbers_stay_out():
    t = build("d", ask=8_000_000, occupancy=0.96, seed=7)
    r = resolve(t.messages)
    for k, want in t.key.items():
        assert r["facts"][k]["value"] == want["value"], k
        assert r["facts"][k]["message"] == want["message"], k
    assert r["facts"]["asking_price"]["replaces"]  # the first ask was superseded, and it says so
    assert "names a number, but not on behalf of ownership" in r["dropped"].values()


def test_quoted_text_is_not_the_senders_own_words():
    body = "Thanks!\n\nOn Mon Nov 30, owner.rep wrote:\n> Ownership is asking $9,000,000"
    assert own_words(body) == "Thanks!"


def test_context_is_small_and_within_budget():
    t = build("d", ask=8_000_000, occupancy=0.96, seed=7)
    p = pack(t.messages, resolve(t.messages), budget=400)
    assert p["tokens"] <= 400 and p["tokens"] < p["full_thread_tokens"] / 5
    assert p["messages_in"] <= 4


def test_whole_thread_search_is_fooled_by_old_quotes_somewhere():
    wrong = 0
    for seed in range(20):
        t = build("d", ask=8_000_000, occupancy=0.96, seed=seed)
        b = naive(t.messages)
        wrong += any(b.get(k, {}).get("value") != v["value"] for k, v in t.key.items())
    assert wrong > 0


def test_eval_runs_on_the_deals(tmp_path, monkeypatch):
    from pathlib import Path
    if not Path("data/deals/index.json").exists():
        return
    monkeypatch.setattr(dealroom, "OUT", tmp_path / "dealroom.json")
    res = dealroom.main()
    assert res["agent_current_value_right"] >= res["baseline_current_value_right"]
