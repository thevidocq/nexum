"""The model's context window: the oldest tool results are shortened to fit; beyond that the run stops."""
import json
import uuid

import pytest

from app.ai import engine
from app.ai.providers import ProviderAccess
from app.models import AiRun


def provider(window: int) -> ProviderAccess:
    return ProviderAccess(uuid.uuid4(), "Local", "openai_compatible", "qwen3.5:9b", "http://ollama:11434/v1", None,
                          window, None)


def conversation() -> list[dict]:
    rows = [[f"value-{i}-{j}" for j in range(6)] for i in range(80)]
    results = [{"role": "tool", "tool_call_id": f"c{n}", "name": "query_source",
                "content": json.dumps({"step": n, "status": "ok", "columns": list("abcdef"), "row_count": 80,
                                       "rows": rows})} for n in range(2, 7)]
    return [{"role": "system", "content": "Instructions. " * 60}, {"role": "user", "content": "The alarm."}, *results]


async def test_the_oldest_results_are_shortened_the_instructions_and_latest_kept():
    runner = engine.Runner(AiRun(id=uuid.uuid4()))
    messages = conversation()
    system = messages[0]["content"]
    assert await runner._fit(provider(12000), messages, [], 8000) == 3000  # a reply takes at most a quarter
    assert messages[0]["content"] == system
    shortened = [json.loads(m["content"]) for m in messages if m.get("shortened")]
    assert [m["step"] for m in shortened] == sorted(runner.context_shortened) and shortened
    assert all(len(m["rows"]) == 3 and m["row_count"] == 80 for m in shortened)
    assert not messages[-1].get("shortened") and not messages[-2].get("shortened")  # the latest two kept whole
    assert runner._estimate(messages, []) <= int(12000 * engine.CONTEXT_USE) - 3000
    assert runner.context() == {"shortened": sorted(runner.context_shortened), "cut": False, "window": 12000}


async def test_a_conversation_that_does_not_fit_stops_the_run():
    runner = engine.Runner(AiRun(id=uuid.uuid4()))
    with pytest.raises(engine.AnalysisFailed) as exc:
        await runner._fit(provider(3000), conversation(), [], 8000)
    assert exc.value.code == "context_exceeded"


async def test_a_conversation_that_fits_is_left_alone():
    runner = engine.Runner(AiRun(id=uuid.uuid4()))
    messages = conversation()
    before = json.dumps(messages)
    assert await runner._fit(provider(200000), messages, [], 8000) == 8000
    assert json.dumps(messages) == before and runner.context() is None
