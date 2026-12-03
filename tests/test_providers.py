"""Demo provider content and the Claude provider against a fake SDK client (no network)."""

from types import SimpleNamespace as NS

import anthropic
import httpx2
import pytest
from conftest import run_async

from agentflow.providers.base import AgentRequest, ProviderError, Upstream
from agentflow.providers.claude import ClaudeProvider
from agentflow.providers.demo import DemoProvider, scripted_output, topic_of


def req(**kw):
    base = dict(
        run_id="r",
        node_id="n",
        label="Writer",
        role="writer",
        instructions="",
        workflow_input="Remote work and productivity",
        upstream=[],
        attempt=1,
        simulate_failures=0,
    )
    return AgentRequest(**{**base, **kw})


async def collect(provider, r):
    return "".join([c async for c in provider.stream(r)])


# ---------------------------------------------------------------- demo


def test_topic_extraction():
    assert topic_of("  Remote work\nmore detail") == "Remote work"
    assert topic_of("import os\nprint(1)") == "the submitted code"
    assert topic_of("x" * 200).endswith("...")
    assert topic_of("") == "the task"


def test_specialty_is_chosen_from_the_label():
    assert "Security review" in scripted_output(req(label="Security Reviewer", role="reviewer"))
    assert "Market analysis" in scripted_output(req(label="Market Analyst", role="analyst"))
    assert "Plan:" in scripted_output(req(label="Step one", role="planner"))
    assert "Remote work" in scripted_output(req(label="Anything", role="custom"))


def test_demo_streams_the_whole_text_in_chunks():
    r = req()
    chunks = run_async(_chunks(DemoProvider(delay_s=0), r))
    assert len(chunks) > 50
    assert "".join(chunks) == scripted_output(r)


async def _chunks(provider, r):
    return [c async for c in provider.stream(r)]


def test_demo_simulated_failures_then_success():
    provider = DemoProvider(delay_s=0)
    with pytest.raises(ProviderError, match="simulated"):
        run_async(collect(provider, req(simulate_failures=1, attempt=1)))
    assert run_async(collect(provider, req(simulate_failures=1, attempt=2)))


# ---------------------------------------------------------------- claude (fake client)


class FakeStream:
    def __init__(self, chunks, stop_reason="end_turn", error=None):
        self.chunks, self.stop_reason, self.error = chunks, stop_reason, error

    async def __aenter__(self):
        if self.error:
            raise self.error
        return self

    async def __aexit__(self, *exc):
        return False

    @property
    def text_stream(self):
        async def gen():
            for c in self.chunks:
                yield c

        return gen()

    async def get_final_message(self):
        return NS(stop_reason=self.stop_reason)


class FakeClient:
    def __init__(self, stream):
        self.calls = []
        self._stream = stream
        self.beta = NS(messages=NS(stream=self._make))

    def _make(self, **kwargs):
        self.calls.append(kwargs)
        return self._stream


def test_claude_streams_text_and_builds_prompts():
    client = FakeClient(FakeStream(["Hello ", "world"]))
    provider = ClaudeProvider("claude-opus-5-5", "medium", 2000, client=client)
    r = req(
        instructions="Keep it under 100 words.",
        upstream=[Upstream(label="Researcher", role="researcher", output="Fact A")],
    )
    assert run_async(collect(provider, r)) == "Hello world"
    call = client.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["max_tokens"] == 2000
    assert call["thinking"] == {"type": "adaptive"}
    assert call["output_config"] == {"effort": "medium"}
    assert call["fallbacks"] == "default"
    assert "writing agent" in call["system"] and "Keep it under 100 words." in call["system"]
    user = call["messages"][0]["content"]
    assert "<workflow_input>\nRemote work and productivity\n</workflow_input>" in user
    assert '<upstream_output agent="Researcher" role="researcher">\nFact A' in user


def test_claude_refusal_is_not_retryable():
    provider = ClaudeProvider("m", client=FakeClient(FakeStream(["no"], stop_reason="refusal")))
    with pytest.raises(ProviderError) as exc:
        run_async(collect(provider, req()))
    assert exc.value.retryable is False


def _api_error(cls, status):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls("error", response=httpx2.Response(status, request=request), body=None)


@pytest.mark.parametrize(
    "error,retryable",
    [
        (_api_error(anthropic.AuthenticationError, 401), False),
        (_api_error(anthropic.BadRequestError, 400), False),
        (_api_error(anthropic.RateLimitError, 429), True),
        (_api_error(anthropic.InternalServerError, 500), True),
        (anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com")), True),
    ],
)
def test_claude_errors_map_to_retryable_or_not(error, retryable):
    provider = ClaudeProvider("m", client=FakeClient(FakeStream([], error=error)))
    with pytest.raises(ProviderError) as exc:
        run_async(collect(provider, req()))
    assert exc.value.retryable is retryable
