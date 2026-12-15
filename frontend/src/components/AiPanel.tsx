import { useState } from "react";
import { api, ApiError } from "../api";
import type { Match } from "../types";

interface Props {
  slug: string;
  kind: "preview" | "recap";
  matches: Match[];
}

export function AiPanel({ slug, kind, matches }: Props) {
  const [hidden, setHidden] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [previews, setPreviews] = useState<{ match_no: number; text: string }[] | null>(null);
  const [recap, setRecap] = useState<string | null>(null);
  const [model, setModel] = useState("");

  if (hidden) return null;

  const load = async () => {
    if (loading || previews || recap) return;
    setLoading(true);
    setError(null);
    try {
      if (kind === "preview") {
        const res = await api.preview(slug);
        setPreviews(res.previews);
        setModel(res.model);
      } else {
        const res = await api.recap(slug);
        setRecap(res.recap);
        setModel(res.model);
      }
    } catch (e) {
      if (e instanceof ApiError && e.status === 503 && e.code === "ai_disabled") setHidden(true);
      else setError(e instanceof Error ? e.message : "Couldn't load the AI summary.");
    } finally {
      setLoading(false);
    }
  };

  const titles = new Map(matches.map((m) => [m.match_no, m.title]));

  return (
    <details className="ai-panel" onToggle={(e) => (e.currentTarget as HTMLDetailsElement).open && load()}>
      <summary>{kind === "preview" ? "AI match preview" : "AI event recap"}</summary>
      <div className="ai-panel__body">
        {loading && <p className="muted">Generating…</p>}
        {error && (
          <p className="error-text">
            {error}{" "}
            <button type="button" className="link-button" onClick={load}>
              Retry
            </button>
          </p>
        )}
        {previews && (
          <dl className="ai-panel__list">
            {previews.map((p) => (
              <div key={p.match_no}>
                <dt>{titles.get(p.match_no) ?? `Match ${p.match_no}`}</dt>
                <dd>{p.text}</dd>
              </div>
            ))}
          </dl>
        )}
        {recap && recap.split(/\n{2,}/).map((para, i) => <p key={i}>{para}</p>)}
      </div>
    </details>
  );
}
