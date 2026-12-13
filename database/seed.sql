-- =============================================================================
-- Sample data: one upcoming event 3 days from now. Safe to re-run (resets it).
-- To test scoring, move it into the past and point it at a real past PLE:
--   update events set event_date = now() - interval '1 day',
--     results_source_url = 'https://en.wikipedia.org/wiki/WrestleMania_41'
--   where slug = 'demo-showdown';
-- (Update the match participants to that card too, so the LLM can map results.)
-- =============================================================================

insert into public.events (slug, name, event_date, results_source_url, matches)
values (
  'demo-showdown',
  'Demo Showdown',
  now() + interval '3 days',
  'https://en.wikipedia.org/wiki/WrestleMania_41',
  '[
    {"match_no": 1, "title": "Women''s World Championship",      "participants": ["Iyo Sky", "Rhea Ripley", "Bianca Belair"], "is_main_event": false},
    {"match_no": 2, "title": "Intercontinental Championship",    "participants": ["Bron Breakker", "Penta", "Finn Bálor", "Dominik Mysterio"], "is_main_event": false},
    {"match_no": 3, "title": "Singles Match",                    "participants": ["Gunther", "Jey Uso"], "is_main_event": false},
    {"match_no": 4, "title": "Undisputed WWE Championship",      "participants": ["Cody Rhodes", "John Cena"], "is_main_event": true}
  ]'::jsonb
)
on conflict (slug) do update
   set name               = excluded.name,
       event_date         = excluded.event_date,
       results_source_url = excluded.results_source_url,
       matches            = excluded.matches,
       status             = 'upcoming',
       results            = null,
       notified_at        = null,
       scored_at          = null;
