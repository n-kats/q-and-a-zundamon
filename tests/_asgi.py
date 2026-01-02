from __future__ import annotations

from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from starlette.types import Message, Receive, Scope, Send


async def asgi_request(
    app: Callable[[Scope, Receive, Send], Awaitable[None]],
    *,
    method: str,
    url: str,
    headers: list[tuple[bytes, bytes]] | None = None,
    body: bytes = b"",
) -> tuple[int, dict[str, str], bytes]:
    split = urlsplit(url)
    path = split.path or "/"
    query_string = (split.query or "").encode("ascii")

    headers = headers or []
    messages: list[Message] = [
        {"type": "http.request", "body": body, "more_body": False},
        {"type": "http.request", "body": b"", "more_body": False},
    ]
    response_status: int | None = None
    response_headers: dict[str, str] = {}
    body_parts: list[bytes] = []

    async def receive() -> Message:
        return messages.pop(0) if messages else {"type": "http.disconnect"}

    async def send(message: Message) -> None:
        nonlocal response_status, response_headers
        if message["type"] == "http.response.start":
            response_status = int(message["status"])
            response_headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in message.get("headers", [])}
        elif message["type"] == "http.response.body":
            body_parts.append(message.get("body", b""))

    scope: Scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": query_string,
        "headers": headers,
        "client": ("testclient", 123),
        "server": ("testserver", 80),
        "state": {},
    }

    await app(scope, receive, send)
    assert response_status is not None
    return response_status, response_headers, b"".join(body_parts)
