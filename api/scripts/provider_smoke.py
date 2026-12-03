"""Check the model providers: the local ones always, the hosted ones only when asked (a paid request to each).

    cd api && uv run python scripts/provider_smoke.py
    cd api && uv run python scripts/provider_smoke.py --hosted     # with a model key (README, "The key")

Local: one embedding and one reranking, on this computer. --hosted: one schema-constrained request to each hosted
model Igneous uses (IGNEOUS_LLM_MODEL for answers, IGNEOUS_LLM_CHEAP_MODEL for high-volume checks), sent the way every
model call is (llm.structured), and two turns with a tool to IGNEOUS_LLM_MODEL, sent the way the research agent's turns
are (llm.agent_turn: a strict tool, the choice left to the model): one that calls the tool, then one that gets the
first turn back as it came, its thinking included, with the tool's result, and answers. A model that rejects the
request's shape (its effort setting, the JSON schema, the tool, the conversation handed back) fails here first. It
sends no record, only the instructions below. Exits non-zero if anything fails.
"""
import argparse

from igneous import llm
from igneous.config import settings
from igneous.providers import NO_KEY, embed, rerank, service

SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}, "word": {"type": "string"}},
    "required": ["ok", "word"],
    "additionalProperties": False,
}
TOOL = {"name": "record_word", "description": "Record one word.",
        "input_schema": {"type": "object", "properties": {"word": {"type": "string", "maxLength": 40}},
                         "required": ["word"]}}
AGENT = "Record the word you are given by calling the record_word tool once. Once it is recorded, reply: done."


def agent_turns() -> int:
    """The research agent's two turns: the tool called, then its result handed back. Returns how many failed."""
    history: list[dict] = [{"role": "user", "content": "Record the word 'igneous'."}]
    for step in ("calls the tool", "answers its result"):
        try:
            turn = llm.agent_turn(AGENT, history, [TOOL], max_tokens=4096)
        except llm.ProviderError as error:
            print(f"research agent's turn on {settings.llm_model} that {step}: FAILED: {error}")
            return 1
        calls = turn.tool_calls
        if not history[1:]:
            good = bool(calls) and calls[0]["name"] == "record_word" and \
                str(calls[0]["input"].get("word", "")).strip().lower() == "igneous"
        else:
            good = turn.stop_reason == "end_turn" and not calls
        print(f"research agent's turn on {settings.llm_model} that {step}: {'ok' if good else 'unexpected turn'} "
              f"(stop reason {turn.stop_reason}, calls {calls}, {turn.usage['input_tokens']} tokens in, "
              f"{turn.usage['output_tokens']} out)")
        if not good:
            return 1
        history += [{"role": "assistant", "content": turn.content},
                    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": c["id"], "content": "Recorded."}
                                                 for c in calls]}]
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--hosted", action="store_true", help="also make one paid request to each hosted model")
    args = parser.parse_args()

    vectors = embed(["Igneous provider smoke test."])
    scores = rerank("Igneous", ["Igneous provider smoke test.", "A different document."])
    print(f"local: {settings.embedding_model} embedded 1 text into {len(vectors[0])} dimensions; "
          f"{settings.reranker_model} scored {len(scores)} documents")

    if not args.hosted:
        print("hosted models not called. Re-run with --hosted and a model key to test them.")
        return
    if (where := service()) is None:
        raise SystemExit(f"--hosted requires a model key ({NO_KEY}); no hosted request was made.")
    print(f"hosted: {'Amazon Bedrock' if where == 'bedrock' else 'the Claude API'}")
    failed = 0
    for role, model in (("answers", settings.llm_model), ("checks", settings.llm_cheap_model)):
        try:
            out, usage = llm.structured("Reply in the JSON shape given.", "Set ok to true and word to 'igneous'.",
                                        SCHEMA, max_tokens=1024, model=model)
        except llm.ProviderError as error:
            failed += 1
            print(f"{role} model {model}: FAILED: {error}")
            continue
        good = out.get("ok") is True and str(out.get("word", "")).strip().lower() == "igneous"
        failed += not good
        print(f"{role} model {model}: {'ok' if good else 'unexpected answer'} {out} "
              f"({usage['input_tokens']} tokens in, {usage['output_tokens']} out)")
    failed += agent_turns()
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
