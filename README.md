# 🏆 WWE Prediction League

A prediction game for WWE fans. Pick who will win each match before the show starts, then let the app find the results, award the points and post the leaderboard to your Discord server.

Built with **React**, **Flask**, **Supabase**, **n8n**, **Discord** and **OpenRouter**.

> Fan-made project. Not affiliated with or endorsed by WWE.

![Leaderboard](assets/leaderboard.png)

## How it works

1. **An admin adds a show** on the `/admin` page: name, start time, matches and the Wikipedia link for the results.
2. **Discord gets an announcement** with the match card and a link to make picks.
3. **Players pick winners** on the website. There is no login, only a Discord username. Picks can be changed until the show starts.
4. **Picks close** automatically at the start time.
5. **Results come in by themselves.** A few hours later, n8n opens the Wikipedia page and AI reads who won each match.
6. **Points are added** and the results and leaderboard are posted to Discord.

AI only reads the winners. Regular code checks its answer, calculates the points and writes the Discord message. If a result is missing or unclear, nothing is scored and n8n tries again an hour later.

| Show announcement and pick confirmation | Results and leaderboard |
|---|---|
| ![Discord announcement](assets/discord-confirmation.png) | ![Discord results](assets/discord-results.png) |

### Points

| Prediction | Points |
|---|---|
| Correct winner | 10 |
| Correct main event winner | 20 |
| Every match correct (at least 3 matches) | +25 bonus |
| Draw or no contest | Not counted |

## The n8n workflows

**1. Pre-show notifier** runs every 6 hours. It announces each show starting in the next 72 hours, once.

![Pre-show notifier workflow](assets/1st-workflow.png)

**2. Prediction collector** posts a Discord confirmation when someone saves their picks. It also has a backup form for making picks without the website.

![Prediction collector workflow](assets/2nd-workflow.png)

**3. Post-show scorer** runs every hour. It picks up shows that started more than 4 hours ago, gets the winners, adds the points and posts the leaderboard.

![Post-show scorer workflow](assets/3rd-workflow.png)

## What you need

| | Used for |
|---|---|
| [Python](https://www.python.org/) 3.11+ | Backend |
| [Node.js](https://nodejs.org/) 20.19+ | Frontend |
| [Supabase](https://supabase.com/) project | Database |
| [n8n](https://n8n.io/), cloud or self-hosted | Workflows |
| Discord server where you can create a webhook | Messages |
| [OpenRouter](https://openrouter.ai/) API key | Reading results, plus optional AI previews and recaps |
| [ngrok](https://ngrok.com/) (optional) | Only for the backup form, when n8n is in the cloud and the backend is on your computer |

## Setup

### 1. Database

In Supabase, open **SQL Editor** and run [`database/schema.sql`](database/schema.sql). To add a demo show as well, run [`database/seed.sql`](database/seed.sql).

### 2. Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Fill in `backend/.env`:

| Variable | Value |
|---|---|
| `SUPABASE_URL` | Your Supabase project URL |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase secret (service role) key |
| `CORS_ORIGINS` | `http://localhost:5173` |
| `ADMIN_API_KEY` | A long random password for the `/admin` page |
| `N8N_PREDICTION_WEBHOOK_URL` | Production URL of the **Prediction Saved** node (from step 4) |
| `N8N_WEBHOOK_SECRET` | A long random string, also used in n8n |
| `OPENROUTER_API_KEY` | Optional. Turns on AI previews and recaps on the website |
| `LLM_MODEL` | Any [OpenRouter model](https://openrouter.ai/models) |

You can generate the random values with:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Start the backend:

```bash
flask --app wsgi run --port 5001
```

### 3. Frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173**.

### 4. n8n

1. Import the three files from [`workflows/`](workflows/).
2. Create these credentials and select them in the nodes that need them:

   | Credential | Type | Values |
   |---|---|---|
   | `Supabase account` | Supabase API | Project URL and secret key |
   | `Discord Webhook` | Discord Webhook | Your channel's webhook URL |
   | `OpenRouter` | OpenAI API | OpenRouter key, with base URL `https://openrouter.ai/api/v1` |
   | `Prediction Webhook Auth` | Header Auth | Name `X-Webhook-Secret`, value same as `N8N_WEBHOOK_SECRET` |

3. Set the values the workflows read from `$env`:

   | Variable | Example | Workflow |
   |---|---|---|
   | `SUPABASE_URL` | `https://your-project-ref.supabase.co` | 3 |
   | `API_BASE_URL` | Public backend URL, such as your ngrok URL | 2 (backup form) |
   | `APP_BASE_URL` | `http://localhost:5173` | 3 |
   | `PICKS_URL_TEMPLATE` | `http://localhost:5173/events/{slug}` | 1 |
   | `NOTIFY_WINDOW_HOURS` | `72` | 1 |
   | `RESULTS_DELAY_HOURS` | `4` | 3 |
   | `LLM_MODEL` | `anthropic/claude-sonnet-4.5` | 3 |
   | `SCRAPER_USER_AGENT` | `wwe-fantasy-bot/1.0` | 3 |

   - **Self-hosted n8n:** set them as environment variables, along with `N8N_BLOCK_ENV_ACCESS_IN_NODE=false`.
   - **n8n Cloud:** `$env` is blocked, so replace each `$env` expression in the nodes with the actual value.

4. Copy the production URL of the **Prediction Saved** node into `N8N_PREDICTION_WEBHOOK_URL` in `backend/.env`, then restart the backend.
5. Publish all three workflows.

To use the backup form with a local backend, run `ngrok http 5001` and use that URL as `API_BASE_URL`.

## Try it out

1. Open `http://localhost:5173/admin`, enter your `ADMIN_API_KEY` and add a show.
2. Run workflow 1 to post the announcement.
3. Make your picks on the website. A confirmation should appear in Discord.
4. After the show, workflow 3 scores it automatically.

To test scoring without waiting, use a past show with its Wikipedia link. Make your picks, change the show's `event_date` in Supabase to more than 4 hours ago, then run workflow 3.

## Project structure

```
backend/     Flask API and tests
frontend/    React website
database/    Supabase tables and demo data
workflows/   n8n workflows to import
scripts/     Workflow checker
assets/      Screenshots
```

## Tests

From the project folder, with the backend's virtual environment active:

```bash
(cd backend && pytest)
(cd frontend && npm run build)
python3 scripts/validate_workflows.py
```

## Common problems

| Problem | Fix |
|---|---|
| `Missing required environment variables` | Create `backend/.env` and fill in the required values |
| `Could not find the table 'public.events'` | Run `database/schema.sql` in Supabase |
| `access to env vars denied` in n8n | See step 3 of the n8n setup |
| No Discord confirmation after saving picks | Publish workflow 2, use its production URL, and check that the secret matches on both sides |
| Show stays `locked` | The results may not be on Wikipedia yet, or the names don't match. n8n retries every hour |

## Security

Never commit `.env` files or put the Supabase secret key in the frontend. Players are identified only by the username they type, so this is best suited to a group of friends.

## License

[MIT](LICENSE)
