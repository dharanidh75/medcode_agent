from .errors import ServiceError
from .prompts import SYSTEM_PROMPT
from .reliability import request
from .schemas import Extraction, Match


class Providers:
    def __init__(self, http, config):
        self.http = http
        self.config = config
        self.headers = {"ngrok-skip-browser-warning": "1"}

    async def check(self):
        if not self.config.groq_key or not self.config.model_url:
            raise ServiceError(503, "Coding providers are not configured")
        response = await request(
            self.http,
            self.config,
            "GET",
            self.config.model_url + "/health",
            headers=self.headers,
            timeout=5,
        )
        if response.status_code != 200 or response.json().get("status") != "ok":
            raise ServiceError(503, "Model unavailable")

    async def extract(self, text):
        merged = {key: [] for key in Extraction.model_fields}
        limit = self.config.extraction_chars
        while text:
            stop = len(text)
            if stop > limit:
                stop = max(text.rfind(mark, limit // 2, limit) for mark in ("\n", ". "))
                if stop < 0:
                    raise ValueError("No safe extraction boundary")
                stop += 1
            chunk, text = text[:stop], text[stop:]
            if not chunk.strip():
                continue
            result = await self._extract_chunk(chunk)
            for key, items in result.model_dump().items():
                for item in items:
                    if item["source_span"] not in chunk:
                        raise ValueError("Unverified source")
                merged[key].extend(items)
            if sum(map(len, merged.values())) > self.config.max_mentions:
                raise ValueError("Too many mentions")
        return Extraction.model_validate(merged)

    async def _extract_chunk(self, text):
        response = await request(
            self.http,
            self.config,
            "POST",
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": "Bearer " + self.config.groq_key},
            json={
                "model": self.config.model,
                "temperature": 0,
                "max_completion_tokens": self.config.extraction_tokens,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": text},
                ],
            },
        )
        response.raise_for_status()
        choice = response.json()["choices"][0]
        if choice.get("finish_reason", "stop") != "stop":
            raise ValueError("Incomplete extraction")
        return Extraction.model_validate_json(choice["message"]["content"])

    async def search(self, queries):
        response = await request(
            self.http,
            self.config,
            "POST",
            self.config.model_url + "/search",
            headers=self.headers,
            json={"queries": queries},
        )
        response.raise_for_status()
        return [Match.model_validate(row) for row in response.json()]

    async def model_ready(self):
        response = await self.http.get(
            self.config.model_url + "/ready", headers=self.headers, timeout=4
        )
        return response.status_code == 200 and response.json() == {"status": "ready"}
