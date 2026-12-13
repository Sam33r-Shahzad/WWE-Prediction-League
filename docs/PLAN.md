# Implementation Plan

Builds the repository described in `docs/spec.md` (v2). Section references (§) point to the spec.
Status: Phases 0–6 complete (2026-12-13). Live checks pending: see the end of this file.

## Approach

- Build from the bottom of the stack up: database, then backend, then frontend, then workflows, then docs. Each phase ends with a check that can run on this machine without any accounts.
- Checks that need live services (Supabase, n8n, Discord, OpenRouter) are collected at the end of this plan, so you can run them once your credentials are in place.
- Local toolchain: Python 3.14.7, Node 24.14, npm 11.9. The code targets Python 3.11+ and Node 20+ as the spec says, and the pinned dependencies must ship wheels for 3.14 (pydantic ≥ 2.12).

## Phase 0: Scaffolding

| File | Notes |
|---|---|
| `.gitignore` | `.env`, `.venv/`, `__pycache__/`, `node_modules/`, `dist/`, `.DS_Store` |
| `.env.example` | n8n variables and credential secrets (§8.2) |

Running `git init` is optional and left to you. No commits are made unless you ask for them.

## Phase 1: Database (§4)

| File | Contents |
|---|---|
| `database/schema.sql` | `pgcrypto` extension, the three tables with their constraints, the `status` check, the `(status, event_date)` index, the `increment_leaderboard_points` RPC (`security definer`, `search_path = public`), RLS turned on with no policies, and `revoke execute` from `anon`/`authenticated` |
| `database/seed.sql` | One upcoming event at `now() + 3 days` with 4 matches (one main event) and a Wikipedia URL. It is safe to re-run: `on conflict (slug) do update`. |

**Check:** if Docker or a local Postgres is available, run the schema twice, then the seed. Then call the RPC twice on one prediction and confirm the results are `true` and then `false`, and that the leaderboard total only went up once. If neither is available, this check moves to the live checks.

## Phase 2: Flask backend (§6)

Order of work:

1. **Foundation:** `requirements.txt` (exact pins), `.env.example`, `wsgi.py`, `app/config.py` (fails fast when a required variable is missing), `app/errors.py` (`ApiError` and the JSON error format), and `app/__init__.py` (`create_app(config=None, repo=None)` with CORS, the rate limiter and the error handlers), plus `routes/health.py`.
2. **Data access:** `app/db.py` is a `Repo` class that wraps supabase-py, with one method per query:
   - `get_event_by_slug`
   - `list_events`
   - `get_prediction`
   - `upsert_prediction`
   - `count_predictions`
   - `event_standings`
   - `leaderboard`
   - `upsert_event`

   Routes depend only on `Repo`, which keeps them independent of supabase-py's query builder.
3. **Pure logic:** `services/picks.py` (deadline check, name normalization with case, whitespace and accents, the exact → prefix → substring matching order, and errors that name each failing match), and `services/events.py` (validating admin payloads, edit rules by status, and the warning for more than 8 matches).
4. **Routes:** `events.py`, `predictions.py`, `leaderboard.py` (competition ranking) and `admin.py` (`hmac.compare_digest`).
5. **Side services:** `services/notify.py` (best-effort POST to n8n with a 3s timeout that logs failures and never raises) and `services/openrouter.py` (fixed prompt templates, a 20s timeout, and a TTL cache keyed by the slug plus a hash of the content). After those, the preview and recap routes.
6. **Tests:** `tests/conftest.py` passes an in-memory `FakeRepo` to `create_app`.
   - `test_picks.py` covers matching and the deadline at its boundary.
   - `test_predictions_api.py` covers 201, 200 with `is_update`, 409 at and after the deadline while the status is still `upcoming`, 400 with a list of the failing matches, n8n being down without failing the request, and no picks appearing in any response.
   - `test_admin_api.py` covers 401, create, edits per status and the warning.
   - `test_ai_api.py` covers the 503 `ai_disabled` response and `cached: true`, with OpenRouter mocked.

**Implementation decision:** `is_update` is set by checking for an existing row before the upsert. The schema can't tell an insert from an update by itself, and the schema stays unchanged. If two submissions race, the only effect is the wording of a Discord message.

**Check:** in a venv, `pip install -r requirements.txt && pytest` passes, and `flask --app wsgi run` starts and answers `/api/health`.

## Phase 3: React frontend (§7)

The files are written by hand rather than with interactive `create-vite`.

1. `package.json` (React 18, React Router 6, TypeScript, Vite), `tsconfig.json`, `vite.config.ts` (proxies `/api` to `:5001`), `index.html`, `.env.example`.
2. `src/types.ts`, plus `src/api.ts`: a typed `fetch` wrapper that turns the `{error}` body into an `ApiError` carrying `status`, `code` and `details`, and attaches `X-Admin-Key` on admin calls.
3. Components:
   - `Countdown`, which is corrected by `server_time` and calls `onExpire`.
   - `WrestlerCard`, a button with `aria-pressed` and an initials monogram.
   - `MatchCard`, which allows one selection per match and shows a main-event badge and an error highlight.
   - `ResultsList`.
4. Pages:
   - `PickSheet`, which has upcoming, locked and scored states, `localStorage` for the username and picks, a lock when the countdown expires, and the AI panel.
   - `Leaderboard`, which polls every 60s while the tab is visible and lists past events that expand.
   - `Admin`, which keeps the key in `sessionStorage` and has an event list and an editor with participant chips, reordering, and fields disabled by status.
5. `styles.css`: custom properties, a mobile-first layout with a 360px minimum, and visible focus styles.

**Check:** `npm install && npm run build` (which includes `tsc --noEmit`) passes. Run `npm run dev` with Flask and the seed event, click through all three pages, and submit picks end to end.

## Phase 4: n8n workflows (§5)

1. **Check node definitions first.** Before writing any JSON, check every node's current `typeVersion` and parameter names against the n8n source. Areas that need extra care:
   - the Discord v2 webhook-mode operation;
   - Form Trigger hidden fields (v2.2+);
   - the `lmChatOpenAi` model resource locator and its `baseURL` option;
   - the `chainLlm` output parser input;
   - `splitInBatches` v3 loop outputs.
2. Write `1-pre-show-notifier.json`, `2-prediction-collector.json` (Path A form → Flask, Path B webhook → Discord) and `3-post-show-scorer.json`, node for node as in §5. Every config value comes from `$env`, and credentials are referenced by name with placeholder IDs. Sticky notes explain each section.
3. Write `scripts/validate_workflows.py`, a small checker that is kept in the repo. It confirms that:
   - each file parses;
   - the required top-level keys are present;
   - node IDs are unique UUIDs;
   - every connection points to an existing node name;
   - every node type is on the allowed list;
   - no file contains a secret-looking string.

**Check:** the validator passes. Importing the workflows into n8n is one of the live checks.

## Phase 5: Docs (§9)

`README.md` covers every item listed in §9: the Mermaid diagram, the ownership table, setup in order, running locally and in production, an API reference with curl examples, end-to-end testing and troubleshooting.

**Check:** every env var mentioned in the code appears in the README tables and in the matching `.env.example`. A grep script checks this.

## Phase 6: Final pass against §10

- Tick every acceptance criterion that can be checked offline, using pytest, the build, the validator, and a secret scan with `grep` for key patterns across the repo and `frontend/dist`.
- Report which criteria still need live services.

## Results of the local checks

| Phase | Check | Result |
|---|---|---|
| 1 | `schema.sql` run twice and `seed.sql` run twice on a throwaway Postgres 18, both plain and with Supabase-style roles; RPC called twice; constraints tested | ✅ RPC returned `true` then `false`, with the leaderboard counted once; `anon` denied execute; RLS on |
| 2 | `pytest` (58 tests) on Python 3.11, 3.12 and 3.14; server smoke test; startup with missing config | ✅ All passed. Missing config exits with a clear message. |
| 2 | Exact PostgREST requests from `SupabaseRepo`, recorded with a mock transport | ✅ Upsert sends `on_conflict` and `missing=default`; count uses a HEAD request |
| 3 | `npm run build` (tsc + Vite); 27 checks in headless Chrome at 360px against the real Flask app with an in-memory repo | ✅ All passed: countdown, one pick per match, persistence, keyboard use, lock at zero, tied ranks, admin create/edit rules, no horizontal overflow |
| 4 | `scripts/validate_workflows.py`, plus a negative test with a broken file | ✅ The real files are valid, and every problem in the broken file is reported |
| 4 | 22 logic checks running the Code-node JavaScript, including real WrestleMania 41 wikitext from Wikipedia | ✅ All passed: scoring rules, rejected invented winners, ranking, the 2,000-character limit, mention escaping |
| 5 | Every env var the code uses appears in the README and the matching `.env.example` | ✅ |
| 6 | Secret scan of the repo and `frontend/dist`; no `.env` files | ✅ |

Changes made during implementation, now reflected in the spec:
- `/api/health` also returns `ai_enabled`.
- The unused `TIMEZONE` variable was removed.
- The workflow node tables in spec §5 were updated to match the shipped workflows.

## Live checks (need your accounts)

1. Run `schema.sql` twice and then `seed.sql` in Supabase.
2. Import the three workflows into n8n and confirm there are no "unknown node" errors.
3. Run workflow 1 twice and confirm exactly one Discord post.
4. Submit picks through the React app and the fallback form. Confirm the Discord confirmations, and that a resubmission produces an "updated" message.
5. Move the seed event into the past, point it at a past PLE's Wikipedia page, run workflow 3 twice, and confirm points are counted only once.
6. Switch `LLM_MODEL` to another OpenRouter model slug and run workflow 3 again on a fresh event.

## Rough size

About 50 files: ~10 in Python plus 4 test files, ~15 in TypeScript/TSX, 3 workflow JSONs, 2 SQL files, a validator script, docs and config. The phases are independent enough to review one at a time.
