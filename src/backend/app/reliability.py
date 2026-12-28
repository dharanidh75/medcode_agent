"""Bounded retries for inference and health probes only. Never replay writes."""

import asyncio
import logging
import random

import httpx

log = logging.getLogger(__name__)


async def request(client, config, method, url, **kwargs):
    for attempt in range(config.provider_attempts):
        last = attempt + 1 == config.provider_attempts
        delay = config.retry_delay * 2**attempt * random.uniform(0.75, 1.25)
        try:
            response = await client.request(method, url, **kwargs)
        except (httpx.ConnectError, httpx.TimeoutException, httpx.ReadError):
            if last:
                raise
        else:
            if last or response.status_code not in {408, 429, 500, 502, 503, 504}:
                return response
            after = response.headers.get("retry-after")
            if after is not None:
                if not after.isdecimal() or len(after) > 2 or int(after) > 5:
                    return response
                delay = max(delay, int(after))
        log.warning("provider_retry attempt=%d", attempt + 1)
        await asyncio.sleep(delay)
    raise ValueError("Invalid retry configuration")
