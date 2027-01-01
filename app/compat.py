"""Text-only Chat Completions compatibility for local models."""

import json
from collections.abc import AsyncIterator
from time import time
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas import ChatInput, ChatRequest, GatewayResponse, TaskType


class Message(BaseModel):
    role: Literal["user", "assistant", "system", "developer"]
    content: str


class Completion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: Literal["auto", "llama3.2:3b", "llama3.1:8b"]
    messages: list[Message] = Field(min_length=1)
    stream: bool = False
    stream_options: dict[Literal["include_usage"], bool] | None = None
    temperature: float | None = Field(None, ge=0, le=2)
    top_p: float | None = Field(None, ge=0, le=1)
    max_tokens: int | None = Field(None, ge=1, le=4096)
    max_completion_tokens: int | None = Field(None, ge=1, le=4096)
    user: str | None = Field(None, max_length=110)
    n: Literal[1] = 1

    @model_validator(mode="after")
    def validate_chat(self) -> "Completion":
        if self.max_tokens and self.max_completion_tokens:
            raise ValueError("Supply only one token limit.")
        if not any(m.role == "user" and m.content.strip() for m in self.messages):
            raise ValueError("Include a user message.")
        if sum(len(m.content) for m in self.messages) > 20000:
            raise ValueError("Conversation exceeds 20000 characters.")
        return self

    def request(self) -> ChatRequest:
        messages = [
            {"role": "system" if m.role == "developer" else m.role, "content": m.content}
            for m in self.messages
        ]
        options: dict[str, int | float] = {
            "num_ctx": 4096,
            "num_predict": self.max_completion_tokens or self.max_tokens or 512,
        }
        if self.temperature is not None:
            options["temperature"] = self.temperature
        if self.top_p is not None:
            options["top_p"] = self.top_p
        latest = next(
            m.content for m in reversed(self.messages) if m.role == "user" and m.content.strip()
        )
        return ChatRequest(
            project="chat-api",
            user_id="api:" + (self.user or "local"),
            task=TaskType.answer,
            model=self.model,
            prompt=latest,
            chat=ChatInput(messages=messages, options=options),
        )


def models(installed: list[str]) -> dict:
    names = ["auto", *installed] if installed else []
    return {
        "object": "list",
        "data": [
            {"id": name, "object": "model", "created": 0, "owned_by": "northbeam"} for name in names
        ],
    }


def counts(usage: dict | None) -> dict | None:
    if not usage:
        return None
    return {
        "prompt_tokens": usage["input_tokens"],
        "completion_tokens": usage["output_tokens"],
        "total_tokens": usage["input_tokens"] + usage["output_tokens"],
    }


def completion(result: GatewayResponse) -> dict:
    return {
        "id": "chatcmpl-" + result.request_id,
        "object": "chat.completion",
        "usage": counts(result.usage.model_dump() if result.usage else None),
        "created": int(time()),
        "model": result.model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": result.answer},
                "finish_reason": result.finish_reason,
            }
        ],
    }


async def sse(events: AsyncIterator[dict], include_usage: bool = False) -> AsyncIterator[str]:
    base = {
        "id": "chatcmpl-" + uuid4().hex,
        "object": "chat.completion.chunk",
        "created": int(time()),
    }
    model = ""
    started = False

    def chunk(delta: dict, finish: str | None = None) -> str:
        data = {
            **base,
            "model": model,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
        }
        return "data: " + json.dumps(data, ensure_ascii=False) + "\n\n"

    async for event in events:
        if "model" in event:
            model = event["model"]
            continue
        if "error" in event:
            yield (
                "data: "
                + json.dumps({"error": {"message": event["error"], "type": "server_error"}})
                + "\n\n"
            )
            return
        if not started:
            if "result" in event:
                model = event["result"]["model"]
            yield chunk({"role": "assistant"})
            started = True
        if "delta" in event:
            yield chunk({"content": event["delta"]})
        elif "result" in event:
            if event["result"]["cache_hit"]:
                yield chunk({"content": event["result"]["answer"]})
            yield chunk({}, event["result"]["finish_reason"])
            if include_usage:
                summary = {
                    **base,
                    "model": model,
                    "choices": [],
                    "usage": counts(event["result"]["usage"]),
                }
                yield "data: " + json.dumps(summary) + "\n\n"
            yield "data: [DONE]\n\n"
            return
