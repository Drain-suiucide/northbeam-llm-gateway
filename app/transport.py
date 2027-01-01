"""One POST per eligible loopback endpoint. Never replay ambiguous writes."""

import asyncio
from dataclasses import dataclass
from typing import Literal

import httpx


@dataclass(frozen=True)
class Result:
    state: Literal["ok", "outcome_unknown", "unavailable", "http_error"]
    attempts: int
    detail: str


async def deliver(
    ports: list[int], body: dict[str, str], *, attempt: float = 1, total: float = 5
) -> Result:
    deadline = asyncio.get_running_loop().time() + total
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
        for index, port in enumerate(ports):
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                return Result("unavailable", index, "deadline exhausted")
            try:
                async with asyncio.timeout(min(attempt, remaining)):
                    response = await client.post(
                        f"http://127.0.0.1:{port}/infer",
                        json=body,
                        timeout=httpx.Timeout(None, connect=min(attempt, remaining) * 0.8),
                    )
            except (httpx.ConnectError, httpx.ConnectTimeout):
                continue
            except (TimeoutError, httpx.TransportError) as exc:
                return Result("outcome_unknown", index + 1, type(exc).__name__)
            if response.is_success:
                return Result("ok", index + 1, str(response.status_code))
            return Result("http_error", index + 1, str(response.status_code))
    return Result("unavailable", len(ports), "no reachable provider")
