import os
import socket
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app import access
from app.main import app
from app.transport import deliver


class TransportTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        database = patch("app.journal.DB", Path(directory.name) / "test.sqlite3")
        database.start()
        self.addCleanup(database.stop)

    def test_scenarios(self):
        import asyncio

        asyncio.run(self.run_cases())

    async def run_cases(self):
        import asyncio
        from contextlib import AsyncExitStack

        for mode, expected, counts in [
            ("refused", "ok", [0, 1]),
            ("disconnect", "outcome_unknown", [1, 0]),
            ("stall", "outcome_unknown", [1, 0]),
            ("reject", "http_error", [1, 0]),
            ("success", "ok", [1, 0]),
        ]:
            with self.subTest(mode=mode):
                async with AsyncExitStack() as stack:
                    seen = [0, 0]

                    async def handle(reader, writer, idx, behavior, counters):
                        try:
                            headers = await reader.readuntil(b"\r\n\r\n")
                            size = int(
                                headers.lower().split(b"content-length: ")[1].splitlines()[0]
                            )
                            await reader.readexactly(size)
                            counters[idx] += 1
                            if behavior == "stall":
                                await reader.read()
                            elif behavior != "disconnect":
                                status = b"403 Forbidden" if behavior == "reject" else b"200 OK"
                                writer.write(
                                    b"HTTP/1.1 " + status + b"\r\nContent-Length: 0\r\n\r\n"
                                )
                                await writer.drain()
                        finally:
                            writer.close()

                    ports = []
                    for i, action in enumerate([mode, "success"]):
                        if action == "refused":
                            sock = stack.enter_context(socket.socket())
                            sock.bind(("127.0.0.1", 0))
                            ports.append(sock.getsockname()[1])
                        else:
                            from functools import partial

                            listener = await asyncio.start_server(
                                partial(handle, idx=i, behavior=action, counters=seen),
                                "127.0.0.1",
                                0,
                            )
                            await stack.enter_async_context(listener)
                            ports.append(listener.sockets[0].getsockname()[1])
                    result = await deliver(ports, {"prompt": "test"}, attempt=0.25, total=5)
                    print(mode, result.state, seen)
                    self.assertEqual((result.state, seen), (expected, counts))
                    self.assertEqual(result.attempts, 2 if mode == "refused" else 1)
                    if mode == "stall":
                        with patch.dict(os.environ, NORTHBEAM_TEST_PORTS=",".join(map(str, ports))):
                            async with httpx.AsyncClient(
                                transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
                            ) as client:
                                await client.post("/access/pair", json={"code": access.pair_code()})
                                r = await client.post("/v1/transport-check")
                                self.assertEqual(r.json()["state"], "outcome_unknown")
                                self.assertEqual(seen, [2, 0])

    def test_disabled(self):
        with patch.dict(os.environ, NORTHBEAM_TEST_PORTS=""):
            client = TestClient(app, base_url="http://127.0.0.1")
            client.post("/access/pair", json={"code": access.pair_code()})
            self.assertEqual(client.post("/v1/transport-check").status_code, 503)
