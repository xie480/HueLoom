"""Keep the local services alive while any HueLoom page or task needs them."""
import asyncio
from contextlib import asynccontextmanager
import logging
import time

from starlette.concurrency import run_in_threadpool

log = logging.getLogger("uvicorn.error")


class BrowserLifecycle:
    def __init__(self, local_idle, stop_comfy, grace=20, interval=2):
        self.local_idle = local_idle
        self.stop_comfy = stop_comfy
        self.grace = grace
        self.interval = interval
        self.tabs = 0
        self.http_active = 0
        self.last_left = None
        self.stopping = False
        self.server = None

    def opened(self):
        if self.stopping:
            return False
        self.tabs += 1
        self.last_left = None
        return True

    def closed(self):
        self.tabs -= 1
        if not self.tabs:
            self.last_left = time.monotonic()

    def ready(self):
        return (self.last_left is not None and not self.tabs and not self.http_active
                and not self.stopping and time.monotonic() - self.last_left >= self.grace)

    async def check(self):
        if not self.ready():
            return
        # Check the local queue, then gate new HTTP commands and tab registrations.
        # Recheck after taking the gate so a concurrent generate cannot slip in.
        if not await run_in_threadpool(self.local_idle) or not self.ready():
            return
        self.stopping = True
        try:
            if await run_in_threadpool(self.local_idle) and await run_in_threadpool(self.stop_comfy):
                log.info("Last HueLoom page closed; both services are idle, shutting down.")
                self.server.should_exit = True
                return
        except Exception:
            log.exception("Deferred automatic shutdown; service ownership or idle state not verified.")
        self.stopping = False

    async def watch(self):
        while not self.server.should_exit:
            await asyncio.sleep(self.interval)
            try:
                await self.check()
            except Exception:
                log.exception("Deferred automatic shutdown; local queue could not be verified.")

    @asynccontextmanager
    async def lifespan(self, _app):
        # API-only/embedded test clients never arm a background shutdown.
        if self.server is None:
            yield
            return
        monitor = asyncio.create_task(self.watch())
        try:
            yield
        finally:
            monitor.cancel()
            await asyncio.gather(monitor, return_exceptions=True)
