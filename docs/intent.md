Build a complete, GitHub-ready "Automated WWE Fantasy League & Prediction Bot" using n8n, Supabase, and Discord.

Generate the complete folder structure and full code for every file:
1. `database/schema.sql`: PostgreSQL tables for `events`, `predictions`, and `leaderboard`, plus an RPC function to safely increment leaderboard points.
2. `workflows/1-pre-show-notifier.json`: Valid n8n importable JSON workflow using Schedule Trigger, Supabase node (fetch upcoming events), and Discord Webhook node to send the prediction form link.
3. `workflows/2-prediction-collector.json`: Valid n8n importable JSON workflow using n8n Form Trigger, deadline validation (`$now < event_date`), Supabase upsert for `predictions`, and Discord confirmation message.
4. `workflows/3-post-show-scorer.json`: Valid n8n importable JSON workflow using Schedule Trigger, HTTP Request (Wikipedia/Cagematch scraper), AI Agent/LLM node with structured JSON output parser to extract winners, a JavaScript Code node to calculate user points, Supabase updates, and Discord leaderboard announcement.
5. `README.md`: Professional documentation with setup guide, environment variables list, and Mermaid.js architecture diagram.

Ensure all n8n JSON files use standard node types (`n8n-nodes-base.scheduleTrigger`, `n8n-nodes-base.supabase`, `n8n-nodes-base.discord`, `n8n-nodes-base.formTrigger`, `n8n-nodes-base.httpRequest`, `n8n-nodes-base.code`) so I can directly import them into my n8n canvas.