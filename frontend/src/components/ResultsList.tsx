import type { EventStanding, Match, MatchResult } from "../types";
import { medal } from "../util";

export function ResultsList({ matches, results }: { matches: Match[]; results: MatchResult[] }) {
  const byNo = new Map(results.map((r) => [r.match_no, r]));
  return (
    <ol className="results">
      {matches.map((m) => {
        const r = byNo.get(m.match_no);
        const line =
          !r || r.outcome === "unknown"
            ? "Result unknown"
            : r.outcome === "win"
              ? `${r.winner} won`
              : r.outcome === "draw"
                ? "Draw"
                : "No contest";
        return (
          <li key={m.match_no} className="results__item">
            <span className="results__title">
              {m.title}
              {m.is_main_event && <span className="badge badge--main">Main Event</span>}
            </span>
            <span className="results__people">{m.participants.join(" vs. ")}</span>
            <strong className="results__winner">{line}</strong>
          </li>
        );
      })}
    </ol>
  );
}

export function StandingsTable({ rows, caption }: { rows: EventStanding[]; caption: string }) {
  if (rows.length === 0) return <p className="muted">No scored predictions for this event.</p>;
  return (
    <div className="table-wrap">
      <table className="table">
        <caption>{caption}</caption>
        <thead>
          <tr>
            <th scope="col">#</th>
            <th scope="col">Player</th>
            <th scope="col" className="num">Points</th>
            <th scope="col" className="num">Correct</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.display_name}>
              <td>
                {medal(r.rank)} {r.rank}
              </td>
              <td>{r.display_name}</td>
              <td className="num">{r.points_awarded}</td>
              <td className="num">{r.correct_picks}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
