from .schemas import Extraction, Match
from .prompts import SYSTEM_PROMPT
from .errors import ServiceError


class Providers:
    def __init__(self, http, config):
        self.http = http
        self.config = config
        self.headers = {"ngrok-skip-browser-warning": "1"}

    async def check(self):
        if not self.config.groq_key or not self.config.model_url:
            raise ServiceError(503, "Coding providers are not configured")
        response = await self.http.get(
            self.config.model_url + "/health", headers=self.headers, timeout=5
        )
        if response.status_code != 200 or response.json().get("status") != "ok":
            raise ServiceError(503, "Model unavailable")

    async def extract(self, text):
        response = await self.http.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": "Bearer " + self.config.groq_key},
            json={
                "model": self.config.model,
                "temperature": 0,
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
        response = await self.http.post(
            self.config.model_url + "/search",
            headers=self.headers,
            json={"queries": queries},
        )
        response.raise_for_status()
        return [Match.model_validate(row) for row in response.json()]
