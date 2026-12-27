// Run only in a disposable embedded database with synthetic identities.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { PGlite } from '@electric-sql/pglite';
const db = new PGlite();
const a='11111111-1111-4111-8111-111111111111', b='22222222-2222-4222-8222-222222222222';
const id='33333333-3333-4333-8333-333333333333';
const value = async sql => (await db.query(sql)).rows[0].v;
await db.exec(`
CREATE PUBLICATION supabase_realtime;
CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE service_role BYPASSRLS;
CREATE SCHEMA auth;
CREATE TABLE auth.users(id uuid PRIMARY KEY);
INSERT INTO auth.users VALUES ('${a}'),('${b}');
CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql AS $$ SELECT current_setting('fixture.uid')::uuid $$;
GRANT USAGE ON SCHEMA auth TO authenticated;
`);
const legacy = process.argv.includes('--legacy');
if (legacy) await db.exec(`
CREATE TABLE requests(request_id text PRIMARY KEY, raw_input text, status text, created_at timestamptz, results json);
CREATE TABLE corrections(request_id text, original_text_span text, model_code text, coder_corrected_code text);
INSERT INTO requests(request_id,raw_input) VALUES ('old','legacy');
CREATE POLICY old_open ON requests FOR ALL USING(true);
`);
await db.exec(fs.readFileSync(process.argv[2],'utf8'));
assert.equal(await value("select count(*)::int v from pg_publication_tables where pubname='supabase_realtime' and tablename='requests'"),1);
await db.exec(`INSERT INTO requests(request_id,owner_id,status,raw_input,results) VALUES
 ('${id}','${a}','done','one','[]'),('${b}','${b}','done','two','[]');
 SET fixture.uid='${a}'; SET ROLE authenticated;`);
assert.equal(await value('select count(*)::int v from requests'),1);
assert.equal(await value('select raw_input v from requests'),'one');
await assert.rejects(db.exec("UPDATE requests SET raw_input='denied'"),{code:'42501'});
const save=(who,version,decision='flagged')=>`SELECT public.medcode_review('${who}','${id}',${version},
 '[{"status":"${decision}","matched_code":"X"}]','[{"model_code":"X"}]') v`;
await assert.rejects(value(save(a,0)),{code:'42501'});
await db.exec('RESET ROLE; SET ROLE anon');
await assert.rejects(value('select count(*) v from requests'),{code:'42501'});
await db.exec('RESET ROLE; SET ROLE service_role');
assert.equal(await value(save(b,0)),-1);
assert.equal(await value(save(a,0)),1);
assert.equal(await value(save(a,0)),-1);
assert.equal(await value(save(a,1)),0);
await db.exec("RESET ROLE; ALTER TABLE corrections ADD CONSTRAINT force_error CHECK(review_version<2); SET ROLE service_role");
await assert.rejects(value(save(a,1,'corrected')),{code:'23514'});
assert.equal(await value(`select review_version v from requests where request_id='${id}'`),1);
assert.equal(await value("select count(*)::int v from medcode_reviews"),1);
assert.equal(await value("select count(*)::int v from corrections"),1);
await db.exec('RESET ROLE');
if(legacy) assert.equal(await value("select raw_input v from requests where request_id='old'"),'legacy');
await db.exec("ALTER TABLE corrections DROP CONSTRAINT force_error; SET ROLE service_role");
assert.equal(await value(save(a,1,"corrected")),1);
assert.equal(await value(`select review_complete v from requests where request_id='${id}'`),true);
await db.close();
console.log(legacy?'Legacy passed':'Fresh passed');
