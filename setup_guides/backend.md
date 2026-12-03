# Backend setup

Backend implementation, migrations, deployment files, example configuration, and
integration tests live under `src/pontis_chat/`. Run the commands below from the
repository root. `main.py` is a compatibility entry point that imports the
application from `pontis_chat.application`.

```sh
cp src/pontis_chat/.env.example .env
uv sync
docker compose --env-file .env -f src/pontis_chat/compose.yaml up -d --wait
uv run alembic -c src/pontis_chat/alembic.ini upgrade head
uv run uvicorn main:app --reload
```

Local Compose binds Postgres to localhost and retains its data in a named volume.
The example password is for local development. Set `DATABASE_URL` and
`POSTGRES_PASSWORD` consistently if you change it. Migrations run explicitly, not
at application startup. `GET /health` checks the process, not database readiness.

## API

`POST /chat` still accepts `{question, history}` and returns exactly
`{answer, sources, status, retrieved, mode, flags}`. It now needs Postgres.
Every successful call through the service pipeline writes one `question_log` row
in the same transaction as any session messages. Rate-limited or invalid requests
do not invoke the model and do not create question logs. Infrastructure failures
return 503, and their transaction rolls back.

The database service subclasses `ChatService` outside the agent package and
overrides only `_log`. The inherited `answer` method still handles the agent and
guardrails. API calls no longer append JSONL, with one exception: when
`LOG_EVIDENCE=true` the original file log is written as well, because
`eval/groundedness.py` reads each answer and its evidence from that file. Direct
uses of the original service retain their existing behavior.
This adapter depends on the existing `_log` hook; coordinate changes to that hook
with the agent owner.

1. `POST /sessions` with no body returns `{id, token}` (201). Retain the token;
   only its SHA-256 hash is stored and it cannot be recovered.
2. Send `Authorization: Bearer <token>` for all routes below.
3. `POST /sessions/{id}/messages` with `{question}` returns the same chat response
   as `/chat`. It loads up to the most recent 20 user questions as history.
4. `GET /sessions/{id}/messages?after_id=0&limit=100` returns an ordered array of
   `{id, role, content, response, created_at}`. The user row has a null response;
   the assistant row has the redacted chat response. Paginate using the last id.
5. `DELETE /sessions/{id}` returns 204 and cascades to messages and uploads.
   Redacted question logs remain for reporting with `session_id` set to `NULL`;
   associated token usage is retained. Unknown ids and invalid tokens both return 404.

Concurrent sends or deletes for the same session return 409 while a write is in
progress. Retry after it finishes. Model calls hold a connection and transaction
for that session; the pool bounds concurrent database work. The current static
frontend still uses `/chat`; session UI is not included.

Everything the backend stores (questions, session messages, responses, log rows)
goes through the existing PII redactor, even if guardrails are disabled for
evaluation. The routes pass the question to the service as typed: with
`GUARDRAILS=true` the service's input check redacts it before the model sees it
and reports `pii_redacted` in the response flags; with `GUARDRAILS=false` the
model sees it unredacted, which the guardrails on/off comparison depends on. The
redactor covers the existing email, phone, and ID patterns; it is not a general
anonymizer. Raw questions, bearer tokens and uploaded files are not logged by the
new backend.

## Logs and monitoring

The app logs one line per event at `ERROR`, `WARNING`, `INFO` or `DEBUG`; set the level with
`LOG_LEVEL` (default `INFO`). `GET /health/db` reports whether the database answers. Exporting
metrics and logs to Prometheus, Loki and Grafana is optional and off by default: see
[`monitoring/README.md`](../monitoring/README.md).

## Request budgets

`REQUESTS_PER_MINUTE=19` allows 19 requests per IP in a rolling 60-second window,
refusing the 20th. `DAILY_REQUEST_CAP=1000` is a shared UTC-day cap. Both apply
to `/chat`, session creation, and sending session messages. Reservations commit
before work and are not refunded for downstream failures, protecting model spend
on retries. Rejections return 429 with `Retry-After`. Settings must be identical
across replicas. Postgres locks make reservations atomic across workers/restarts.
Expired budget records are cleaned during reservations. IPs are stored as hashes,
not raw addresses; hashes remain pseudonymous data.

Behind a hosting proxy every request connects from the proxy, so all visitors
would share one address. `CLIENT_IP_HEADER` names the header in which the proxy
reports the visitor's own address (`CF-Connecting-IP` on Render). Set it only
where the proxy overwrites that header on every request, because otherwise a
caller can put any value in it and dodge the per-visitor limits. With it set,
`DAILY_REQUESTS_PER_VISITOR=300` also applies, so one address cannot use up the
shared daily cap. A request body over 64 KB is refused with 413 before it is parsed.

Raise both settings for evaluation runs. `eval/run_eval.py` sends questions back
to back from one address and records a refused request as an error reply, which
its scoring counts as a correct refusal, so a run at the default limits reports
scores that are too high.

Use Uvicorn's `--forwarded-allow-ips` only with the actual trusted ingress proxy
addresses. The application uses the resolved ASGI peer address, not arbitrary
forwarded headers. With no trusted ingress configured, proxy users share one
budget. Never use `*` on a service directly reachable from the internet.
Set `--forwarded-allow-ips` or `FORWARDED_ALLOW_IPS` to the selected host's
trusted proxy addresses before deployment. Verify independent minute limits with
two devices on different public networks: after device A exhausts its limit,
device B must still have its own allowance. Host selection and this verification
remain pending. See the [hosted proxy checklist](backend_testing.md#hosted-proxy-configuration-and-two-device-rate-limit-check).

## Deployment

The Dockerfile packages only application and frontend files; `.env`, `data/` and
client material are excluded. Build with `docker build -f src/pontis_chat/Dockerfile -t pontis-backend .`.
The container runs `src/pontis_chat/start.sh` as a non-root user. On every start it:

1. applies the database migrations (`alembic upgrade head`),
2. writes the private knowledge base from the database to `KNOWLEDGE_BASE_DIR`
   (`/tmp/knowledge_base` in the image),
3. serves on `$PORT`, or 8000 when the host sets none.

If the database cannot be reached, the container stops instead of serving a
chatbot that cannot answer.

### Hosted database (Supabase)

The hosted app uses a Postgres database on Supabase, so every teammate invited to the
project can open the Table Editor in a browser and watch `question_log`, `sessions`
and `messages` fill as people use the chatbot. Supabase hosts only the database; the
app itself runs on Render (next section).

1. Create a project at supabase.com. Choose a database password made of letters and
   digits only, so it needs no escaping in a connection string. Invite teammates from
   the organization's team settings.
2. In the project, open **Connect** and copy the **Session pooler** connection string
   (host ending in `pooler.supabase.com`, port 5432) and put the password in it. Do not
   use the transaction pooler on port 6543: it does not support prepared statements,
   which the database driver uses. The direct connection needs IPv6.
3. From a machine that has the private documents, create the tables and upload the
   knowledge base:

   ```sh
   DATABASE_URL='<session pooler connection string>' uv run alembic -c src/pontis_chat/alembic.ini upgrade head
   DATABASE_URL='<session pooler connection string>' uv run python -m pontis_chat.backend.kb_store push
   ```

The connection string contains the database password. Keep it out of Git, chat and
screenshots.

Supabase also publishes every table in the public schema through an automatic web API.
Migration `0003_row_level_security` enables row level security on all tables with no
policies, which denies that API any access; the app is unaffected because it connects
as the role that owns the tables. A new table must do the same in its migration, and a
backend test fails if one does not. The Supabase dashboard reports "RLS enabled, no
policies" for these tables. That is the intended state.

Limits of the free plan: a project is paused after a week without activity and can be
resumed from the dashboard, and the database holds 500 MB.

Keep evaluation runs on the local Docker database, not this one. They would fill the
hosted `question_log` with test questions.

### Private knowledge base

The documents are never committed and are not in the image. They are stored in the
`kb_files` table and written to disk when the container starts. The `kb_store push`
command above replaces the stored copy with the documents under `KNOWLEDGE_BASE_DIR`.
After a later upload, restart or redeploy the hosted service; the index is built once
per process. An empty or mistyped directory is refused, so it cannot wipe the stored copy.

### Deploy on Render

`render.yaml` describes a free web service built from the Dockerfile. Finish the
Supabase steps first, so the first deploy finds its tables and documents.

1. In the Render dashboard choose **New > Blueprint** and select this repository.
2. Enter `DATABASE_URL` (the session pooler connection string), `ANTHROPIC_API_KEY`
   and `ORG_NAME` when asked. They are stored by Render, not in the repository.
3. Check the deployment with one request:

   ```sh
   curl -s -X POST https://<service-url>/chat -H 'Content-Type: application/json' \
     -d '{"question":"What does the organization do?","history":[]}'
   ```

   `"mode":"agent"` with sources means the model key, the database and the knowledge
   base all work. `"mode":"retrieval_only"` means the model key is missing. A flag such
   as `llm_http_401` means the key is wrong. An answer with no sources means the
   knowledge base was not uploaded, or the service started before the upload.
4. Put the service URL in the `chat-api-base` meta tag in `index.html` so the
   GitHub Pages copy of the site uses this backend.

Limits of the free plan that matter for a demo:

- The service sleeps after 15 minutes without traffic and takes about a minute to
  wake. The page pings `/health` as it loads, and waits up to 90 seconds for an
  answer. Open the site a minute before presenting.
- All visitors arrive through Render's proxy. `render.yaml` sets
  `CLIENT_IP_HEADER=CF-Connecting-IP` so limits apply per visitor: 120 requests a
  minute and 300 a day for one address, 1,000 a day for everyone together.
  Visitors on one network, such as a campus, still share an address. To confirm
  the header is being read, ask one question from a laptop and one from a phone on
  mobile data, then check that `request_budget` holds two different `ip_hash` values.
- `API_DOCS=false` switches off `/docs`, `/redoc` and `/openapi.json` on the hosted service.

## What members ask: the staff report

`/report` shows what members asked and which questions the website could not answer.
The page holds no data; it asks for a token and then loads `/report/data`.

- Set `REPORT_TOKEN` (16 characters or more) in the host's environment. Until it is
  set, `/report/data` answers 404. Generate one with `openssl rand -hex 24`.
- Every logged question falls into one group, decided from what the assistant recorded:
  answered from the website; not answered because the website does not cover it;
  declined (a request the assistant must not fulfil, such as taking an action);
  not related to the organization; stopped by a safety check; or no judgement recorded.
- The list of unanswered questions is the one to act on: each entry is something
  members asked about the organization that nothing published covers.
- Questions are stored with personal details already removed. Give the token only to
  staff who may read them.

Token usage is stored for every reply that called a model (`token_usage`, one row per
question, summed across the model calls made for it). The report shows the totals.

The report also has a **First-time visitors** section. The chat asks each browser once, "Is this
your first time on this website?", and remembers the answer in that browser: no account and no
identifier. The question sits above the chat; a visitor who skips it is asked once more under
their first message, which is sent when they answer, or after 10 seconds without an answer. A
yes counts for 24 hours. Each question is stored with that answer in
`question_log.first_visit` (true, false, or empty when the visitor had not answered), and the
section shows how many questions came from first-time visitors, what they asked about, and their
most common questions. It is an estimate: a private window, cleared browser data or a second
device looks like a new visitor again.

## The demo routes

`GET /demo` and `POST /demo/run` serve the model demo on the [presentation page](../presentation/README.md):
seven fixed questions about a fictional organization, answered with the safety layers off and on.
A request names a question by number and an arm (`bare`, `rules` or `guarded`); no text from the
visitor reaches the model. The routes use the model the site uses, keep their own budget in memory
(300 replies an hour, 1,500 a day, then 429), and write nothing to the question log or the chat
metrics. They are on by default; set `DEMO_ENDPOINT=false` to remove them.

## Spanish replies and search by meaning

**Spanish replies** are on by default and need nothing extra: a plainly Spanish question costs one
more model call, which translates the checked English answer. `SPANISH_REPLIES=false` on the host
switches them off; English questions are unaffected either way.

**Search by meaning** is off by default and stays off on the hosted backend, which has no embedding
model. To use it on your own computer:

```bash
ollama pull bge-m3                 # once: a 1.2 GB embedding model that runs locally
make vectors                       # embed the site passages into data/vectors/ (about a minute)
MEANING_SEARCH=merged make serve   # or MEANING_SEARCH=fallback
make check-search                  # compare keyword, fallback and merged on the test questions
```

Run `make vectors` again whenever the knowledge base changes. If the vectors are missing or were
made from other pages, or Ollama is not running, the backend logs a warning and searches by
keyword. `EMBEDDING_BASE_URL` can point at another OpenAI-compatible embeddings API; if that is an
outside service, every search query is sent to it.

## Pending agent integration

- The existing redactor and log-hook argument provide redacted storage now. A
  future explicit redacted-question reply field can replace this adapter coupling.
- `uploads` has a cascading schema only. No upload endpoint is exposed until the
  agent owner supplies safe session-specific indexing/search. The later endpoint
  must validate PDF/TXT/DOCX content, bound bytes/pages/extraction resources, redact
  extracted text, and call that hook without adding content to the shared corpus.
- Conversation compaction is deferred. History is bounded by
  `SESSION_HISTORY_LIMIT` (1–20 user turns); older rows remain available via GET.

## Validation status

Tests were not run for this implementation, as requested. Docker startup,
migrations against a live database, deployment, and a public cited response are
not verified. Backend integration tests can be run later with
`BACKEND_TEST_DATABASE_URL=postgresql://... uv run pytest src/pontis_chat/tests/test_backend.py -q`.
They create and drop their own uniquely named schema, never the public schema.
