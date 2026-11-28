"""
title: Thinking
author: local_coding_harness
description: Per-chat switch. While on, the model thinks before it answers: better on hard questions, but on the local model a turn takes minutes instead of seconds.
version: 0.1.0
"""
from typing import Literal

from pydantic import BaseModel, Field

# The Qwen model cards' thinking-mode sampling. llama-server's own defaults are the
# non-thinking ones, so a turn with the switch off keeps those.
LOCAL_THINKING_SAMPLING = {
    "temperature": 1.0,
    "top_p": 0.95,
    "top_k": 20,
    "min_p": 0.0,
    "presence_penalty": 0.0,
}


def base_model_id(model: dict) -> str:
    """The id of the model that serves the request: a preset's base model, else the model itself."""
    return (model.get("info") or {}).get("base_model_id") or model.get("id", "")


def is_local(model: dict) -> bool:
    # llama-server reports the GGUF path as its model id; every other model is a cloud one.
    return base_model_id(model).endswith(".gguf")


class Filter:
    class Valves(BaseModel):
        openai_effort: Literal["none", "low", "medium", "high"] = Field(
            default="high", description="Reasoning effort for OpenAI models while the switch is on."
        )
        local_effort: Literal["", "low", "medium", "xhigh"] = Field(
            default="",
            description="Qwen3.8 only: reasoning_effort while the switch is on. Empty keeps the "
            "chat template's default. Leave empty for models without the setting (Qwen3.6).",
        )

    def __init__(self):
        self.valves = self.Valves()
        self.toggle = True  # shows a per-chat switch; the filter runs only while it is on

    def inlet(self, body: dict, __model__: dict) -> dict:
        if not is_local(__model__):
            # The OpenAI connection uses the Responses API, which takes `reasoning.effort`.
            # Nothing llama-specific may go there: OpenAI rejects unknown parameters.
            return {**body, "reasoning": {"effort": self.valves.openai_effort}}

        kwargs = {**(body.get("chat_template_kwargs") or {}), "enable_thinking": True}
        if self.valves.local_effort:
            kwargs["reasoning_effort"] = self.valves.local_effort
        return {**body, **LOCAL_THINKING_SAMPLING, "chat_template_kwargs": kwargs}
