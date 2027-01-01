"""Only locally installed, explicitly allowed Ollama models."""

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


def chat(model: str, task: TaskType, prompt: str) -> str:
    if model not in MODELS:
        raise LocalError("Unsupported local model.")
    body = {
        "model": model,
        "stream": False,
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
