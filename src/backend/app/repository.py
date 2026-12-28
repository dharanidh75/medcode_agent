from .errors import ServiceError


class RequestRepository:
    def __init__(self, http, settings, owner):
        self.owner = owner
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
        if method in ("GET", "PATCH"):
            params = {**(params or {}), "owner_id": f"eq.{self.owner}"}
        response = await self.http.request(
            method, self.url + table, params=params, json=data, headers=self.headers
        )
        response.raise_for_status()
        return response.json()

    async def create(self, text, filename, metadata):
        row = {
            "structured_text": metadata,
            "owner_id": self.owner,
            "raw_input": text,
            "status": "pending",
        }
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

    async def update(self, rid, expected, attempt, **fields):
        rows = await self._call(
            "PATCH",
            "requests",
            {
                "request_id": f"eq.{rid}",
                "select": "request_id",
                "status": "eq." + expected,
                "structured_text->>attempt": "eq." + attempt if attempt else "is.null",
            },
            fields,
        )
        if not rows:
            raise ServiceError(409, "Request state changed")

    async def reviewed_ids(self):
        rows = await self._call(
            "GET", "requests", {"select": "request_id", "review_complete": "is.true"}
        )
        return {"reviewed_ids": [r["request_id"] for r in rows]}

    async def save(self, rid, results, corrections, version):
        count = await self._call(
            "POST",
            "rpc/medcode_review",
            data={
                "p_owner": self.owner,
                "p_id": str(rid),
                "p_version": version,
                "p_results": results,
                "p_changes": corrections,
            },
        )
        if count == -1:
            raise ServiceError(409, "Review changed. Reload before saving")
        return count

    async def history(self, rid, before, limit):
        params = {
            "request_id": f"eq.{rid}",
            "select": "review_version,recorded_at,decisions",
            "order": "review_version.desc",
            "limit": limit,
        }
        if before is not None:
            params["review_version"] = f"lt.{before}"
        return await self._call("GET", "medcode_reviews", params)

    async def dashboard_rows(self, limit):
        return await self._call(
            "GET",
            "requests",
            {
                "select": "status,review_complete,review_version",
                "order": "created_at.desc,request_id.desc",
                "limit": limit,
            },
        )

    async def queue(self):
        return await self._call(
            "GET",
            "requests",
            {
                "select": "request_id,filename,status,error_message,started:structured_text->started,results",
                "order": "created_at.desc,request_id.desc",
                "limit": 50,
            },
        )

    async def schema_ready(self):
        for table, columns in (
            ("requests", "request_id,owner_id,review_complete,review_version"),
            ("medcode_reviews", "request_id,owner_id,review_version,decisions"),
        ):
            rows = await self._call("GET", table, {"select": columns, "limit": 0})
            if rows != []:
                return False
        return True
