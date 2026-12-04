from collections import deque

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


PALM_REQUEST_BODY_LIMIT = 8 * 1024 * 1024 + 64 * 1024


class PalmUploadLimitMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if (scope["type"] != "http" or scope["method"] != "POST"
                or scope["path"] not in {"/api/palmistry", "/api/palmistry/"}):
            await self.app(scope, receive, send)
            return

        response = JSONResponse({"detail": "Palm upload request is too large."}, status_code=413)
        for name, value in scope.get("headers", []):
            if name.lower() == b"content-length":
                try:
                    declared_length = int(value)
                except ValueError:
                    continue
                if declared_length > PALM_REQUEST_BODY_LIMIT:
                    await response(scope, receive, send)
                    return

        chunks = deque()
        size = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            size += len(message.get("body", b""))
            if size > PALM_REQUEST_BODY_LIMIT:
                await response(scope, receive, send)
                return
            if message.get("body") or not message.get("more_body", False):
                chunks.append(message)
            if not message.get("more_body", False):
                break

        async def replay():
            if chunks:
                return chunks.popleft()
            return await receive()

        await self.app(scope, replay, send)
