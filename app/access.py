"""One-time owner pairing and revocable local client keys."""

import hashlib
import secrets
from contextlib import closing
from datetime import UTC, datetime
from time import time

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import journal

router = APIRouter()
CLIENT_PATHS = {"/v1/models", "/v1/chat/completions", "/v1/chat/stream", "/v1/local-models"}


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def pair_code() -> str:
    code = secrets.token_urlsafe(32)
    with closing(journal.connect()) as db, db:
        db.execute("DELETE FROM credentials WHERE kind='pair'")
        db.execute(
            "INSERT INTO credentials VALUES (?,?,?,?,?,?)",
            (digest(code), "pair", "", time() + 300, "", ""),
        )
    return code


def cookie(request: Request) -> str:
    return f"northbeam_owner_{request.url.port or 80}"


def authorize(request: Request) -> None:
    path = request.url.path
    origin = request.headers.get("origin")
    if origin and origin != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "Use the gateway origin.")
    if path in {"/health", "/", "/access/pair", "/openapi.json", "/docs"} or path.startswith(
        "/static/"
    ):
        return
    header = request.headers.get("authorization", "")
    with closing(journal.connect()) as db:
        if not header:
            session = request.cookies.get(cookie(request), "")
            if db.execute(
                "SELECT 1 FROM credentials WHERE hash=? AND kind='owner' AND expires>?",
                (digest(session), time()),
            ).fetchone():
                return
        if path in CLIENT_PATHS and header.lower().startswith("bearer "):
            identity = db.execute(
                "SELECT id FROM credentials WHERE hash=? AND kind='client'", (digest(header[7:]),)
            ).fetchone()
            if identity:
                request.state.client_id = identity["id"]
                return
    raise HTTPException(
        401,
        "A valid Northbeam key or owner session is required.",
        headers={"WWW-Authenticate": "Bearer"},
    )


class Guard:
    """Check access before parsing request bodies. Keep streaming responses unbuffered."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)

        async def protected_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "no-referrer"
                headers["Content-Security-Policy"] = (
                    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                    "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
                )
            await send(message)

        try:
            await run_in_threadpool(authorize, request)
        except HTTPException as error:
            response = JSONResponse(
                {"detail": error.detail}, status_code=error.status_code, headers=error.headers
            )
            await response(scope, receive, protected_send)
            return
        await self.app(scope, receive, protected_send)


class Pair(BaseModel):
    code: str


class KeyName(BaseModel):
    name: str = Field(min_length=1, max_length=64, pattern=r"\S")


@router.post("/access/pair")
def pair(data: Pair, request: Request, response: Response) -> dict:
    token = secrets.token_urlsafe(32)
    lifetime = 30 * 86400
    with closing(journal.connect()) as db, db:
        used = db.execute(
            "DELETE FROM credentials WHERE kind='pair' AND hash=? AND expires>?",
            (digest(data.code), time()),
        )
        if not used.rowcount:
            raise HTTPException(401, "Invalid or expired pairing code.")
        db.execute("DELETE FROM credentials WHERE kind='owner'")
        db.execute(
            "INSERT INTO credentials VALUES (?,?,?,?,?,?)",
            (digest(token), "owner", "", time() + lifetime, "", ""),
        )
    response.set_cookie(
        cookie(request),
        token,
        max_age=lifetime,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
        path="/v1",
    )
    return {"paired": True}


@router.get("/v1/keys")
def keys(response: Response) -> list[dict]:
    response.headers["Cache-Control"] = "no-store"
    with closing(journal.connect()) as db:
        return [
            dict(row)
            for row in db.execute(
                "SELECT id,name,created FROM credentials WHERE kind='client' ORDER BY created DESC"
            )
        ]


@router.post("/v1/keys")
def create(data: KeyName, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    key = "nb_" + secrets.token_urlsafe(32)
    with closing(journal.connect()) as db, db:
        db.execute(
            "INSERT INTO credentials VALUES (?,?,?,?,?,?)",
            (
                digest(key),
                "client",
                data.name.strip(),
                0,
                secrets.token_hex(12),
                datetime.now(UTC).isoformat(),
            ),
        )
    return {"key": key}


@router.delete("/v1/keys/{identifier}", status_code=204)
def revoke(identifier: str) -> None:
    with closing(journal.connect()) as db, db:
        if not db.execute(
            "DELETE FROM credentials WHERE kind='client' AND id=?", (identifier,)
        ).rowcount:
            raise HTTPException(404, "Unknown key.")


if __name__ == "__main__":
    import argparse
    import webbrowser

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--open", action="store_true", help="Pair the default browser on native port 8000"
    )
    args = parser.parse_args()
    if args.open:
        webbrowser.open("http://127.0.0.1:8000/#pair=" + pair_code())
    else:
        print(pair_code())
