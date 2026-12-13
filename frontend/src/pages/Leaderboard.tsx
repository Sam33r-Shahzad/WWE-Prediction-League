import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { ResultsList, StandingsTable } from "../components/ResultsList";
import type { EventResponse, EventSummary, LeaderboardResponse } from "../types";
import { formatDate, formatDateTime, medal } from "../util";

const POLL_MS = 60_000;

export function Leaderboard() {
  const [board, setBoard] = useState<LeaderboardResponse | null>(null);
  const [past, setPast] = useState<EventSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [b, e] = await Promise.all([api.leaderboard(100), api.listEvents(["scored"], 20)]);
      setBoard(b);
      setPast(e.events);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't load the leaderboard.");
    }
  }, []);

  // Poll every 60s while the tab is visible; refresh immediately when it becomes visible again.
  useEffect(() => {
    refresh();
    const id = window.setInterval(() => {
      if (document.visibilityState === "visible") refresh();
    }, POLL_MS);
    const onVisible = () => document.visibilityState === "visible" && refresh();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.clearInterval(id);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [refresh]);

  return (
    <article>
      <header className="page-header">
        <p className="eyebrow">Season standings</p>
        <h1>Leaderboard</h1>
        {board?.updated_at && <p className="muted small">Last updated {formatDateTime(board.updated_at)}</p>}
      </header>

      {error && <p className="error-text">{error}</p>}
      {!board && !error && <p className="muted">Loading…</p>}

      {board && board.standings.length === 0 && (
        <div className="empty">
          <p>No scores yet. Standings appear after the first event is scored.</p>
          <Link to="/">Make your picks →</Link>
        </div>
      )}

      {board && board.standings.length > 0 && (
        <div className="table-wrap">
          <table className="table table--leaderboard">
            <caption className="visually-hidden">Overall leaderboard</caption>
            <thead>
              <tr>
                <th scope="col">Rank</th>
                <th scope="col">Player</th>
                <th scope="col" className="num">Points</th>
                <th scope="col" className="num">Correct</th>
                <th scope="col" className="num">Events</th>
              </tr>
            </thead>
            <tbody>
              {board.standings.map((r) => (
                <tr key={r.display_name} className={r.rank <= 3 ? `podium podium--${r.rank}` : undefined}>
                  <td>
                    <span className="rank">
                      {medal(r.rank) || r.rank}
                      {medal(r.rank) && <span className="visually-hidden">{r.rank}</span>}
                    </span>
                  </td>
                  <td>{r.display_name}</td>
                  <td className="num strong">{r.total_points}</td>
                  <td className="num">{r.correct_picks}</td>
                  <td className="num">{r.events_played}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <section className="section">
        <h2>Past events</h2>
        {past && past.length === 0 && <p className="muted">No completed events yet.</p>}
        {past?.map((e) => <PastEvent key={e.slug} summary={e} />)}
      </section>
    </article>
  );
}

function PastEvent({ summary }: { summary: EventSummary }) {
  const [detail, setDetail] = useState<EventResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    if (detail) return;
    try {
      setDetail(await api.getEvent(summary.slug));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't load results.");
    }
  };

  return (
    <details className="past-event" onToggle={(e) => (e.currentTarget as HTMLDetailsElement).open && load()}>
      <summary>
        <span className="past-event__name">{summary.name}</span>
        <span className="muted small">{formatDate(summary.event_date)}</span>
      </summary>
      <div className="past-event__body">
        {error && <p className="error-text">{error}</p>}
        {!detail && !error && <p className="muted">Loading…</p>}
        {detail && (
          <>
            <ResultsList matches={detail.event.matches} results={detail.event.results ?? []} />
            {detail.standings && (
              <StandingsTable rows={detail.standings.slice(0, 10)} caption="Top scorers at this event" />
            )}
            <Link to={`/events/${summary.slug}`}>Open event page →</Link>
          </>
        )}
      </div>
    </details>
  );
}
