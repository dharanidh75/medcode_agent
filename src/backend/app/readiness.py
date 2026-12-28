"""Short-lived, single-flight dependency checks with no inference or patient reads."""

import asyncio
from shutil import which
from time import monotonic

import httpx

from .errors import ServiceError


class Readiness:
    def __init__(self, storage, providers, config):
        self.storage = storage
        self.providers = providers
        self.config = config
        self.lock = asyncio.Lock()
        self.until = 0.0
        self.ready = False

    async def check(self):
        async with self.lock:
            if monotonic() < self.until:
                return self.ready
            self.ready = False
            if (
                self.config.groq_key
                and self.config.model_url
                and self.config.model
                and all(which(tool) for tool in ("pdftoppm", "pdfinfo", "tesseract"))
            ):
                try:
                    self.ready = await asyncio.wait_for(self._probe(), timeout=5)
                except (httpx.HTTPError, TimeoutError, ServiceError, ValueError):
                    self.ready = False
            self.until = monotonic() + 10
            return self.ready

    async def _probe(self):
        results = await asyncio.gather(
            self.storage.schema_ready(),
            self.providers.model_ready(),
            return_exceptions=True,
        )
        return all(result is True for result in results)
