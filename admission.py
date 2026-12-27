"""Process-local HTTP backpressure. Never wait for a slot in a worker thread."""
from threading import BoundedSemaphore

from starlette.responses import JSONResponse


class AdmissionLimit:
    def __init__(self, app, limit=8):
        self.app = app
        self.slots = BoundedSemaphore(limit)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"].startswith("/static/"):
            return await self.app(scope, receive, send)
        if not self.slots.acquire(blocking=False):
            response = JSONResponse({"detail": "Server busy"}, status_code=503,
                                    headers={"Retry-After": "1"})
            return await response(scope, receive, send)
        try:
            await self.app(scope, receive, send)
        finally:
            self.slots.release()
