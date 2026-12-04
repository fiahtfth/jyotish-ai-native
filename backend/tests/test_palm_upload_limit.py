import asyncio
import json

import pytest
from starlette.requests import Request
from starlette.responses import Response

from app.palm_upload_limit import PALM_REQUEST_BODY_LIMIT, PalmUploadLimitMiddleware


def scope(path="/api/palmistry", method="POST", headers=()):
    return {"type": "http", "method": method, "path": path, "headers": list(headers)}


def run(app, request_scope, messages):
    sent = []
    consumed = []
    pending = iter(messages)

    async def receive():
        message = next(pending)
        consumed.append(message)
        return message

    async def send(message):
        sent.append(message)

    asyncio.run(PalmUploadLimitMiddleware(app)(request_scope, receive, send))
    return sent, consumed


async def forbidden_app(scope, receive, send):
    pytest.fail("Downstream called before rejecting upload")


@pytest.mark.parametrize("path", ["/api/palmistry", "/api/palmistry/"])
def test_declared_oversize_does_not_read_body(path):
    sent, consumed = run(forbidden_app, scope(path, headers=[
        (b"content-length", str(PALM_REQUEST_BODY_LIMIT + 1).encode()),
    ]), [])
    assert consumed == []
    assert sent[0]["status"] == 413
    assert json.loads(sent[1]["body"]) == {"detail": "Palm upload request is too large."}


@pytest.mark.parametrize("headers", [[], [(b"transfer-encoding", b"chunked")],
                                      [(b"content-length", b"1")]])
def test_streamed_oversize_stops_before_downstream(headers):
    messages = [
        {"type": "http.request", "body": b"x" * PALM_REQUEST_BODY_LIMIT, "more_body": True},
        {"type": "http.request", "body": b"x", "more_body": True},
        {"type": "http.request", "body": b"not read", "more_body": False},
    ]
    sent, consumed = run(forbidden_app, scope(headers=headers), messages)
    assert sent[0]["status"] == 413
    assert consumed == messages[:2]
    assert b"not read" not in sent[1]["body"]


@pytest.mark.parametrize("exact_limit", [False, True])
def test_multipart_passes_through_unchanged(exact_limit):
    prefix = (b"--palm\r\nContent-Disposition: form-data; name=\"image\"; "
              b"filename=\"palm.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n")
    suffix = b"\r\n--palm--\r\n"
    size = PALM_REQUEST_BODY_LIMIT - len(prefix) - len(suffix) if exact_limit else 5
    body = prefix + b"x" * size + suffix
    seen = []

    async def app(request_scope, receive, send):
        request = Request(request_scope, receive)
        async with request.form() as form:
            image = form["image"]
            seen.append((image.filename, await image.read()))
        await Response(status_code=204)(request_scope, receive, send)

    sent, consumed = run(app, scope(headers=[
        (b"content-type", b"multipart/form-data; boundary=palm"),
        (b"content-length", str(len(body)).encode()),
    ]), [
        {"type": "http.request", "body": body[:100], "more_body": True},
        {"type": "http.request", "body": body[100:], "more_body": False},
    ])
    assert sent[0]["status"] == 204
    assert seen == [("palm.jpg", body[len(prefix):-len(suffix)])]
    assert len(consumed) == 2


@pytest.mark.parametrize("path,method", [
    ("/api/other", "POST"), ("/api/palmistry/other", "POST"),
    ("/api/palmistry", "GET"),
])
def test_unrelated_requests_are_not_read_or_rejected(path, method):
    called = []

    async def app(request_scope, receive, send):
        called.append(request_scope)
        await Response(status_code=204)(request_scope, receive, send)

    request_scope = scope(path, method, [(b"content-length", b"999999999")])
    sent, consumed = run(app, request_scope, [])
    assert called == [request_scope]
    assert consumed == []
    assert sent[0]["status"] == 204


def test_disconnect_does_not_call_downstream_or_send_response():
    sent, consumed = run(forbidden_app, scope(), [
        {"type": "http.request", "body": b"partial", "more_body": True},
        {"type": "http.disconnect"},
    ])
    assert sent == []
    assert consumed[-1]["type"] == "http.disconnect"
