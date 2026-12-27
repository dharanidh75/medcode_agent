# M2 setup

1. Pause the API and back up the Supabase project. Use a separate test project first. The migration supports empty databases and the M1 requests and corrections schema. It expects the standard Supabase auth schema and roles.
2. In src/backend/.env set DATABASE_URL to the PostgreSQL migration connection with TLS, SUPABASE_URL to the project URL and SUPABASE_KEY to the backend secret or legacy service-role key. Keep those secrets off the browser. Set CORS_ORIGINS to the exact web origin.
3. From src/backend run the following with the virtual environment active.

```sh
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m alembic current
```

Expect m2_ownership. The migration enables owner-restricted reads, protects correction history and adds requests to the existing supabase_realtime publication. No existing rows are assigned to a user. Verify each legacy record's owner independently before assigning its owner_id in a controlled transaction. Keep unknown records private. Legacy corrections remain intact. Review tracking starts at version zero.

4. In src/frontend/.env set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY to the same project's URL and public key. Set VITE_BACKEND_URL to the API origin. Enable email/password sign-in, disable public registration for a private team and provision named accounts through Supabase Auth.
5. Restart both services. With synthetic data, sign in as A, upload, review and save. Verify that B cannot see A's requests, receive their realtime updates or save corrections to their IDs. Open one review in two tabs and confirm stale saves are rejected. No real clinical data should be used during verification.

The API verifies the bearer token with Supabase Auth on each protected request. The backend key bypasses row policies, so all repository reads and writes must stay owner-scoped. X-Review-Version provides stale-edit detection across tabs. Legacy clients without it receive transaction-level conflict detection only.

The upgrade runs in one PostgreSQL transaction. On failure, fix the reported prerequisite and retry. After a successful upgrade, preserve new writes and restore a verified snapshot in isolation if rollback is necessary. Destructive downgrade is disabled.

## Offline checks

Run in src/backend with Node 22 and a POSIX shell.

```sh
python -m unittest discover -s tests
tmp=$(mktemp -d)
python -m alembic upgrade head --sql > "$tmp/schema.sql"
npm install --prefix "$tmp" @electric-sql/pglite@0.6.4
cp tests/ownership.mjs "$tmp/"
node "$tmp/ownership.mjs" "$tmp/schema.sql"
node "$tmp/ownership.mjs" "$tmp/schema.sql" --legacy
```
