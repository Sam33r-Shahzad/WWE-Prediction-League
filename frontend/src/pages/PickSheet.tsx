import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { api, ApiError } from "../api";
import { AiPanel } from "../components/AiPanel";
import { Countdown } from "../components/Countdown";
import { MatchCard } from "../components/MatchCard";
import { StandingsTable } from "../components/ResultsList";
import type { EventResponse, Picks } from "../types";
import { clockOffset, formatDateTime, readJSON, writeJSON } from "../util";

const USERNAME_KEY = "wwe:username";
const picksKey = (slug: string) => `wwe:picks:${slug}`;

type Load =
  | { state: "loading" }
  | { state: "empty" }
  | { state: "error"; message: string; notFound: boolean }
  | { state: "ready"; data: EventResponse; offset: number };

export function PickSheet({ aiEnabled }: { aiEnabled: boolean }) {
  const { slug: routeSlug } = useParams();
  const [load, setLoad] = useState<Load>({ state: "loading" });
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoad({ state: "loading" });
    (async () => {
      try {
        let slug = routeSlug;
        if (!slug) {
          // Home: the next upcoming event, else the most recently scored one.
          const upcoming = await api.listEvents(["upcoming"], 1);
          slug = upcoming.events[0]?.slug;
          if (!slug) slug = (await api.listEvents(["locked", "scored"], 1)).events[0]?.slug;
        }
        if (!slug) {
          if (!cancelled) setLoad({ state: "empty" });
          return;
        }
        const data = await api.getEvent(slug);
        if (!cancelled) setLoad({ state: "ready", data, offset: clockOffset(data.server_time) });
      } catch (e) {
        if (cancelled) return;
        const notFound = e instanceof ApiError && e.status === 404;
        setLoad({ state: "error", message: e instanceof Error ? e.message : "Something went wrong.", notFound });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [routeSlug, reloadToken]);

  if (load.state === "loading") return <p className="muted center">Loading the card…</p>;
  if (load.state === "empty")
    return (
      <div className="empty">
        <h1>No events yet</h1>
        <p>The next premium live event will show up here once it's announced.</p>
      </div>
    );
  if (load.state === "error")
    return (
      <div className="empty">
        <h1>{load.notFound ? "Event not found" : "Couldn't load the event"}</h1>
        <p className="error-text">{load.message}</p>
        {load.notFound ? (
          <Link to="/">Go to the current event</Link>
        ) : (
          <button type="button" className="button" onClick={() => setReloadToken((n) => n + 1)}>
            Try again
          </button>
        )}
      </div>
    );

  return (
    <EventView
      key={load.data.event.slug}
      data={load.data}
      offset={load.offset}
      aiEnabled={aiEnabled}
      onReload={() => setReloadToken((n) => n + 1)}
    />
  );
}

function EventView({
  data,
  offset,
  aiEnabled,
  onReload,
}: {
  data: EventResponse;
  offset: number;
  aiEnabled: boolean;
  onReload: () => void;
}) {
  const { event, standings, prediction_count } = data;
  const validNames = useMemo(
    () => new Map(event.matches.map((m) => [String(m.match_no), new Set(m.participants)])),
    [event.matches],
  );

  // Picks persist per event in localStorage; drop any that no longer match the card.
  const [picks, setPicks] = useState<Picks>(() => {
    const saved = readJSON<Picks>(localStorage, picksKey(event.slug), {});
    return Object.fromEntries(Object.entries(saved).filter(([no, name]) => validNames.get(no)?.has(name)));
  });
  const [username, setUsername] = useState(() => readJSON<string>(localStorage, USERNAME_KEY, ""));
  const [expired, setExpired] = useState(() => Date.parse(event.event_date) <= Date.now() + offset);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [matchErrors, setMatchErrors] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState<{ updated: boolean; count: number } | null>(null);

  const locked = event.status !== "upcoming" || expired;
  const pickCount = Object.keys(picks).length;
  const results = new Map((event.results ?? []).map((r) => [r.match_no, r]));

  useEffect(() => writeJSON(localStorage, picksKey(event.slug), picks), [event.slug, picks]);

  const onPick = useCallback((matchNo: number, name: string | undefined) => {
    setSaved(null);
    setMatchErrors((errs) => {
      const { [String(matchNo)]: _removed, ...rest } = errs;
      return rest;
    });
    setPicks((prev) => {
      const next = { ...prev };
      if (name === undefined) delete next[String(matchNo)];
      else next[String(matchNo)] = name;
      return next;
    });
  }, []);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const name = username.trim();
    if (name.length < 2) {
      setFormError("Enter your Discord username (at least 2 characters).");
      return;
    }
    if (pickCount === 0) {
      setFormError("Pick at least one winner.");
      return;
    }
    setSubmitting(true);
    setFormError(null);
    setMatchErrors({});
    setSaved(null);
    writeJSON(localStorage, USERNAME_KEY, name);
    try {
      const res = await api.submitPrediction({ event_slug: event.slug, discord_username: name, picks });
      setPicks(res.prediction.picks);
      setSaved({ updated: res.is_update, count: Object.keys(res.prediction.picks).length });
    } catch (err) {
      if (err instanceof ApiError && err.code === "deadline_passed") {
        setExpired(true);
        setFormError(err.message);
      } else if (err instanceof ApiError && err.code === "invalid_picks" && err.details.length) {
        setMatchErrors(Object.fromEntries(err.details.map((d) => [d.match_no ?? "", d.message])));
        setFormError(err.message);
      } else if (err instanceof ApiError && err.code === "validation_error") {
        setFormError(err.details.map((d) => d.message).join(" ") || err.message);
      } else {
        setFormError(err instanceof Error ? err.message : "Couldn't save your picks.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <article className="event">
      <header className="event__header">
        <p className="eyebrow">
          {event.status === "scored" ? "Final results" : locked ? "Picks locked" : "Make your picks"}
        </p>
        <h1 className="event__name">{event.name}</h1>
        <p className="event__date">
          Bell time: <time dateTime={event.event_date}>{formatDateTime(event.event_date)}</time>
        </p>
        {event.status === "upcoming" && (
          <Countdown target={event.event_date} offset={offset} onExpire={() => setExpired(true)} />
        )}
        <p className="muted small">
          {prediction_count} {prediction_count === 1 ? "player has" : "players have"} submitted picks
        </p>
      </header>

      {locked && event.status !== "scored" && (
        <div className="notice" role="status">
          <strong>Picks are locked.</strong> Results pending — the leaderboard updates automatically after the show.{" "}
          <button type="button" className="link-button" onClick={onReload}>
            Refresh
          </button>
        </div>
      )}

      {aiEnabled && event.status !== "scored" && <AiPanel slug={event.slug} kind="preview" matches={event.matches} />}
      {aiEnabled && event.status === "scored" && <AiPanel slug={event.slug} kind="recap" matches={event.matches} />}

      <form onSubmit={submit} noValidate>
        <div className="card-list">
          {event.matches.map((m) => (
            <MatchCard
              key={m.match_no}
              match={m}
              pick={picks[String(m.match_no)]}
              locked={locked || submitting}
              result={event.status === "scored" ? results.get(m.match_no) : undefined}
              error={matchErrors[String(m.match_no)]}
              onPick={(name) => onPick(m.match_no, name)}
            />
          ))}
        </div>

        {!locked && (
          <div className="submit-bar">
            <label className="field">
              <span className="field__label">Discord username</span>
              <input
                className="input"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                autoComplete="username"
                maxLength={32}
                placeholder="e.g. rowdyronda"
                required
              />
            </label>
            <button type="submit" className="button button--primary" disabled={submitting || pickCount === 0}>
              {submitting ? "Saving…" : `Submit ${pickCount}/${event.matches.length} picks`}
            </button>
            <p className="muted small">You can resubmit until bell time — your latest picks count.</p>
          </div>
        )}

        <div aria-live="polite">
          {formError && <p className="error-text">{formError}</p>}
          {saved && (
            <p className="success-text">
              ✅ Picks {saved.updated ? "updated" : "saved"} ({saved.count} {saved.count === 1 ? "match" : "matches"}).
            </p>
          )}
        </div>
      </form>

      {event.status === "scored" && standings && (
        <section className="section">
          <h2>Event standings</h2>
          <StandingsTable rows={standings} caption={`Points earned at ${event.name}`} />
          <p>
            <Link to="/leaderboard">See the overall leaderboard →</Link>
          </p>
        </section>
      )}
    </article>
  );
}
