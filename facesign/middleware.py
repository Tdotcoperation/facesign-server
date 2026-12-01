"""Bound input before parsing and prevent capability/image disclosure in errors."""
import asyncio
from starlette.responses import JSONResponse
from .storage import limit


class SafetyMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        host = (scope.get("client") or ("unknown",))[0]
        path = scope["path"]
        if not limit("ip:"+host, 300):
            return await JSONResponse({"detail": "요청이 너무 많습니다. 잠시 후 다시 시도해 주세요."}, status_code=429)(scope, receive, send)
        if scope.get("scheme") != "https" and host not in ("127.0.0.1", "::1"):
            return await JSONResponse({"detail": "외부 연결에는 HTTPS를 사용해 주세요."}, status_code=403)(scope, receive, send)
        if scope["method"] in ("POST", "PUT", "PATCH"):
            max_size = 3_000_000 if path in ("/v1/flow/frame", "/v1/authenticate/image") else 32_768
            try:
                if int(headers.get(b"content-length", b"0")) > max_size:
                    raise ValueError()
                content = bytearray()
                while True:
                    message = await asyncio.wait_for(receive(), timeout=10)
                    if message["type"] == "http.disconnect":
                        return
                    content.extend(message.get("body", b""))
                    if len(content) > max_size:
                        raise ValueError()
                    if not message.get("more_body", False):
                        break
            except ValueError:
                return await JSONResponse({"detail": "요청 크기가 너무 큽니다."}, status_code=413)(scope, receive, send)
            except asyncio.TimeoutError:
                return await JSONResponse({"detail": "요청 시간이 초과되었습니다."}, status_code=408)(scope, receive, send)
            delivered = False
            original_receive = receive
            async def bounded_receive():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": bytes(content), "more_body": False}
                return await original_receive()
            receive = bounded_receive
        async def secure_send(message):
            if message["type"] == "http.response.start":
                extra = [(b"cache-control", b"no-store"), (b"referrer-policy", b"no-referrer"), (b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"DENY"), (b"permissions-policy", b"camera=(self), microphone=(), geolocation=()")]
                if scope.get("scheme") == "https":
                    extra.append((b"strict-transport-security", b"max-age=31536000"))
                message["headers"] = [(k, v) for k, v in message.get("headers", []) if k.lower() not in {k for k, _ in extra}] + extra
            await send(message)
        await self.app(scope, receive, secure_send)
