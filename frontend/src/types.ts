export type EventStatus = "upcoming" | "locked" | "scored";
export type Outcome = "win" | "draw" | "no_contest" | "unknown";

export interface Match {
  match_no: number;
  title: string;
  participants: string[];
  is_main_event: boolean;
}

export interface MatchResult {
  match_no: number;
  winner: string | null;
  outcome: Outcome;
}

export interface EventSummary {
  slug: string;
  name: string;
  event_date: string;
  status: EventStatus;
  match_count: number;
  results_ready: boolean;
}

export interface EventDetail {
  slug: string;
  name: string;
  event_date: string;
  status: EventStatus;
  matches: Match[];
  results: MatchResult[] | null;
  results_source_url: string | null;
}

export interface EventStanding {
  rank: number;
  display_name: string;
  points_awarded: number;
  correct_picks: number;
}

export interface EventsResponse {
  server_time: string;
  events: EventSummary[];
}

export interface EventResponse {
  server_time: string;
  event: EventDetail;
  prediction_count: number;
  standings: EventStanding[] | null;
}

export type Picks = Record<string, string>;

export interface PredictionResponse {
  prediction: { event_slug: string; display_name: string; picks: Picks; updated_at: string };
  is_update: boolean;
}

export interface LeaderboardRow {
  rank: number;
  display_name: string;
  total_points: number;
  correct_picks: number;
  events_played: number;
}

export interface LeaderboardResponse {
  standings: LeaderboardRow[];
  updated_at: string | null;
}

export interface Health {
  ok: boolean;
  ai_enabled: boolean;
}

export interface PreviewResponse {
  previews: { match_no: number; text: string }[];
  model: string;
  cached: boolean;
}

export interface RecapResponse {
  recap: string;
  model: string;
  cached: boolean;
}

export interface EventInput {
  slug: string;
  name: string;
  event_date: string;
  results_source_url: string | null;
  matches: Match[];
}

export interface AdminEventResponse {
  event: EventDetail;
  warnings: string[];
}

export interface ApiErrorDetail {
  field?: string | null;
  message: string;
  match_no?: string;
  reason?: string;
  value?: string;
  candidates?: string[];
}
