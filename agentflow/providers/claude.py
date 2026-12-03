"""Live mode: each agent node is one streamed Claude Messages API call."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import anthropic

from .base import AgentRequest, ProviderError
from .prompts import system_prompt, user_prompt


class ClaudeProvider:
    name = "claude"

    def __init__(self, model: str, effort: str = "medium", max_tokens: int = 4000, client: Any | None = None):
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        # The zero-argument client reads ANTHROPIC_API_KEY from the environment. The engine does its
        # own visible, per-node retries, so the SDK retries only once on its own.
        self.client = client or anthropic.AsyncAnthropic(max_retries=1, timeout=300.0)

    async def stream(self, req: AgentRequest) -> AsyncIterator[str]:
        try:
            async with self.client.beta.messages.stream(
                model=self.model,
                max_tokens=self.max_tokens,
                system=system_prompt(req),
                messages=[{"role": "user", "content": user_prompt(req)}],
                thinking={"type": "adaptive"},
                output_config={"effort": self.effort},
                # If the model declines a request, the API re-runs it on a fallback model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            ) as stream:
                async for text in stream.text_stream:
                    yield text
                final = await stream.get_final_message()
        except anthropic.AuthenticationError as exc:
            raise ProviderError("Anthropic API key is missing or invalid", retryable=False) from exc
        except anthropic.PermissionDeniedError as exc:
            raise ProviderError("this API key cannot use the configured model", retryable=False) from exc
        except anthropic.BadRequestError as exc:
            raise ProviderError(f"Anthropic API rejected the request: {exc.message}", retryable=False) from exc
        except anthropic.RateLimitError as exc:
            raise ProviderError("Anthropic API rate limit reached") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"Anthropic API error {exc.status_code}") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError("could not reach the Anthropic API") from exc

        if final.stop_reason == "refusal":
            raise ProviderError("the model declined this request", retryable=False)
