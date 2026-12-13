# Spec: Automated WWE Fantasy League & Prediction Bot

Source: `docs/intent.md`, plus the v2 change request (React frontend, Flask backend, OpenRouter)
Status: v2, implemented (2026-12-13). Tables in §5 describe the shipped workflows.

## 1. Overview

A self-hosted fantasy league where a Discord community predicts WWE match winners before each premium live event (PLE). It has five parts:

| Component | Role |
|---|---|
| **React app** (`frontend/`) | Pick sheet with a countdown and wrestler cards to click, a leaderboard and past results, and an admin event manager |
| **Flask API** (`backend/`) | The one place where reads and writes initiated by users happen: event reads, prediction validation and upsert, leaderboard, admin event CRUD, and optional AI previews and recaps |
| **n8n** (`workflows/`) | Scheduled automation and every Discord message: the pre-show notifier, prediction confirmations, and the post-show scorer |
| **Supabase** | Postgres storage and the idempotent points RPC |
| **OpenRouter** | LLM provider for the results extraction in n8n and the optional previews and recaps in Flask |

### Who owns what

Each piece of logic lives in exactly one component:

| Concern | Owner | Others |
|---|---|---|
| Prediction validation (deadline, matching picks to the card, upsert) | **Flask** `POST /api/predictions` | The React app and the n8n fallback form both call it |
| Event creation and editing | **Flask** `POST /api/admin/events` | The React admin page calls it. SQL still works but isn't needed. |
| Every Discord message | **n8n** | Flask tells n8n about a saved prediction through a webhook and never posts to Discord itself |
| Scraping results, extracting winners, scoring, leaderboard increments | **n8n** workflow 3 plus the RPC | Flask only reads the results |
| Scoring rules (§5.4) | **n8n** Calculate Points node | Flask and React show `points_awarded` and never recompute it |

### Goals
- Can be imported straight into n8n: every workflow is valid JSON that imports without edits apart from choosing credentials.
- Idempotent: if a workflow runs twice, no one is notified twice and no one's points are counted twice.
- Low operating cost: n8n, Supabase, a small Flask service and a static React build. Free tiers are enough.
- Ready for GitHub: clear README, documented env vars, an architecture diagram, and one-command local dev for each service.

### Non-goals (v1)
- Discord bot or slash commands. Discord is used only as an outbound webhook.
- User accounts or authentication beyond the Discord username the user enters. Only admin access is protected, with a shared key.
- Prop bets (method of victory, match times). v1 predicts winners only.
- A general LLM proxy. Flask calls OpenRouter only from its own fixed endpoints with prompts it builds itself.

## 2. Repository layout

```
wwe-match-predictor/
├── README.md
├── LICENSE
├── .gitignore
├── .env.example                      # Reference for n8n variables/credentials (not read by n8n)
├── database/
│   ├── schema.sql                    # Tables, indexes, RPC, RLS
│   └── seed.sql                      # One sample upcoming event for testing
├── workflows/
│   ├── 1-pre-show-notifier.json
│   ├── 2-prediction-collector.json
│   └── 3-post-show-scorer.json
├── scripts/
│   └── validate_workflows.py         # Structure, node types, secrets, Code-node JS syntax
├── backend/
│   ├── requirements.txt
│   ├── .env.example
│   ├── wsgi.py                       # create_app() entry for flask/gunicorn
│   ├── app/
│   │   ├── __init__.py               # App factory, CORS, rate limiter, error handlers
│   │   ├── config.py                 # Env loading + validation
│   │   ├── clock.py                  # now()/timestamp helpers (frozen in tests)
│   │   ├── db.py                     # Repo interface + Supabase implementation (service role)
│   │   ├── deps.py                   # Per-app service accessors, JSON body helper
│   │   ├── errors.py                 # ApiError + JSON error format
│   │   ├── extensions.py             # Rate limiter + limits
│   │   ├── routes/
│   │   │   ├── events.py             # GET /api/events, /api/events/<slug>, preview/recap
│   │   │   ├── predictions.py        # POST /api/predictions
│   │   │   ├── leaderboard.py        # GET /api/leaderboard
│   │   │   ├── admin.py              # POST /api/admin/events
│   │   │   └── health.py             # GET /api/health
│   │   └── services/
│   │       ├── picks.py              # Deadline check + pick canonicalization (pure functions)
│   │       ├── events.py             # Event payload validation + edit rules
│   │       ├── ranking.py            # Competition ranking
│   │       ├── notify.py             # Webhook call to n8n after a prediction is saved
│   │       └── openrouter.py         # Preview/recap generation + TTL cache
│   └── tests/                        # conftest (FakeRepo) + picks, predictions, events,
│                                     #   admin, AI, and PostgREST request-shape tests
├── frontend/
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts                # Dev proxy /api → Flask
│   ├── index.html
│   ├── .env.example
│   └── src/
│       ├── main.tsx
│       ├── App.tsx                   # Router + layout
│       ├── api.ts                    # Typed fetch client
│       ├── types.ts
│       ├── util.ts                   # Storage, formatting, clock offset, slugify
│       ├── pages/
│       │   ├── PickSheet.tsx         # / and /events/:slug
│       │   ├── Leaderboard.tsx       # /leaderboard
│       │   └── Admin.tsx             # /admin
│       ├── components/
│       │   ├── Countdown.tsx
│       │   ├── MatchCard.tsx
│       │   ├── WrestlerCard.tsx
│       │   ├── ResultsList.tsx
│       │   └── AiPanel.tsx
│       └── styles.css
└── docs/
    ├── intent.md
    ├── spec.md
    └── PLAN.md
```

## 3. Architecture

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

### Event lifecycle (`events.status`)

```
upcoming ──(event_date passes)──► locked ──(results parsed)──► scored
                                     └──(results unavailable / ambiguous)──► stays locked, retried next run
```

Flask doesn't change `status`; only workflow 3 does. Flask enforces the deadline with `event_date` directly, so picks close at bell time even before workflow 3 marks the event `locked`.

## 4. Data model (`database/schema.sql`)

The data model is unchanged from v1. The script must be safe to re-run: use `create table if not exists` and `create or replace function`.

### 4.1 `events`

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` PK, default `gen_random_uuid()` | |
| `slug` | `text` unique not null | e.g. `wrestlemania-43`. Used in URLs. |
| `name` | `text` not null | Display name |
| `event_date` | `timestamptz` not null | Bell time. Picks lock at this moment. |
| `matches` | `jsonb` not null default `'[]'` | Array of `{ "match_no": int, "title": text, "participants": text[], "is_main_event": bool }` |
| `results_source_url` | `text` | Wikipedia article URL (preferred) or Cagematch event URL |
| `status` | `text` not null default `'upcoming'` | Check constraint: `upcoming`, `locked`, `scored` |
| `results` | `jsonb` | Winners from the LLM, written by the scorer: `[{ "match_no", "winner", "outcome" }]` |
| `notified_at` | `timestamptz` | Set by workflow 1. If it is not null, the event is never announced again. |
| `scored_at` | `timestamptz` | Set by workflow 3 |
| `created_at` | `timestamptz` default `now()` | |

Index: `(status, event_date)`.

### 4.2 `predictions`

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` PK | |
| `event_id` | `uuid` FK → `events.id` on delete cascade | |
| `discord_username` | `text` not null | Stored lowercased and trimmed; this is the user's identity |
| `display_name` | `text` | Exactly as the user typed it, used in messages |
| `picks` | `jsonb` not null | `{ "1": "Roman Reigns", "2": "Rhea Ripley", ... }` keyed by `match_no` |
| `points_awarded` | `int` | Null until scored |
| `correct_picks` | `int` | Null until scored |
| `scored` | `boolean` not null default `false` | The idempotency guard |
| `submitted_at` / `updated_at` | `timestamptz` default `now()` | `updated_at` changes on every upsert |

Constraint: `unique (event_id, discord_username)`, which is the target of the upsert. A user may resubmit until the deadline and the latest submission wins.

### 4.3 `leaderboard`

| Column | Type | Notes |
|---|---|---|
| `discord_username` | `text` PK | |
| `display_name` | `text` | Most recent value seen |
| `total_points` | `int` not null default 0 | |
| `correct_picks` | `int` not null default 0 | |
| `events_played` | `int` not null default 0 | |
| `updated_at` | `timestamptz` default `now()` | |

### 4.4 RPC `increment_leaderboard_points`

```sql
increment_leaderboard_points(
  p_prediction_id uuid,
  p_points        int,
  p_correct       int
) returns boolean
```

The function runs as a single transaction with `security definer` and `set search_path = public`:
1. `update predictions set scored = true, points_awarded = p_points, correct_picks = p_correct where id = p_prediction_id and scored = false returning discord_username, display_name`.
2. If no row is returned, the prediction is already scored, so the function returns `false` and changes nothing.
3. Otherwise it runs `insert into leaderboard ... on conflict (discord_username) do update set total_points = leaderboard.total_points + excluded.total_points, correct_picks = ..., events_played = leaderboard.events_played + 1, display_name = excluded.display_name, updated_at = now()`, then returns `true`.

Marking the prediction and incrementing the totals in one transaction means a retried run or a double execution cannot award points twice. Only n8n workflow 3 calls this RPC. Flask never does.

### 4.5 Security
- Enable RLS on all three tables with **no** policies for `anon`/`authenticated`. n8n and Flask connect with the **service role** key, which bypasses RLS. The React app never talks to Supabase directly and never sees a Supabase key.
- `revoke execute on function increment_leaderboard_points from anon, authenticated;`

### 4.6 `seed.sql`
One `upcoming` event dated 3 days after the seed is run (`now() + interval '3 days'`), with 4 matches (one flagged `is_main_event`) and a Wikipedia URL, so the whole pipeline can be tested.

## 5. Workflows

General rules for all three JSON files (unchanged from v1):
- They contain the top-level keys `name`, `nodes`, `connections`, `settings`, `active: false` and `pinData: {}`. Each node has `id` (a UUID), `name`, `type`, `typeVersion`, `position` and `parameters`.
- Use the core node types named in the intent: `n8n-nodes-base.scheduleTrigger`, `.supabase`, `.discord`, `.formTrigger`, `.httpRequest`, `.code`. Plumbing nodes may be used: `.if`, `.set`, `.splitInBatches`/`.splitOut`, `.noOp`, `.form`, `.webhook`, `.respondToWebhook`, `.stickyNote`. The LLM step needs LangChain nodes (see 5.3).
- Credentials are referenced by name with placeholder IDs: `Supabase account`, `Discord Webhook`, `OpenRouter` (an OpenAI-type credential, see §6) and `Prediction Webhook Auth` (Header Auth). The user picks the real credentials after import.
- Configuration that is not a secret is read from `$env` (see §6). No URLs or keys are hard-coded.
- Every Discord message is built in a Code or Set node and is at most 2,000 characters. The leaderboard shows the top 10.
- Sticky notes on the canvas explain each section.

### 5.1 `1-pre-show-notifier.json`

**Trigger:** Schedule, every 6 hours.

| # | Node | Type | Behaviour |
|---|---|---|---|
| 1 | Every 6 Hours | scheduleTrigger | |
| 2 | Get Upcoming Events | supabase (getAll, `events`, string filter) | PostgREST filter: `status=eq.upcoming&notified_at=is.null&event_date=gt.<now>&event_date=lte.<now + NOTIFY_WINDOW_HOURS>&order=event_date.asc`. There is no separate "Has Events?" node: when Supabase returns no rows, n8n doesn't run the downstream nodes, so the workflow ends quietly. |
| 3 | Build Message | code | Per event: name, deadline as a Discord timestamp `<t:unix:F>` plus `<t:unix:R>`, the numbered match card, and the pick link `PICKS_URL_TEMPLATE` with `{slug}` replaced. If the message would exceed 2,000 characters, match lines are dropped from the end. Mentions and markdown are neutralized. |
| 4 | Post to Discord | discord v2 (webhook, `sendLegacy`) | Sends the message |
| 5 | Mark Notified | supabase (update, `events`) | `notified_at = now()` where `id` = the event's id |

Acceptance: if the same event is in range for two consecutive runs, exactly one Discord message is posted.

### 5.2 `2-prediction-collector.json`

**Changed in v2.** Flask is now the only validator. This workflow has two independent triggers and no validation or database logic of its own.

**Path A: fallback form.** This is for users who would rather not use the web app.

| # | Node | Type | Behaviour |
|---|---|---|---|
| A1 | Prediction Form | formTrigger, path `wwe-predictions` | Same fields as v1: a hidden `event` filled from `?event=`, a required `Discord Username`, and optional `Match 1 Winner` … `Match 8 Winner`. Response mode is `lastNode`. |
| A2 | Build Payload | code | Turns the fields into `{ event_slug, discord_username, picks: { "1": "...", ... } }` and drops empty picks |
| A3 | Submit to API | httpRequest POST `{{$env.API_BASE_URL}}/api/predictions` | Header `X-Client: n8n-form`. Returns the full response and never errors on a 4xx/5xx status. |
| A4 | Accepted? | if | statusCode is 200 or 201 |
| A5a | Success Page | form (completion) | "Picks saved. You can resubmit until bell time." |
| A5b | Error Page | form (completion) | Shows `body.error.message` from Flask |

Path A doesn't post to Discord. Flask notifies Path B after every successful save, whichever client submitted it.

**Path B: confirmation.**

| # | Node | Type | Behaviour |
|---|---|---|---|
| B1 | Prediction Saved | webhook POST `/webhook/prediction-saved` | Header Auth credential: `X-Webhook-Secret` must equal `N8N_WEBHOOK_SECRET` |
| B2 | Respond 204 | respondToWebhook | Responds before posting to Discord, so Flask never waits on Discord |
| B3 | Build Confirmation | code | "✅ **{display_name}** locked in picks for **{event_name}** ({pick_count} matches)". If `is_update` is true, it says "updated their picks" instead. Picks are **not** shown, and mentions and markdown are neutralized. |
| B4 | Discord Confirmation | discord v2 (webhook) | |

Acceptance: a submission after `event_date`, from either client, is rejected by Flask and writes nothing. Resubmitting before the deadline replaces the earlier picks without adding a row, and produces one "updated" confirmation in Discord.

### 5.3 `3-post-show-scorer.json`

**Trigger:** Schedule, every hour. This is the v1 flow with one change: node 8a now uses OpenRouter.

| # | Node | Type | Behaviour |
|---|---|---|---|
| 1 | Hourly | scheduleTrigger | |
| 2 | Get Finished Events | supabase (getAll, `events`, string filter) | `status=in.(upcoming,locked)&event_date=lt.<now - RESULTS_DELAY_HOURS>` (default 4) |
| 3 | Lock Events | supabase (update) | `status = locked` for each event (has no effect if already locked) |
| 4 | Loop Events | splitInBatches v3 | Processes one event at a time. Every branch, including skips, returns here. |
| 5 | Has Saved Results? | if | If an earlier run saved complete results but failed before finishing scoring, those results are reused, so a retry never asks the LLM again or gets a different answer. In that case it goes straight to node 13. |
| 6 | Build Source URL | code | Wikipedia (`*.wikipedia.org/wiki/<title>`): becomes `…/w/api.php?action=parse&page=<title>&prop=wikitext&format=json&formatversion=2&redirects=1`. Cagematch: the URL is used as given. |
| 7 | Fetch Results Page | httpRequest | `User-Agent` set from `SCRAPER_USER_AGENT`, 30s timeout, text response. If the request fails, the workflow continues with the error item. |
| 8 | Trim Content | code | Wikitext: keeps the `== Results ==` section and removes `<ref>` tags and comments. HTML: strips tags. Truncates to 15k characters. |
| 9 | Has Content? | if | If there is less than 200 characters of usable text, it skips this event, which is retried next hour |
| 10 | Extract Winners | `@n8n/n8n-nodes-langchain.chainLlm` v1.5, `hasOutputParser: true` | The system message has no `{}` characters, because older chain versions treat braces as template variables. The user message contains the event, the card JSON and the scraped text. The instructions forbid guessing: if a match isn't in the text, the model must return `outcome: "unknown"`. If the node errors, the workflow continues. |
| 10a | OpenRouter Chat Model | `@n8n/n8n-nodes-langchain.lmChatOpenAi` **v1.2** | The OpenAI-type credential `OpenRouter` has **Base URL `https://openrouter.ai/api/v1`** set *in the credential*, not in the node's `options.baseURL`, which newer n8n checks against the credential. The model is the resource locator `{mode: "id", value: "={{ $env.LLM_MODEL }}"}`, with temperature 0. v1.2 is used because v1.3 defaults to OpenAI's Responses API, which OpenRouter doesn't fully support. |
| 10b | Structured Output Parser | `@n8n/n8n-nodes-langchain.outputParserStructured` v1.2 | `schemaType: manual`, using the JSON schema below |
| 11 | Check Results | code | Re-checks every result against the card. Winners are matched to the participant list ignoring case and accents. A winner who isn't a participant is changed to `unknown`. Sets `complete = event_complete && no unknown`. |
| 12 | Results Complete? | if | If false, the event is skipped, stays `locked`, and is retried next hour |
| 12a | Save Results | supabase (update, auto-map) | Writes `events.results` (jsonb) |
| 13 | Scoring Context | code | Both branches meet here. Outputs the event id, card and results used by the nodes after it. |
| 14 | Get Predictions | supabase (getAll `predictions`, `event_id=eq.…&scored=eq.false`) | `alwaysOutputData`, so the loop continues even when nobody submitted picks |
| 15 | Calculate Points | code | Applies the scoring rules (§5.4) and outputs `{ prediction_id, points, correct }` per prediction. With no predictions, it outputs one placeholder item. |
| 16 | Has Scores? | if | Placeholder item → goes directly to node 18 |
| 17 | Increment Leaderboard | httpRequest POST `{SUPABASE_URL}/rest/v1/rpc/increment_leaderboard_points` (Supabase credential) | Called once per prediction. If a call fails, the run stops before node 18, so the next hour retries, and the RPC skips anything already scored. |
| 18 | Mark Event Scored | supabase (update), `executeOnce` | `status = scored`, `scored_at = now()` |
| 19 | Get Leaderboard | supabase (getAll `leaderboard`, `order=total_points.desc,correct_picks.desc,display_name.asc`, limit 10) | `alwaysOutputData` |
| 20 | Build Announcement | code | Event name, the results (one line per match), the top 3 scorers this event, the overall top 10 with competition ranking and 🥇🥈🥉, and a link to `{APP_BASE_URL}/leaderboard`. At most 2,000 characters. |
| 21 | Post Leaderboard | discord v2 (webhook) | Then loops back to node 4 |

**LLM output schema:**

```json
{
  "event_complete": true,
  "results": [
    { "match_no": 1, "winner": "Cody Rhodes", "outcome": "win" }
  ]
}
```

`outcome` is one of `win`, `draw`, `no_contest` or `unknown`. `winner` is null unless `outcome = win`, and when present it must be one of that match's `participants`.

The Calculate Points node also re-checks that every winner is in `participants` and treats any winner that isn't as `unknown`. This guards against LLM hallucination.

### 5.4 Scoring rules

These are constants at the top of the Calculate Points Code node, which is the only place points are computed:

| Rule | Points |
|---|---|
| Correct winner | 10 |
| Correct main-event winner (`is_main_event`) | 20 (instead of 10) |
| Perfect card: every scorable match correct, with at least 3 scorable matches | +25 bonus |
| Draw / no contest | The match is unscorable. Nobody gets points and it doesn't count against a perfect card. |
| No pick for a match | 0 |

`correct_picks` counts the correct winners and does not include the bonus.

## 6. Flask backend (`backend/`)

### 6.1 Stack
- Python 3.11+, Flask 3, `supabase` (supabase-py), `flask-cors`, `flask-limiter`, `pydantic` v2 for validating request bodies, `requests` for the n8n webhook and OpenRouter, `python-dotenv`, and `gunicorn` in production.
- Tests use `pytest`, with the Supabase client mocked through the app factory. `services/picks.py` contains pure functions tested without mocks.
- `requirements.txt` pins exact versions.

### 6.2 Conventions
- Every response is JSON. Errors use the form `{ "error": { "code": "deadline_passed", "message": "Picks for WrestleMania closed at 2026-04-05T23:00:00Z." } }`.
- Status codes: `400 validation_error`, `401 unauthorized`, `404 not_found`, `409 deadline_passed` or `409 not_editable`, `429 rate_limited`, `503 ai_disabled` or `503 ai_unavailable`, `500 internal_error`. Stack traces are never returned.
- Every response that includes an event also carries `server_time` (ISO 8601 UTC), so the React countdown can correct for a wrong client clock.
- Timestamps are ISO 8601 UTC throughout.
- CORS allows only the origins in `CORS_ORIGINS` (a comma-separated list), on `/api/*`, for methods `GET, POST, OPTIONS` and headers `Content-Type, X-Admin-Key, X-Client`. No credentials or cookies are used.
- Rate limits are applied per IP: `POST /api/predictions` 10/min, admin 30/min, AI endpoints 5/min, and everything else 120/min. In development the limiter stores counts in memory. A `RATELIMIT_STORAGE_URI` (e.g. Redis) can be set for multi-worker deploys.

### 6.3 Endpoints

**`GET /api/health`** returns `{ "ok": true, "ai_enabled": bool }`. The React app uses `ai_enabled` to decide whether to show the AI panels.

**`GET /api/events`**
- Query: `status` is a comma-separated list, defaulting to `upcoming,locked,scored`. `limit` defaults to 20 and is capped at 100.
- Ordering: upcoming events by `event_date` ascending first, then the rest by `event_date` descending.
- Returns `{ server_time, events: [{ slug, name, event_date, status, match_count, results_ready }] }`.

**`GET /api/events/<slug>`**
- Returns `{ server_time, event: { slug, name, event_date, status, matches, results, results_source_url }, prediction_count, standings }`.
- `results` is null unless `status = scored`.
- `standings` is null unless the event is scored. When scored, it is `[{ rank, display_name, points_awarded, correct_picks }]`, ordered by points.
- **Nobody's picks are ever returned.** The deadline means picks are private before bell time, and since identity is self-reported, they stay private afterwards too.

**`POST /api/predictions`**
- Body: `{ "event_slug": str, "discord_username": str (2–32 chars), "picks": { "<match_no>": "<name>" } }`.
- Steps, all in `services/picks.py`:
  1. Load the event. Return 404 if it isn't found.
  2. **Deadline:** if `now_utc >= event_date` or `status != 'upcoming'`, return 409 `deadline_passed`.
  3. Canonicalize the picks. Every key must be a `match_no` on the card. Every value is matched against that match's `participants`: case-insensitive, ignoring extra whitespace and accents, then exact, then a unique prefix or substring. A pick that can't be resolved returns 400 with a list of which matches failed. At least one pick is required.
  4. Upsert into `predictions` on `(event_id, discord_username)`, with `discord_username` lowercased and trimmed, the original text in `display_name`, and `updated_at = now()`. `submitted_at` is only set on insert.
  5. Notify n8n. This is a best-effort call: a POST to `N8N_PREDICTION_WEBHOOK_URL` with header `X-Webhook-Secret` and body `{ event_name, event_slug, display_name, pick_count, is_update }`, with a 3s timeout. A failure is logged and does not fail the request. If the URL isn't set, the call is skipped.
- Returns `201` on insert or `200` on update: `{ prediction: { event_slug, display_name, picks (canonical), updated_at }, is_update }`.

**`GET /api/leaderboard`**
- Query: `limit` defaults to 50 and is capped at 200.
- Returns `{ standings: [{ rank, display_name, total_points, correct_picks, events_played }], updated_at }`.
- Ordering is `total_points desc, correct_picks desc`. Ranking is standard competition ranking (1, 2, 2, 4): two users share a rank only if both values are equal.

**`POST /api/admin/events`**
- Protected by the header `X-Admin-Key`, compared with `hmac.compare_digest` against `ADMIN_API_KEY`. If `ADMIN_API_KEY` isn't set, every admin route returns 401.
- The request upserts by `slug`. If the slug doesn't exist, the event is created; if it does, the event is edited.
- Body: `{ slug, name, event_date, results_source_url?, matches: [{ match_no, title, participants[], is_main_event }] }`.
- Validation:
  - `slug` must match `^[a-z0-9-]{3,64}$`.
  - On create, `event_date` must be in the future.
  - There must be 1–15 matches with unique `match_no` values. Each match needs 2–8 unique, non-empty participants.
  - At most one match can have `is_main_event`.
  - `results_source_url` must be an `https` URL on `wikipedia.org` or `cagematch.net`.
  - A warning, not an error, is returned if there are more than 8 matches, because the n8n fallback form only has 8 slots.
- Edit rules:
  - While `status = upcoming`, every field is editable.
  - While `status = locked`, only `results_source_url` is editable, so a bad source can be fixed before scoring. Anything else returns 409 `not_editable`.
  - Once `status = scored`, nothing is editable and the request returns 409.
  - `status`, `results`, `notified_at` and `scored_at` can't be set through the API.
- Returns `201` or `200` with `{ event, warnings: [] }`.

**AI endpoints (optional).** These only work when `OPENROUTER_API_KEY` is set. Without it they return 503 `ai_disabled`, and React hides the AI panels.
- `GET /api/events/<slug>/preview` works for `upcoming` and `locked` events. It returns a short prediction-neutral preview per match: `{ previews: [{ match_no, text }], model, cached }`.
- `GET /api/events/<slug>/recap` works only for `scored` events. It returns a recap built from the stored `results`, with no scraping: `{ recap, model, cached }`.
- Calls go to `https://openrouter.ai/api/v1/chat/completions` with model `LLM_MODEL`, a 20s timeout, and headers `HTTP-Referer: APP_BASE_URL` and `X-Title: WWE Fantasy League`. Prompts are fixed templates filled only with event data. No user input reaches the prompt.
- Responses are cached in process with a TTL of `AI_CACHE_TTL_SECONDS` (default 21600). The cache key is the slug plus a hash of the matches, or of the results for recaps. Each worker keeps its own cache, which is acceptable for v1.

## 7. React frontend (`frontend/`)

### 7.1 Stack
- Vite, React 18, TypeScript, React Router. Styling is plain CSS with custom properties. There is no UI framework and no state library; data is fetched with plain `fetch` through `src/api.ts`, plus small hooks.
- `VITE_API_BASE_URL` defaults to `""`, which means same-origin `/api`. In development, `vite.config.ts` proxies `/api` to `http://localhost:5001`, so no CORS setup is needed locally.
- The React app only calls the Flask API. It contains no Supabase client and no secrets.

### 7.2 Routes

**`/` and `/events/:slug`: Active Event & Pick Sheet**
- `/` shows the next `upcoming` event, or the most recently scored event if none is upcoming, with a link to the leaderboard.
- The header shows the event name, the bell time in the viewer's local timezone, and a **live countdown** (days, hours, minutes and seconds). The countdown is corrected by the difference between `server_time` and the client clock.
- The match card has one `MatchCard` per match: its title, a "Main Event" badge, and a `WrestlerCard` button for each participant. Clicking a card selects it, and only one card per match can be selected. The cards are buttons that work with the keyboard, using `aria-pressed`. Instead of photos, each card shows a monogram of the wrestler's initials, so no images that may be copyrighted are used.
- Below the card are the Discord username field (remembered in `localStorage`) and a submit button showing "Submit N/M picks". Partial cards are allowed.
- Selections are saved in `localStorage` for each event and slug, so reloading the page or editing later keeps them. Picks are never fetched from the server.
- When the countdown reaches 0, the sheet becomes read-only and shows "Picks are locked". The server still makes the final decision: a 409 response shows the same locked state.
- API errors appear inline. A 400 response highlights the matches that failed.
- **Locked and scored states:** a locked event shows the card and says "Results pending". A scored event shows the results (with a winner badge) and the event standings.
- The AI preview panel (for upcoming events) and recap panel (for scored events) are collapsible. They are hidden when the API returns 503.

**`/leaderboard`: Live Leaderboard**
- A table of rank, name, total points, correct picks and events played, with 🥇🥈🥉 for the top 3.
- It refetches every 60s while the tab is visible.
- Below the table is a list of past events (`GET /api/events?status=scored`). Expanding one shows `ResultsList` and that event's standings from `GET /api/events/<slug>`.

**`/admin`: Admin Event Manager**
- The page asks for the admin key, which is kept in `sessionStorage` only and sent as `X-Admin-Key`. A 401 response clears it.
- It lists events, each with an "Edit" button that loads the event into the form. Fields that can't be changed in the current status are disabled, following the edit rules in §6.3.
- The form has the slug (auto-generated from the name, and editable), the name, `event_date` (local datetime input, converted to UTC), the results source URL, and a match list that can be reordered. Each match has a title, participants added as chips, and a main-event toggle.
- On submit, server-side validation errors appear next to their fields. Warnings, such as more than 8 matches, are shown without blocking.

### 7.3 Quality
- The layout works on phones down to 360px wide, because most traffic comes from Discord links on phones.
- Basic accessibility: semantic headings, visible focus styles, and labelled inputs.
- `npm run build` produces a static `dist/` folder that can be deployed to any static host. A `/*` rewrite to `index.html` is documented so client-side routes work.

## 8. Configuration

### 8.1 n8n credentials
| Credential | Type | Used by | Notes |
|---|---|---|---|
| Supabase account | Supabase API | 1, 3 | Project URL + **service role** key |
| Discord Webhook | Discord Webhook | 1, 2, 3 | Webhook URL of the league channel |
| OpenRouter | OpenAI API | 3 | API key `OPENROUTER_API_KEY`, Base URL `https://openrouter.ai/api/v1` |
| Prediction Webhook Auth | Header Auth | 2 (Path B) | Name `X-Webhook-Secret`, value `N8N_WEBHOOK_SECRET` |

### 8.2 n8n variables (`$env`)
| Name | Example | Used by |
|---|---|---|
| `SUPABASE_URL` | `https://xyz.supabase.co` | 3 (RPC call) |
| `API_BASE_URL` | `https://api.example.com` | 2 (Path A) |
| `APP_BASE_URL` | `https://league.example.com` | 3 (leaderboard link) |
| `PICKS_URL_TEMPLATE` | `https://league.example.com/events/{slug}` | 1. Can be set to the n8n form URL `…/form/wwe-predictions?event={slug}` instead. |
| `NOTIFY_WINDOW_HOURS` | `72` | 1 |
| `RESULTS_DELAY_HOURS` | `4` | 3 |
| `LLM_MODEL` | `anthropic/claude-sonnet-4.5` | 3. This can be any OpenRouter model slug. |
| `SCRAPER_USER_AGENT` | `wwe-fantasy-bot/1.0 (+repo URL)` | 3 |

On self-hosted n8n, `N8N_BLOCK_ENV_ACCESS_IN_NODE` must be `false` for `$env` to work. The README must say this. The root `.env.example` lists all of these with placeholder values, plus the credential secrets (`SUPABASE_SERVICE_ROLE_KEY`, `DISCORD_WEBHOOK_URL`, `OPENROUTER_API_KEY` and `N8N_WEBHOOK_SECRET`), with comments saying which ones go into n8n credentials.

### 8.3 Backend (`backend/.env.example`)
| Name | Required | Example / default |
|---|---|---|
| `SUPABASE_URL` | yes | `https://xyz.supabase.co` |
| `SUPABASE_SERVICE_ROLE_KEY` | yes | — |
| `ADMIN_API_KEY` | yes for admin | A long random string (the README shows `python -c "import secrets;print(secrets.token_urlsafe(32))"`) |
| `CORS_ORIGINS` | yes | `http://localhost:5173` |
| `N8N_PREDICTION_WEBHOOK_URL` | no | `https://n8n.example.com/webhook/prediction-saved` |
| `N8N_WEBHOOK_SECRET` | with the above | Same value as in the n8n credential |
| `OPENROUTER_API_KEY` | no | Enables the AI endpoints |
| `LLM_MODEL` | no | `anthropic/claude-sonnet-4.5` |
| `APP_BASE_URL` | no | `http://localhost:5173` (sent as the OpenRouter `HTTP-Referer`) |
| `AI_CACHE_TTL_SECONDS` | no | `21600` |
| `RATELIMIT_STORAGE_URI` | no | `memory://` |
| `PORT` | no | `5001`. Port 5000 is avoided because macOS AirPlay uses it. |

`config.py` checks the required variables at startup and exits with a clear message if any are missing.

### 8.4 Frontend (`frontend/.env.example`)
| Name | Example |
|---|---|
| `VITE_API_BASE_URL` | Empty in dev, which uses the proxy. In production it is `https://api.example.com`. |

`VITE_*` values end up in the public bundle, so no secret ever goes in this file.

## 9. README.md contents

1. Title, one-paragraph pitch, and badges (n8n, Supabase, Discord, Flask, React, OpenRouter).
2. Features list and screenshots (placeholders until the images exist).
3. Architecture: the Mermaid diagram and "Who owns what" table from §1 and §3, plus a short description of each workflow and service.
4. Prerequisites: an n8n instance (with a version that has Form Trigger v2+ and LangChain nodes), a Supabase project, a Discord webhook, an OpenRouter API key, Python 3.11+, and Node 20+.
5. Setup, in order:
   1. **Database:** run `database/schema.sql` in the Supabase SQL editor, and optionally `seed.sql`.
   2. **Backend:**
      ```bash
      cd backend
      python -m venv .venv && source .venv/bin/activate
      pip install -r requirements.txt
      cp .env.example .env   # fill in
      flask --app wsgi run --port 5001 --debug
      ```
   3. **Frontend:**
      ```bash
      cd frontend
      cp .env.example .env
      npm install && npm run dev   # http://localhost:5173
      ```
   4. **Discord:** create the webhook.
   5. **n8n:** create the four credentials (§8.1), set the variables (§8.2), import the three workflows (*Workflows → Import from File*), select credentials on each node, copy the production webhook URL of workflow 2 Path B into the backend's `N8N_PREDICTION_WEBHOOK_URL`, and activate the workflows.
   6. **Connectivity:** n8n must be able to reach Flask (Path A), and Flask must be able to reach n8n (Path B). If n8n Cloud is used while Flask runs locally, expose Flask with a tunnel such as `cloudflared` or `ngrok` and set `API_BASE_URL` to the tunnel URL.
6. Running in production: Flask behind `gunicorn -w 2 -b 0.0.0.0:$PORT wsgi:app` on any PaaS, and `frontend/dist` on a static host with the SPA rewrite. Set `CORS_ORIGINS` to the frontend's origin.
7. Adding an event: use the `/admin` page. An SQL `insert` example is included as an alternative.
8. Scoring rules table.
9. Environment variable tables (§8).
10. API reference, summarizing §6.3 with a `curl` example for each endpoint.
11. Testing end-to-end:
    1. Create an event through `/admin`.
    2. Submit picks through the React app and through the fallback form, and check the Discord confirmations.
    3. Move `event_date` to the past in SQL, and point the event at a past PLE's Wikipedia page.
    4. Run workflow 3 manually.
    5. Check the leaderboard page.

    The backend tests run with `cd backend && pytest`.
12. Troubleshooting: `$env` blocked; CORS errors (check `CORS_ORIGINS`); the RPC returning 404 because the schema wasn't run; no Discord confirmation (webhook URL or secret mismatch, or workflow 2 not active); OpenRouter 401/402 errors (key or credits); the LLM returning `unknown` because results weren't published yet; and Discord's 2,000-character limit.
13. Roadmap: slash commands, prop bets, seasons, and Discord OAuth for identity. Then the license (MIT).

## 10. Acceptance criteria

**Database & n8n**
- [ ] `schema.sql` runs without errors on a fresh Supabase project and runs again without errors.
- [ ] Each workflow JSON imports into current n8n without "unknown node" or "unrecognized node" errors.
- [ ] Seed event → workflow 1 posts exactly one announcement, linking to the React pick sheet, and sets `notified_at`.
- [ ] Workflow 3 runs against a real past-PLE Wikipedia page through OpenRouter, using the model in `LLM_MODEL`. It extracts the winners, scores the predictions, updates the leaderboard, and posts the standings.
- [ ] Changing `LLM_MODEL` to another OpenRouter slug works without editing the workflow.
- [ ] Running workflow 3 a second time on the same event changes no points (the RPC returns `false`, and the event's `status = scored` excludes it).
- [ ] If results are missing or ambiguous, the event stays `locked` and nothing is scored.

**Backend**
- [ ] `pytest` passes. It covers deadline enforcement, matching picks to the card (exact, case, accents, unique prefix, ambiguous, unknown), the upsert's insert and update, admin auth, and the admin edit rules for each status.
- [ ] `POST /api/predictions` before the deadline returns 201, and resubmitting returns 200 with `is_update: true`. There is still only one row.
- [ ] `POST /api/predictions` at or after `event_date` returns 409 and writes nothing, even while `status` is still `upcoming`.
- [ ] A saved prediction triggers exactly one Discord confirmation through n8n Path B. If n8n is down, the request still succeeds.
- [ ] No endpoint returns another user's picks.
- [ ] `POST /api/admin/events` without a valid key returns 401. Editing a `locked` event's matches returns 409.
- [ ] AI endpoints return 503 `ai_disabled` without `OPENROUTER_API_KEY`. With it, a second identical request returns `cached: true`.
- [ ] A request from an origin not in `CORS_ORIGINS` is blocked by the browser.

**Frontend**
- [ ] The pick sheet shows a live countdown, allows exactly one selection per match, keeps selections after a reload, and submits successfully.
- [ ] When the countdown reaches zero, the sheet locks without a reload, and a submission the server rejects with 409 shows the locked state.
- [ ] The leaderboard shows tied ranks correctly and updates within 60s after workflow 3 runs.
- [ ] The admin page creates an event that then appears on `/` and in the workflow 1 announcement.
- [ ] Every page works at a width of 360px and can be used with the keyboard alone.

**General**
- [ ] No secrets are stored in the repo, the workflow JSON or the frontend bundle.

## 11. Risks & open questions

| Item | Decision / mitigation |
|---|---|
| **Changed from the intent:** the deadline check (`$now < event_date`) moved from n8n to Flask | This keeps a single validator for both clients. Because of it, the fallback form depends on Flask being up. |
| Free-text picks on the fallback form are error-prone | The React app's clickable cards make it the main path. Flask still matches typed names against the card for the form. |
| Identity is a self-reported username, so it can be impersonated | Accepted for v1. Picks are never shown, which limits the harm. Discord OAuth is on the roadmap. |
| The admin key is kept in the browser | It is held in `sessionStorage` only, sent over HTTPS, compared in constant time and rate-limited. It is a shared secret, not per-user authentication. |
| Spam submissions | Requests are rate-limited per IP, and the unique constraint means at most one row per user per event. |
| Scraped pages change format, and Wikipedia can lag behind the show | The LLM extracts from known matches, results that aren't `unknown` are required before scoring, and the hourly retry covers delays. |
| OpenRouter model availability, cost and credits | The model is one env var. Previews and recaps are optional and cached. The scorer retries hourly if a call fails. |
| Cagematch terms and rate limits | Wikipedia is the default. Cagematch is fetched at most hourly, once per event, with a polite User-Agent. |
| Matches added or changed on the night | The admin page allows edits until bell time. Picks for removed matches are ignored by the scorer. |
| The AI cache is kept per worker | Accepted for v1. A shared cache (Redis) is optional, as is the rate limiter's shared storage. |
| LangChain node types aren't in the intent's list of node types | They are required for the "AI Agent/LLM + structured output parser" step. The README notes the minimum n8n version. |
