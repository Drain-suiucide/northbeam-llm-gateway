"""Only locally installed, explicitly allowed Ollama models."""

import json
import re
from collections.abc import AsyncGenerator

import httpx

from app.schemas import TaskType

URL = "http://127.0.0.1:11434/api"
MODELS = ("llama3.2:3b", "llama3.1:8b")


class LocalError(Exception):
    pass


def available() -> list[str]:
    try:
        response = httpx.get(f"{URL}/tags", timeout=2, trust_env=False)
        response.raise_for_status()
        installed = {item["name"] for item in response.json()["models"]}
        return [model for model in MODELS if model in installed]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return []


def request_body(model: str, task: TaskType, prompt: str, stream: bool) -> dict[str, object]:
    if model not in MODELS:
        raise LocalError("Unsupported local model.")
    return {
        "model": model,
        "stream": stream,
        "messages": [
            {
                "role": "system",
                "content": f"Task: {task.value}. Be concise. Reply in the user's language.",
            },
            {"role": "user", "content": prompt},
        ],
        "options": {"num_ctx": 4096, "num_predict": 512},
        "keep_alive": "2m",
    }


def chat(model: str, task: TaskType, prompt: str) -> str:
    body = request_body(model, task, prompt, False)
    try:
        response = httpx.post(
            f"{URL}/chat", json=body, timeout=httpx.Timeout(180, connect=3), trust_env=False
        )
        response.raise_for_status()
        answer = response.json()["message"]["content"]
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError
        return answer.strip()
    except httpx.TimeoutException as exc:
        raise LocalError("Ollama timed out. Try a shorter prompt or the smaller model.") from exc
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise LocalError(
            "Local generation failed. Check Ollama, the installed model and available memory."
        ) from exc


def choose(task: TaskType, prompt: str, installed: list[str]) -> tuple[str, str]:
    """Estimate workload from the redacted input without another model call."""
    if not installed:
        raise LocalError("No supported model available. Start Ollama and check installed models.")
    if len(installed) == 1:
        return installed[0], "Auto: only one local model available."

    small, large = MODELS
    if (
        re.search(
            r"\b(?:compar\w*|analy[sz]\w*|debug\w*|refactor\w*|implement\w*|"
            r"derive|prove|justify|trade[- ]?offs?|step[- ]by[- ]step|"
            r"сравн\w*|(?:про)?анализ\w*|разбер\w*|обосну\w*|докажи\w*|"
            r"реализу\w*|оптимизиру\w*|спроектиру\w*|пошагов\w*|"
            r"напиши (?:код|функци\w*|программ\w*|скрипт)|исправь ошибк\w*)\b",
            prompt,
            re.IGNORECASE,
        )
        or "\x60\x60\x60" in prompt
    ):
        return large, "Auto: analysis, reasoning or code requested."
    if (
        len(re.findall(r"\?+", prompt)) >= 2
        or len(re.findall(r"(?m)^\s*(?:[-*]|\d+[.)])\s+", prompt)) >= 3
    ):
        return large, "Auto: multiple questions or listed requirements."
    limit = 1200 if task in (TaskType.classify, TaskType.summarize) else 600
    if len(prompt.strip()) >= limit:
        return large, f"Auto: long {task.value} input ({limit}+ characters)."
    return small, f"Auto: short {task.value} task with no complex instructions."


async def stream_chat(model: str, task: TaskType, prompt: str) -> AsyncGenerator[str, None]:
    body = request_body(model, task, prompt, True)
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(180, connect=3), trust_env=False
        ) as client:
            async with client.stream("POST", f"{URL}/chat", json=body) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    event = json.loads(line)
                    if not isinstance(event, dict) or "error" in event:
                        raise ValueError
                    content = event["message"]["content"]
                    if not isinstance(content, str):
                        raise ValueError
                    if content:
                        yield content
                    if event.get("done") is True:
                        return
    except httpx.TimeoutException as exc:
        raise LocalError("Ollama timed out.") from exc
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise LocalError("Generation failed. Check Ollama and available memory.") from exc
    raise LocalError("Ollama closed the connection before completing the answer.")
