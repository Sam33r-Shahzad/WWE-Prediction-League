import { useCallback, useEffect, useState, type FormEvent, type KeyboardEvent } from "react";
import { api, ApiError } from "../api";
import type { ApiErrorDetail, EventStatus, EventSummary, Match } from "../types";
import { formatDate, isoToLocalInput, localInputToIso, slugify } from "../util";

const KEY_STORAGE = "wwe:adminKey";

interface DraftMatch extends Match {
  uid: number;
  draftParticipant: string;
}

interface Draft {
  slug: string;
  name: string;
  /** Original ISO kept until the date input is edited, so locked events round-trip exactly. */
  eventDateIso: string;
  eventDateLocal: string;
  resultsSourceUrl: string;
  matches: DraftMatch[];
}

let uidCounter = 0;
const nextUid = () => ++uidCounter;

const emptyMatch = (match_no: number): DraftMatch => ({
  uid: nextUid(),
  match_no,
  title: "",
  participants: [],
  is_main_event: false,
  draftParticipant: "",
});

const emptyDraft = (): Draft => ({
  slug: "",
  name: "",
  eventDateIso: "",
  eventDateLocal: "",
  resultsSourceUrl: "",
  matches: [emptyMatch(1)],
});

export function Admin() {
  const [adminKey, setAdminKey] = useState(() => sessionStorage.getItem(KEY_STORAGE) ?? "");
  const [gateMessage, setGateMessage] = useState<string | undefined>();

  const signOut = (message?: string) => {
    sessionStorage.removeItem(KEY_STORAGE);
    setAdminKey("");
    setGateMessage(message);
  };

  if (!adminKey)
    return (
      <KeyGate
        message={gateMessage}
        onSubmit={(k) => {
          sessionStorage.setItem(KEY_STORAGE, k);
          setGateMessage(undefined);
          setAdminKey(k);
        }}
      />
    );

  return <EventManager adminKey={adminKey} onSignOut={signOut} />;
}

function KeyGate({ onSubmit, message }: { onSubmit: (key: string) => void; message?: string }) {
  const [value, setValue] = useState("");
  return (
    <article className="narrow">
      <header className="page-header">
        <p className="eyebrow">Admin</p>
        <h1>Event manager</h1>
      </header>
      {message && <p className="error-text">{message}</p>}
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          if (value.trim()) onSubmit(value.trim());
        }}
      >
        <label className="field">
          <span className="field__label">Admin key</span>
          <input
            className="input"
            type="password"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            autoComplete="current-password"
            required
          />
        </label>
        <button className="button button--primary" type="submit">
          Continue
        </button>
        <p className="muted small">The key is kept in this browser tab only and is sent as the X-Admin-Key header.</p>
      </form>
    </article>
  );
}

function EventManager({ adminKey, onSignOut }: { adminKey: string; onSignOut: (message?: string) => void }) {
  const [events, setEvents] = useState<EventSummary[] | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [draft, setDraft] = useState<Draft>(emptyDraft);
  const [editing, setEditing] = useState<{ slug: string; status: EventStatus } | null>(null);
  const [slugTouched, setSlugTouched] = useState(false);
  const [saving, setSaving] = useState(false);
  const [errors, setErrors] = useState<ApiErrorDetail[]>([]);
  const [formError, setFormError] = useState<string | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const refreshList = useCallback(async () => {
    try {
      setEvents((await api.listEvents(undefined, 100)).events);
      setListError(null);
    } catch (e) {
      setListError(e instanceof Error ? e.message : "Couldn't load events.");
    }
  }, []);

  useEffect(() => {
    refreshList();
  }, [refreshList]);

  const status = editing?.status ?? "upcoming";
  const allLocked = status === "scored";
  const onlyUrl = status === "locked";
  const fieldsDisabled = allLocked || onlyUrl || saving;

  const resetMessages = () => {
    setErrors([]);
    setFormError(null);
    setWarnings([]);
    setSavedMsg(null);
  };

  const startNew = () => {
    resetMessages();
    setEditing(null);
    setSlugTouched(false);
    setDraft(emptyDraft());
  };

  const startEdit = async (slug: string) => {
    resetMessages();
    try {
      const { event } = await api.getEvent(slug);
      setEditing({ slug: event.slug, status: event.status });
      setSlugTouched(true);
      setDraft({
        slug: event.slug,
        name: event.name,
        eventDateIso: event.event_date,
        eventDateLocal: isoToLocalInput(event.event_date),
        resultsSourceUrl: event.results_source_url ?? "",
        matches: event.matches.map((m) => ({ ...m, uid: nextUid(), draftParticipant: "" })),
      });
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (e) {
      setFormError(e instanceof Error ? e.message : "Couldn't load that event.");
    }
  };

  const update = (patch: Partial<Draft>) => setDraft((d) => ({ ...d, ...patch }));
  const updateMatch = (uid: number, patch: Partial<DraftMatch>) =>
    setDraft((d) => ({ ...d, matches: d.matches.map((m) => (m.uid === uid ? { ...m, ...patch } : m)) }));

  const addMatch = () =>
    setDraft((d) => ({
      ...d,
      matches: [...d.matches, emptyMatch(Math.max(0, ...d.matches.map((m) => m.match_no)) + 1)],
    }));

  const removeMatch = (uid: number) => setDraft((d) => ({ ...d, matches: d.matches.filter((m) => m.uid !== uid) }));

  const moveMatch = (uid: number, delta: -1 | 1) =>
    setDraft((d) => {
      const i = d.matches.findIndex((m) => m.uid === uid);
      const j = i + delta;
      if (i < 0 || j < 0 || j >= d.matches.length) return d;
      const next = [...d.matches];
      [next[i], next[j]] = [next[j], next[i]];
      return { ...d, matches: next };
    });

  const setMainEvent = (uid: number, on: boolean) =>
    setDraft((d) => ({
      ...d,
      matches: d.matches.map((m) => ({ ...m, is_main_event: on ? m.uid === uid : m.uid === uid ? false : m.is_main_event })),
    }));

  const addParticipant = (m: DraftMatch) => {
    const names = m.draftParticipant
      .split(",")
      .map((s) => s.trim().replace(/\s+/g, " "))
      .filter(Boolean);
    if (!names.length) return;
    const existing = new Set(m.participants.map((p) => p.toLowerCase()));
    const fresh = names.filter((n) => !existing.has(n.toLowerCase()));
    updateMatch(m.uid, { participants: [...m.participants, ...fresh], draftParticipant: "" });
  };

  const onParticipantKey = (e: KeyboardEvent<HTMLInputElement>, m: DraftMatch) => {
    if (e.key === "Enter" || e.key === ",") {
      e.preventDefault();
      addParticipant(m);
    } else if (e.key === "Backspace" && !m.draftParticipant && m.participants.length) {
      updateMatch(m.uid, { participants: m.participants.slice(0, -1) });
    }
  };

  const fieldError = (field: string) =>
    errors
      .filter((e) => e.field === field)
      .map((e) => e.message)
      .join(" ");

  const save = async (e: FormEvent) => {
    e.preventDefault();
    resetMessages();
    if (!draft.eventDateIso) {
      setErrors([{ field: "event_date", message: "Bell time is required." }]);
      return;
    }
    // Fold any half-typed participant into its chip list before sending.
    const matches: Match[] = draft.matches.map((m) => {
      const pending = m.draftParticipant.trim();
      const participants =
        pending && !m.participants.some((p) => p.toLowerCase() === pending.toLowerCase())
          ? [...m.participants, pending]
          : m.participants;
      return { match_no: m.match_no, title: m.title, participants, is_main_event: m.is_main_event };
    });
    setSaving(true);
    try {
      const res = await api.adminUpsertEvent(adminKey, {
        slug: draft.slug,
        name: draft.name,
        event_date: draft.eventDateIso,
        results_source_url: draft.resultsSourceUrl.trim() || null,
        matches,
      });
      setWarnings(res.warnings);
      setSavedMsg(editing ? "Event updated." : "Event created.");
      setEditing({ slug: res.event.slug, status: res.event.status });
      setSlugTouched(true);
      setDraft((d) => ({
        ...d,
        eventDateIso: res.event.event_date,
        matches: res.event.matches.map((m) => ({ ...m, uid: nextUid(), draftParticipant: "" })),
      }));
      refreshList();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onSignOut("That admin key was rejected. Enter it again.");
        return;
      } else if (err instanceof ApiError) {
        setErrors(err.details);
        setFormError(err.message);
      } else {
        setFormError("Couldn't save the event.");
      }
    } finally {
      setSaving(false);
    }
  };

  const generalErrors = errors.filter(
    (e) => !e.field || !["slug", "name", "event_date", "results_source_url"].includes(e.field),
  );

  return (
    <article>
      <header className="page-header page-header--row">
        <div>
          <p className="eyebrow">Admin</p>
          <h1>Event manager</h1>
        </div>
        <button type="button" className="button" onClick={() => onSignOut()}>
          Sign out
        </button>
      </header>

      <div className="admin-layout">
        <section className="admin-list" aria-labelledby="events-heading">
          <div className="row-between">
            <h2 id="events-heading">Events</h2>
            <button type="button" className="button button--small" onClick={startNew}>
              + New event
            </button>
          </div>
          {listError && <p className="error-text">{listError}</p>}
          {events?.length === 0 && <p className="muted">No events yet.</p>}
          <ul className="event-list">
            {events?.map((ev) => (
              <li key={ev.slug} className={editing?.slug === ev.slug ? "is-active" : undefined}>
                <div>
                  <strong>{ev.name}</strong>
                  <span className="muted small">
                    {formatDate(ev.event_date)} · <span className={`status status--${ev.status}`}>{ev.status}</span>
                  </span>
                </div>
                <button type="button" className="button button--small" onClick={() => startEdit(ev.slug)}>
                  Edit
                </button>
              </li>
            ))}
          </ul>
        </section>

        <form className="admin-form stack" onSubmit={save} noValidate>
          <h2>{editing ? `Edit: ${draft.name || editing.slug}` : "New event"}</h2>
          {onlyUrl && (
            <p className="notice">Picks are locked for this event — only the results source URL can be changed.</p>
          )}
          {allLocked && <p className="notice">This event has been scored and can no longer be edited.</p>}

          <label className="field">
            <span className="field__label">Name</span>
            <input
              className="input"
              value={draft.name}
              disabled={fieldsDisabled}
              maxLength={120}
              onChange={(e) => update({ name: e.target.value, ...(slugTouched ? {} : { slug: slugify(e.target.value) }) })}
              placeholder="WrestleMania 43"
            />
            {fieldError("name") && <span className="field__error">{fieldError("name")}</span>}
          </label>

          <label className="field">
            <span className="field__label">Slug {editing && <span className="muted">(fixed after creation)</span>}</span>
            <input
              className="input mono"
              value={draft.slug}
              disabled={!!editing || saving}
              maxLength={64}
              onChange={(e) => {
                setSlugTouched(true);
                update({ slug: e.target.value.toLowerCase() });
              }}
              placeholder="wrestlemania-43"
            />
            {fieldError("slug") && <span className="field__error">{fieldError("slug")}</span>}
          </label>

          <label className="field">
            <span className="field__label">Bell time (your local time)</span>
            <input
              className="input"
              type="datetime-local"
              value={draft.eventDateLocal}
              disabled={fieldsDisabled}
              onChange={(e) =>
                update({
                  eventDateLocal: e.target.value,
                  eventDateIso: e.target.value ? localInputToIso(e.target.value) : "",
                })
              }
            />
            {fieldError("event_date") && <span className="field__error">{fieldError("event_date")}</span>}
          </label>

          <label className="field">
            <span className="field__label">Results source URL (Wikipedia or Cagematch)</span>
            <input
              className="input"
              type="url"
              value={draft.resultsSourceUrl}
              disabled={allLocked || saving}
              onChange={(e) => update({ resultsSourceUrl: e.target.value })}
              placeholder="https://en.wikipedia.org/wiki/WrestleMania_43"
            />
            {fieldError("results_source_url") && (
              <span className="field__error">{fieldError("results_source_url")}</span>
            )}
          </label>

          <fieldset className="matches-editor" disabled={fieldsDisabled}>
            <legend>Match card</legend>
            {draft.matches.map((m, i) => (
              <div className="match-editor" key={m.uid}>
                <div className="match-editor__top">
                  <span className="match__no">Match {m.match_no}</span>
                  <div className="match-editor__actions">
                    <button type="button" className="icon-button" aria-label={`Move match ${m.match_no} up`}
                      onClick={() => moveMatch(m.uid, -1)} disabled={i === 0}>↑</button>
                    <button type="button" className="icon-button" aria-label={`Move match ${m.match_no} down`}
                      onClick={() => moveMatch(m.uid, 1)} disabled={i === draft.matches.length - 1}>↓</button>
                    <button type="button" className="icon-button" aria-label={`Remove match ${m.match_no}`}
                      onClick={() => removeMatch(m.uid)} disabled={draft.matches.length === 1}>✕</button>
                  </div>
                </div>
                <label className="field">
                  <span className="field__label">Title</span>
                  <input className="input" value={m.title} maxLength={120} placeholder="Undisputed WWE Championship"
                    onChange={(e) => updateMatch(m.uid, { title: e.target.value })} />
                </label>
                <div className="field">
                  <span className="field__label" id={`p-${m.uid}`}>Participants (Enter or comma to add)</span>
                  <div className="chips" aria-labelledby={`p-${m.uid}`}>
                    {m.participants.map((p) => (
                      <span className="chip" key={p}>
                        {p}
                        <button type="button" aria-label={`Remove ${p}`}
                          onClick={() => updateMatch(m.uid, { participants: m.participants.filter((x) => x !== p) })}>
                          ×
                        </button>
                      </span>
                    ))}
                    <input className="chips__input" value={m.draftParticipant} placeholder="Add wrestler or team"
                      aria-labelledby={`p-${m.uid}`}
                      onChange={(e) => updateMatch(m.uid, { draftParticipant: e.target.value })}
                      onKeyDown={(e) => onParticipantKey(e, m)} onBlur={() => addParticipant(m)} />
                  </div>
                </div>
                <label className="checkbox">
                  <input type="checkbox" checked={m.is_main_event} onChange={(e) => setMainEvent(m.uid, e.target.checked)} />
                  Main event (worth double points)
                </label>
              </div>
            ))}
            <button type="button" className="button button--small" onClick={addMatch} disabled={draft.matches.length >= 15}>
              + Add match
            </button>
          </fieldset>

          <div aria-live="polite" className="stack">
            {formError && <p className="error-text">{formError}</p>}
            {generalErrors.length > 0 && (
              <ul className="error-list">
                {generalErrors.map((e, i) => (
                  <li key={i}>
                    {e.field ? <code>{e.field}</code> : null} {e.message}
                  </li>
                ))}
              </ul>
            )}
            {warnings.map((w) => (
              <p key={w} className="notice notice--warn">⚠️ {w}</p>
            ))}
            {savedMsg && <p className="success-text">✅ {savedMsg}</p>}
          </div>

          <button type="submit" className="button button--primary" disabled={saving || allLocked}>
            {saving ? "Saving…" : editing ? "Save changes" : "Create event"}
          </button>
        </form>
      </div>
    </article>
  );
}
