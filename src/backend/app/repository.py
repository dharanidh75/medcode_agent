from .errors import ServiceError


class RequestRepository:
    def __init__(self, http, settings):
        self.http = http
        self.url = settings.database + "/rest/v1/"
        self.headers = {
            "apikey": settings.key,
            "Prefer": "return=representation",
        }

        # Supabase publishable/secret keys are opaque, legacy keys are JWTs.
        if settings.key.startswith("eyJ"):
            self.headers["Authorization"] = f"Bearer {settings.key}"

    async def _call(self, method, table, params=None, data=None):
        if not self.headers["apikey"] or not self.url.startswith(
            ("https://", "http://")
        ):
            raise ServiceError(503, "Storage is not configured")
        response = await self.http.request(
            method, self.url + table, params=params, json=data, headers=self.headers
        )
        response.raise_for_status()
        return response.json()

    async def create(self, text, filename):
        row = {"raw_input": text, "status": "pending"}
        if filename:
            row["filename"] = filename
        rows = await self._call("POST", "requests", {"select": "request_id"}, data=row)
        return rows[0]["request_id"]

    async def recent(self, status, limit):
        params = {"order": "created_at.desc", "limit": limit}
        if status:
            params["status"] = "eq." + status
        return await self._call("GET", "requests", params)

    async def get(self, rid):
        rows = await self._call("GET", "requests", {"request_id": f"eq.{rid}"})
        if not rows:
            raise ServiceError(404, "Request not found")
        return rows[0]

    async def update(self, rid, **fields):
        rows = await self._call(
            "PATCH",
            "requests",
            {"request_id": f"eq.{rid}", "select": "request_id"},
            fields,
        )
        if not rows:
            raise ServiceError(404, "Request not found")

    async def reviewed_ids(self):
        rows = await self._call("GET", "corrections", {"select": "request_id"})
        return {"reviewed_ids": sorted({r["request_id"] for r in rows})}

    async def save(self, rid, results, corrections):
        await self.update(rid, results=results)
        if not corrections:
            return 0
        rows = await self._call(
            "POST", "corrections", {"select": "request_id"}, corrections
        )
        return len(rows)
