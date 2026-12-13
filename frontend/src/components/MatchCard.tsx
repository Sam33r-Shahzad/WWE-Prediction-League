import type { Match, MatchResult } from "../types";
import { WrestlerCard } from "./WrestlerCard";

interface Props {
  match: Match;
  pick?: string;
  locked: boolean;
  result?: MatchResult;
  error?: string;
  onPick?: (name: string | undefined) => void;
}

const OUTCOME_LABEL: Record<string, string> = { draw: "Draw", no_contest: "No contest", unknown: "Result unknown" };

export function MatchCard({ match, pick, locked, result, error, onPick }: Props) {
  const headingId = `match-${match.match_no}-title`;
  const scored = result !== undefined;
  const correct = scored && result.outcome === "win" && pick !== undefined && result.winner === pick;

  return (
    <section
      className={`match${match.is_main_event ? " match--main" : ""}${error ? " match--error" : ""}`}
      aria-labelledby={headingId}
    >
      <header className="match__header">
        <span className="match__no">Match {match.match_no}</span>
        {match.is_main_event && <span className="badge badge--main">Main Event</span>}
        <h3 id={headingId} className="match__title">
          {match.title}
        </h3>
      </header>

      <div className="match__grid" role="group" aria-labelledby={headingId}>
        {match.participants.map((name) => (
          <WrestlerCard
            key={name}
            name={name}
            selected={pick === name}
            disabled={locked}
            won={scored && result.outcome === "win" ? result.winner === name : undefined}
            onSelect={() => onPick?.(pick === name ? undefined : name)}
          />
        ))}
      </div>

      {scored && result.outcome !== "win" && <p className="match__note">{OUTCOME_LABEL[result.outcome]} — no points.</p>}
      {scored && result.outcome === "win" && pick !== undefined && (
        <p className={`match__note ${correct ? "match__note--good" : "match__note--bad"}`}>
          Your pick: {pick} {correct ? "✓" : "✗"}
        </p>
      )}
      {error && (
        <p className="match__error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
