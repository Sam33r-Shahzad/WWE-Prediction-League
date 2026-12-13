# 🏆 WWE Fantasy League & Prediction Bot

![n8n](https://img.shields.io/badge/n8n-workflows-EA4B71?logo=n8n&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-Postgres-3ECF8E?logo=supabase&logoColor=white)
![Discord](https://img.shields.io/badge/Discord-webhook-5865F2?logo=discord&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-API-000000?logo=flask&logoColor=white)
![React](https://img.shields.io/badge/React-Vite-61DAFB?logo=react&logoColor=black)
![OpenRouter](https://img.shields.io/badge/OpenRouter-LLM-6467F2)

A self-hosted fantasy league for your Discord community. Before every WWE premium live event, members pick match winners on a mobile-friendly web pick sheet. After the show, an n8n workflow scrapes the results, has an LLM map them onto the card, scores every prediction, and posts the standings to Discord. It runs on free tiers: **n8n + Supabase + a small Flask API + a static React build**.

> Fan-made project. Not affiliated with or endorsed by WWE.

## Contents
- [Features](#features)
- [Architecture](#architecture)
- [Prerequisites](#prerequisites)
- [Setup](#setup)
- [Running in production](#running-in-production)
- [Adding an event](#adding-an-event)
- [Scoring](#scoring)
- [Configuration reference](#configuration-reference)
- [API reference](#api-reference)
- [Testing](#testing)
- [Troubleshooting](#troubleshooting)
- [Roadmap](#roadmap)

## Features

- **Pick sheet**: wrestler cards you click to pick, a live countdown to bell time (corrected for the server's clock), selections saved in the browser, and picks that lock automatically at bell time.
- **Leaderboard**: overall standings with tied ranks (1, 2, 2, 4), refreshed every 60 seconds, plus results and standings for each past event.
- **Admin event manager**: create and edit events and match cards behind a shared admin key. What can be edited depends on the event's status (upcoming, locked or scored).
- **Discord automation**: a pre-show announcement with the card and pick link, a confirmation for each submission (picks are never revealed), and a post-show leaderboard.
- **AI results extraction**: Wikipedia or Cagematch results are mapped onto the known card by any OpenRouter model, using structured output. Winners the model invents are rejected, and nothing is scored until every match has a clear outcome.
- **Idempotent scoring**: one database function marks a prediction as scored and adds its points in a single transaction, so retries can never count anything twice.
- **Optional AI previews and recaps** in the web app, cached on the server.

## Architecture

```mermaid
flowchart LR
  U((Fans / Admin))

  subgraph Web
    FE[React app<br/>Vite · :5173]
    BE[Flask API<br/>:5001]
  end

  subgraph n8n
    W1[1 · Pre-show Notifier<br/>Schedule 6h]
    W2F[2a · Fallback Form]
    W2H[2b · Prediction-saved Webhook]
    W3[3 · Post-show Scorer<br/>Schedule 1h]
  end

  DB[(Supabase<br/>events · predictions · leaderboard<br/>RPC increment_leaderboard_points)]
  OR[[OpenRouter]]
  DC[[Discord Webhook]]
  WEB[(Wikipedia / Cagematch)]

  U -- picks / leaderboard / admin --> FE
  FE -- REST /api/* --> BE
  U -. fallback form .-> W2F
  W2F -- POST /api/predictions --> BE

  BE -- read/write events, predictions;<br/>read leaderboard --> DB
  BE -- prediction saved --> W2H
  BE -. optional previews/recaps .-> OR

  W1 -- fetch upcoming, mark notified --> DB
  W1 -- pick-sheet link + card --> DC
  W2H -- confirmation --> DC
  W3 -- fetch finished events --> DB
  W3 -- scrape --> WEB
  W3 -- extract winners --> OR
  W3 -- score via RPC --> DB
  W3 -- leaderboard --> DC
  DC --> U
```

### Who owns what

Each piece of logic lives in exactly one place:

| Concern | Owner | Others |
|---|---|---|
| Validating predictions (deadline, matching picks to the card, saving) | **Flask** `POST /api/predictions` | The React app and the n8n fallback form both call it |
| Creating and editing events | **Flask** `POST /api/admin/events` | The React `/admin` page calls it |
| All Discord messages | **n8n** | Flask notifies n8n through a webhook and never posts to Discord itself |
| Scraping, extracting winners, scoring, updating the leaderboard | **n8n** workflow 3 + the RPC | Flask only reads the results |
| Scoring rules | **n8n** *Calculate Points* node | Flask and React display `points_awarded` |

### Event lifecycle

```
upcoming ──(bell time passes)──► locked ──(results parsed)──► scored
                                    └──(results missing/ambiguous)──► stays locked, retried hourly
```

Flask enforces the deadline using `event_date` itself. Picks close at bell time even before workflow 3 changes the status to `locked`.

### Workflows

| Workflow | Trigger | What it does |
|---|---|---|
| `1-pre-show-notifier.json` | Every 6 h | Finds upcoming events within `NOTIFY_WINDOW_HOURS` that haven't been announced, posts the card and pick link, and sets `notified_at`, so each event is announced exactly once |
| `2-prediction-collector.json` | Form + webhook | **Path A** is a fallback form that forwards to Flask and shows Flask's answer. **Path B** receives the prediction-saved webhook from Flask (header auth) and posts the confirmation to Discord. |
| `3-post-show-scorer.json` | Hourly | Locks finished events. Then it either reuses saved results or scrapes the source, has the LLM extract winners with a structured output parser, and re-checks them against the card. Once results are complete, it calls the RPC once per prediction, marks the event scored and posts the leaderboard. |

### Repository layout

```
├── database/            schema.sql (tables, RPC, RLS) · seed.sql (demo event)
├── workflows/           three n8n workflows to import
├── backend/             Flask API (app/, tests/, requirements.txt, .env.example)
├── frontend/            Vite + React + TypeScript app (src/, .env.example)
├── scripts/             validate_workflows.py
├── docs/                intent.md · spec.md · PLAN.md
└── .env.example         reference list of n8n variables and credentials
```

## Prerequisites

- An **n8n** instance, cloud or self-hosted. Use a recent release that includes Form Trigger v2.2 and the AI (LangChain) nodes. The workflows use Basic LLM Chain v1.5, OpenAI Chat Model v1.2 and Structured Output Parser v1.2.
- A **Supabase** project (the free tier is enough).
- A **Discord** channel where you can create a webhook.
- An **OpenRouter** API key with some credit.
- **Python 3.11+** and **Node.js 20.19+** (or 22.12+) for local development.

## Setup

### 1. Database

In the Supabase dashboard, go to **SQL Editor**, paste [`database/schema.sql`](database/schema.sql) and run it. The script is safe to run again. Optionally, run [`database/seed.sql`](database/seed.sql) to add a demo event three days out.

The schema turns on row-level security with **no** policies, so the public `anon` key can't read anything. Only the service-role key, used by n8n and Flask, can access the tables.

### 2. Backend (Flask)

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then fill it in (see Configuration reference)
flask --app wsgi run --port 5001 --debug
```

Generate an admin key with:

```bash
python -c "import secrets;print(secrets.token_urlsafe(32))"
```

Check it's running: `curl localhost:5001/api/health` → `{"ok": true, "ai_enabled": false}`.

### 3. Frontend (React)

```bash
cd frontend
cp .env.example .env        # leave VITE_API_BASE_URL empty for local dev
npm install
npm run dev                 # http://localhost:5173
```

In dev, Vite proxies `/api` to `http://localhost:5001`, so no CORS setup is needed.

### 4. Discord

In your channel, go to **Edit Channel → Integrations → Webhooks → New Webhook** and copy the webhook URL.

### 5. n8n

1. **Create credentials.** Names must match exactly; the workflows reference them by name.

   | Credential name | Type | Values |
   |---|---|---|
   | `Supabase account` | Supabase API | Host = your project URL; Service Role Secret = service-role key |
   | `Discord Webhook` | Discord Webhook | Webhook URL from step 4 |
   | `OpenRouter` | OpenAI API | API Key = `OPENROUTER_API_KEY`; **Base URL = `https://openrouter.ai/api/v1`** |
   | `Prediction Webhook Auth` | Header Auth | Name = `X-Webhook-Secret`; Value = a long random string (the same value goes in backend `N8N_WEBHOOK_SECRET`) |

2. **Set the variables** listed in [n8n variables](#n8n-variables). On self-hosted n8n, these are environment variables of the n8n process, and you must also set `N8N_BLOCK_ENV_ACCESS_IN_NODE=false` so workflows can read `$env`.
3. **Import** each file in `workflows/`: go to **Workflows → Create → ⋯ → Import from File**.
4. Open every node that shows a credential warning and select the matching credential.
5. In workflow 2, open **Prediction Saved** and copy its **Production URL** into backend `N8N_PREDICTION_WEBHOOK_URL`. Restart Flask.
6. **Activate** all three workflows.

### 6. Connectivity check

- n8n must be able to reach Flask (Path A of workflow 2 calls `API_BASE_URL`).
- Flask must be able to reach n8n (it calls the prediction-saved webhook).
- If you use n8n Cloud while Flask runs on your laptop, expose Flask with a tunnel (`cloudflared tunnel --url http://localhost:5001` or `ngrok http 5001`) and set `API_BASE_URL` to the tunnel URL.

## Running in production

**Flask:** deploy `backend/` to any Python PaaS (Render, Fly.io, Railway, …):

```bash
gunicorn -w 2 -b 0.0.0.0:$PORT wsgi:app
```

- Set `CORS_ORIGINS` to your frontend's origin, e.g. `https://league.example.com`.
- Behind a load balancer, set `PROXY_FIX_HOPS=1` so rate limits use the real client IP.
- With more than one worker or instance, point `RATELIMIT_STORAGE_URI` at Redis (`redis://…`).

**React:** build it and host `frontend/dist/` on any static host (Netlify, Vercel, Cloudflare Pages, S3, …):

```bash
cd frontend && VITE_API_BASE_URL=https://api.example.com npm run build
```

Add a single-page-app rewrite so client-side routes work. Netlify needs `/* /index.html 200` in `_redirects`; Vercel needs `{"rewrites":[{"source":"/(.*)","destination":"/"}]}`.

Then set `APP_BASE_URL` and `PICKS_URL_TEMPLATE` in n8n to your production URLs.

## Adding an event

Open **`/admin`**, enter the admin key and click **+ New event**:

- **Name and slug.** The slug is generated automatically and can't be changed after creation.
- **Bell time**, in your local time. Picks close at this moment.
- **Results source URL.** The Wikipedia article (preferred) or Cagematch page.
- **Match card.** Add a title for each match, add participants as chips (press Enter or type a comma), and mark at most one main event. Arrows reorder the display without changing match numbers, so existing picks stay valid.

What you can edit depends on the event's status: everything while `upcoming`, only the source URL while `locked`, and nothing once `scored`.

**Tag teams:** enter the team as a single participant, e.g. `The New Day`. The LLM maps results onto your participant names.

<details>
<summary>Or with SQL</summary>

```sql
insert into public.events (slug, name, event_date, results_source_url, matches)
values (
  'summerslam-2026', 'SummerSlam 2026', '2026-08-01T23:00:00Z',
  'https://en.wikipedia.org/wiki/SummerSlam_(2026)',
  '[
    {"match_no": 1, "title": "Intercontinental Championship", "participants": ["Bron Breakker", "Penta"], "is_main_event": false},
    {"match_no": 2, "title": "Undisputed WWE Championship", "participants": ["Cody Rhodes", "John Cena"], "is_main_event": true}
  ]'::jsonb
);
```
</details>

## Scoring

| Rule | Points |
|---|---|
| Correct winner | 10 |
| Correct main-event winner | 20 (instead of 10) |
| Perfect card: every scorable match correct, with at least 3 scorable matches | +25 bonus |
| Draw / no contest | Unscorable: nobody gets points, and it doesn't count against a perfect card |
| No pick for a match | 0 |

To change these, edit the constants at the top of the **Calculate Points** node in workflow 3.

## Configuration reference

### n8n variables

| Name | Example | Used by |
|---|---|---|
| `SUPABASE_URL` | `https://xyz.supabase.co` | 3 (RPC call) |
| `API_BASE_URL` | `https://api.example.com` | 2 (Path A) |
| `APP_BASE_URL` | `https://league.example.com` | 3 (leaderboard link) |
| `PICKS_URL_TEMPLATE` | `https://league.example.com/events/{slug}` | 1. Can also be the n8n form: `https://<n8n>/form/wwe-predictions?event={slug}` |
| `NOTIFY_WINDOW_HOURS` | `72` | 1 |
| `RESULTS_DELAY_HOURS` | `4` | 3 |
| `LLM_MODEL` | `anthropic/claude-sonnet-4.5` | 3. Any [OpenRouter model slug](https://openrouter.ai/models) |
| `SCRAPER_USER_AGENT` | `wwe-fantasy-bot/1.0 (+https://github.com/you/repo)` | 3 |

No timezone setting is needed: Discord renders the `<t:…>` timestamps in each reader's own timezone, and everything is stored in UTC.

The root [`.env.example`](.env.example) lists these together with the credential secrets. **n8n doesn't read that file.** It's there as a reference.

### Backend (`backend/.env`)

| Name | Required | Default / example |
|---|---|---|
| `SUPABASE_URL` | ✅ | `https://xyz.supabase.co` |
| `SUPABASE_SERVICE_ROLE_KEY` | ✅ | Server-side only |
| `CORS_ORIGINS` | ✅ | `http://localhost:5173` (comma-separated list) |
| `ADMIN_API_KEY` | for admin | Admin routes return 401 when this is unset |
| `N8N_PREDICTION_WEBHOOK_URL` | – | Production URL of *Prediction Saved*. If empty, no confirmations are sent. |
| `N8N_WEBHOOK_SECRET` | with the above | Same value as the n8n *Prediction Webhook Auth* credential |
| `OPENROUTER_API_KEY` | – | Turns on AI previews and recaps |
| `LLM_MODEL` | – | `anthropic/claude-sonnet-4.5` |
| `APP_BASE_URL` | – | `http://localhost:5173`, sent to OpenRouter as `HTTP-Referer` |
| `AI_CACHE_TTL_SECONDS` | – | `21600` |
| `RATELIMIT_STORAGE_URI` | – | `memory://` (use `redis://…` with several workers) |
| `PROXY_FIX_HOPS` | – | `0` (set to `1` behind a PaaS load balancer) |
| `PORT` | – | `5001` (5000 is avoided because macOS AirPlay uses it) |

Flask exits at startup with a clear message if a required variable is missing.

### Frontend (`frontend/.env`)

| Name | Example |
|---|---|
| `VITE_API_BASE_URL` | Empty in dev (the Vite proxy is used). In production: `https://api.example.com` |

Every `VITE_*` value ends up in the public bundle, so never put a secret there.

## API reference

All responses are JSON. Errors have the form `{"error": {"code", "message", "details"?}}`, and timestamps are ISO 8601 UTC. Every response that includes an event also carries `server_time`.

| Method & path | Purpose | Rate limit |
|---|---|---|
| `GET /api/health` | `{ok, ai_enabled}` | none |
| `GET /api/events?status=upcoming,locked,scored&limit=20` | Event list: upcoming events first (soonest first), then the rest (newest first) | 120/min |
| `GET /api/events/<slug>` | Event, card, results (once scored), `prediction_count`, standings (once scored). Never returns picks. | 120/min |
| `POST /api/predictions` | Validate and save picks | 10/min |
| `GET /api/leaderboard?limit=50` | Ranked standings | 120/min |
| `POST /api/admin/events` | Create or edit an event by slug (`X-Admin-Key`) | 30/min |
| `GET /api/events/<slug>/preview` | AI preview (upcoming or locked events) | 5/min |
| `GET /api/events/<slug>/recap` | AI recap (scored events) | 5/min |

```bash
API=http://localhost:5001

curl "$API/api/events?status=upcoming&limit=1"
curl "$API/api/events/demo-showdown"
curl "$API/api/leaderboard?limit=10"

# Submit picks: names are matched case- and accent-insensitively, and a unique prefix works ("cody")
curl -X POST "$API/api/predictions" -H 'Content-Type: application/json' \
  -d '{"event_slug":"demo-showdown","discord_username":"RowdyRonda","picks":{"1":"rhea","4":"cody"}}'
# 201 {"prediction":{..., "picks":{"1":"Rhea Ripley","4":"Cody Rhodes"}}, "is_update": false}
# 409 deadline_passed · 400 invalid_picks (details lists each match that failed) · 404 not_found

# Create or edit an event
curl -X POST "$API/api/admin/events" -H 'Content-Type: application/json' -H "X-Admin-Key: $ADMIN_API_KEY" \
  -d '{"slug":"backlash-2027","name":"Backlash 2027","event_date":"2027-05-10T23:00:00Z",
       "results_source_url":"https://en.wikipedia.org/wiki/Backlash_(2027)",
       "matches":[{"match_no":1,"title":"Main Event","participants":["Cody Rhodes","Gunther"],"is_main_event":true}]}'
# 201 created · 200 updated · 401 bad key · 409 not_editable (locked or scored) · 400 validation_error

curl "$API/api/events/demo-showdown/preview"   # 503 ai_disabled without OPENROUTER_API_KEY
```

## Testing

**Automated:**

```bash
cd backend && pytest                          # 58 tests: picks, deadline, admin rules, AI, PostgREST requests
cd frontend && npm run build                  # type-check + production build
python3 scripts/validate_workflows.py         # workflow JSON structure, node types, secrets, Code-node syntax
```

**End-to-end, with real services:**

1. Run `schema.sql`, then create an event in `/admin` (or run `seed.sql`).
2. Run workflow 1 manually. Exactly one announcement should appear, and running it again posts nothing.
3. Submit picks in the React app and on the fallback form. Each submission should produce a Discord confirmation, and resubmitting should say "updated".
4. Set the event up for scoring: move the bell time into the past and point it at a past PLE whose card matches your participants.
   ```sql
   update events set event_date = now() - interval '1 day',
     results_source_url = 'https://en.wikipedia.org/wiki/WrestleMania_41'
   where slug = 'demo-showdown';
   ```
5. Run workflow 3 manually. The event should become `scored`, the leaderboard should be posted, and `/leaderboard` should update within 60 seconds.
6. Run workflow 3 again. Nothing should change, because the event is already scored and the RPC returns `false` for scored predictions.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `access to env vars denied` in n8n | Set `N8N_BLOCK_ENV_ACCESS_IN_NODE=false` on self-hosted n8n and restart it |
| Browser shows a CORS error | Add the exact frontend origin (scheme, host and port) to `CORS_ORIGINS` and restart Flask |
| RPC call returns 404 / `function … does not exist` | `schema.sql` wasn't run, or `SUPABASE_URL` in n8n points at a different project |
| No Discord confirmation after submitting | Workflow 2 isn't active, `N8N_PREDICTION_WEBHOOK_URL` is a test URL instead of the production URL, or the secret doesn't match. Flask logs `n8n prediction webhook returned 403`. |
| Form says "service unavailable" | n8n can't reach `API_BASE_URL`. See [Connectivity check](#6-connectivity-check). |
| OpenRouter 401 / 402 errors | Check the key in the *OpenRouter* credential, and your OpenRouter credits |
| OpenRouter 404 or "model not found" | `LLM_MODEL` must be a valid OpenRouter slug, and the credential's Base URL must be `https://openrouter.ai/api/v1` |
| Event stays `locked` | Results probably aren't on Wikipedia yet, or a match couldn't be mapped. Check that participant names match the source, and the hourly retry will pick it up. You can fix the source URL in `/admin`. |
| Discord rejects a message | Messages are capped at 2,000 characters. Very large cards are shortened automatically. |
| Everyone shares one rate limit in production | Set `PROXY_FIX_HOPS=1` behind your load balancer |

## Roadmap

- Discord slash commands (`/picks`, `/leaderboard`)
- Prop bets (method of victory, surprise entrants)
- Seasons with leaderboard resets and archives
- Discord OAuth so identity isn't just a self-reported username

## License

MIT
