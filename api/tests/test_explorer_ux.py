"""Explorer search ranking and node-summary grounding/fallback. Synthetic data only."""
from igneous.graph import summary
from igneous.graph.find import match_quality


def test_match_quality_orders_exact_prefix_word_substring():
    q = "ann"
    scores = [match_quality(q, n) for n in ("Ann", "Ann Lee", "Mary Ann", "Joanne", "Zed")]
    assert scores == sorted(scores, reverse=True)
    assert scores[0] == 1.0 and scores[-1] == 0.0
    assert match_quality("lee ann", "Ann Lee") == 0.7  # every query word starts a word


def test_match_quality_ignores_case_and_blank():
    assert match_quality("PROJECT x", "project x") == 1.0
    assert match_quality("", "x") == 0.0 and match_quality("x", "") == 0.0


def facts(sources=("email",)):
    return {
        "node": {"id": 1, "type": "Person", "name": "Ada Example", "key": "ada@example.test"},
        "stats": {"messages": 40, "first": "2001-01-05T00:00:00", "last": "2001-06-01T00:00:00", "recent": 3,
                  "sources": list(sources)},
        "connections": [
            {"id": 2, "name": "Bo Sample", "type": "Person", "category": "People", "count": 12, "last": None,
             "kind": "person", "why": "12 messages together, last Jun 2001", "sources": ["email"]},
            {"id": 3, "name": "Secret Chat", "type": "Thread", "category": "Groups", "count": 5, "last": None,
             "kind": "thread", "why": "5 messages in it, last Jun 2001", "sources": ["imessage"]},
        ],
    }


def test_prompt_withholds_details_for_sources_not_opted_in():
    prompt, used = summary.prompt_for(facts(), frozenset({"email"}), [], {1, 2, 3})
    assert "Bo Sample" in prompt
    assert "Secret Chat" not in prompt and "1 other thread connection" in prompt
    assert used == []
    none_allowed, _ = summary.prompt_for(facts(), frozenset(), [], {1, 2, 3})
    assert "Bo Sample" not in none_allowed
    # A connection the model policy doesn't let it name is a count, whatever its sources.
    unnamed, _ = summary.prompt_for(facts(), frozenset({"email", "imessage"}), [], {1})
    assert "Bo Sample" not in unnamed and "1 other person connection" in unnamed


def test_prompt_includes_only_supplied_snippets_and_reports_their_sources():
    snip = [{"id": 77, "occurred_at": None, "title": "Quarterly forecast"}]
    prompt, used = summary.prompt_for(facts(), frozenset({"email"}), snip, {1, 2})
    assert "Quarterly forecast" in prompt and used == [77]


def test_fallback_is_plain_language_with_names_not_ids():
    text = summary.fallback(facts())
    assert "Ada Example" in text and "Bo Sample" in text and "Secret Chat" in text
    assert "Bo Sample (12)" in text and "id=" not in text and "node" not in text.lower()
    empty = {**facts(), "connections": [], "stats": {}}
    assert "no messages" in summary.fallback(empty)


def test_your_own_summary_is_written_to_you():
    you = facts()
    you["node"] = {**you["node"], "key": "me", "you": True}
    assert summary.fallback(you) == ('You appear in 40 messages, from Jan 2001 to Jun 2001. You talk most with Bo '
                                     'Sample (12). Your busiest group conversation is "Secret Chat".')
    prompt, _used = summary.prompt_for(you, frozenset({"email"}), [], {1, 2})
    assert prompt.startswith("Item: you (the person whose graph this is)") and "Ada Example" not in prompt
    # On someone else's panel, you are "you" too, never named.
    theirs = facts()
    theirs["connections"][0] = {**theirs["connections"][0], "you": True}
    assert "They talk most with you (12)." in summary.fallback(theirs)
    prompt = summary.prompt_for(theirs, frozenset({"email"}), [], {1, 2})[0]
    assert "- you: 12 messages together" in prompt and "Bo Sample" not in prompt


def test_the_model_writes_to_you_and_ranks_only_what_the_facts_rank(db, monkeypatch):
    """Read by the model, the student's summaries named her in the third person ("a central contact for Mira
    Castellanos") and ranked a colleague among her contacts from that colleague's own counts ("Priya Raman has been
    your most frequent contact": third, by messages), and read "none in the last 30 days" against no day (#350). The
    prompt names you only as "you", gives no count relative to a day it doesn't state, and its instructions say who
    reads the note and that a count with you is no rank. A stand-in writes as the model did: about you as the prompt
    names you, and ranking whoever the prompt lists first."""
    sent = []

    def model(system, user):
        sent.append((system, user))
        first = user.splitlines()[2].removeprefix("- ").split(":")[0].removeprefix("Person ")
        return f"Ada Example's most frequent contact is {first}." if "rank" not in system else f"Ada writes with {first}."

    theirs = facts()
    theirs["connections"][0] = {**theirs["connections"][0], "name": "Mo Self", "you": True}
    named(monkeypatch)
    monkeypatch.setattr(summary, "gather", lambda s, n: theirs)
    monkeypatch.setattr(summary, "snippets", lambda s, n, src: [])
    monkeypatch.setattr(summary.settings, "llm_enabled", True)
    monkeypatch.setattr(summary.settings, "llm_sources", "email")
    out = summary.summarize(db, 1, model=model)
    ((system, user),) = sent
    assert out["summary"] == "Ada writes with you." and "Mo Self" not in user
    assert 'call them "you", never by name' in system and "where they rank among your contacts" in system
    assert "last 30 days" not in user and user.splitlines()[1] == "Messages: 40, from Jan 2001 to Jun 2001"


def named(monkeypatch):
    """The model policy lets every node in facts() be named (it has no records in the test database)."""
    from igneous import llm

    monkeypatch.setattr(llm, "visible_nodes", lambda s, ids, sources=None: set(ids) if sources else set())


def run(db, monkeypatch, *, enabled, sources, model):
    named(monkeypatch)
    monkeypatch.setattr(summary, "gather", lambda s, n: facts())
    monkeypatch.setattr(summary, "snippets", lambda s, n, src: [])
    monkeypatch.setattr(summary.settings, "llm_enabled", enabled)
    monkeypatch.setattr(summary.settings, "llm_sources", sources)
    return summary.summarize(db, 1, model=model)


def test_summary_falls_back_when_model_disabled_or_source_not_opted_in(db, monkeypatch):
    def boom(*a):
        raise AssertionError("model must not be called")

    off = run(db, monkeypatch, enabled=False, sources="email", model=boom)
    assert off["generated_by"] == "fallback" and "Ada Example" in off["summary"]
    unopted = run(db, monkeypatch, enabled=True, sources="", model=boom)
    assert unopted["generated_by"] == "fallback"
    assert [h["name"] for h in unopted["highlights"]] == ["Bo Sample", "Secret Chat"]
    assert set(unopted["highlights"][0]) == {"id", "name", "type", "category", "why"}


def test_summary_falls_back_when_model_errors(db, monkeypatch):
    def fail(*a):
        raise RuntimeError("bedrock down")

    out = run(db, monkeypatch, enabled=True, sources="email", model=fail)
    assert out["generated_by"] == "fallback" and out["summary"]


def test_summary_uses_model_and_caches_it(db, monkeypatch):
    calls = []

    def model(system, user):
        calls.append(user)
        return "Ada talks mostly with Bo Sample."

    named(monkeypatch)
    monkeypatch.setattr(summary, "gather", lambda s, n: facts())
    monkeypatch.setattr(summary, "snippets", lambda s, n, src: [])
    monkeypatch.setattr(summary.settings, "llm_enabled", True)
    monkeypatch.setattr(summary.settings, "llm_sources", "email")
    first = summary.summarize(db, 1, model=model)
    second = summary.summarize(db, 1, model=model)
    assert first["generated_by"] == second["generated_by"] == "model"
    assert first["summary"] == "Ada talks mostly with Bo Sample." and len(calls) == 1


def test_routes_are_registered():
    from igneous.main import app

    paths = app.openapi()["paths"]
    assert "get" in paths["/graph/find"] and "get" in paths["/graph/node/{node_id}/summary"]
