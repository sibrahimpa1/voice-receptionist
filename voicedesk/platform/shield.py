"""The outside of both web apps: a request size limit, security headers and no internals in an error answer."""
import json
import logging

log = logging.getLogger("http")
MAX_BODY = 256 * 1024
HEADERS = [(b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"DENY"), (b"referrer-policy", b"no-referrer"),
           (b"cache-control", b"no-store"), (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'"),
           (b"strict-transport-security", b"max-age=31536000")]


class TooLarge(Exception):
    pass


class Shield:
    def __init__(self, app, max_body=MAX_BODY):
        self.app, self.max_body = app, max_body

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        seen, started = 0, False
        docs = scope["path"] == "/docs"  # the interactive docs (demo mode only) load their own script

        async def limited():
            nonlocal seen
            m = await receive()
            seen += len(m.get("body", b""))
            if seen > self.max_body:
                raise TooLarge()
            return m

        async def headed(m):
            nonlocal started
            if m["type"] == "http.response.start":
                started = True
                m = dict(m, headers=list(m.get("headers", [])) + [h for h in HEADERS if not (docs and h[0] == b"content-security-policy")])
            await send(m)

        async def refuse(status, text):
            body = json.dumps({"detail": text}).encode()
            await headed({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"application/json"),
                                                                                       (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})

        size = dict(scope["headers"]).get(b"content-length", b"0")
        if not size.isdigit() or int(size) > self.max_body:
            return await refuse(413, "The request is too large.")
        try:
            await self.app(scope, limited, headed)
        except TooLarge:
            if not started:
                await refuse(413, "The request is too large.")
        except Exception as e:  # noqa: BLE001 - logged here, never shown to the caller
            log.exception("unhandled", extra={"ctx": {"path": scope["path"], "error": type(e).__name__}})
            if not started:
                await refuse(500, "Something went wrong.")
