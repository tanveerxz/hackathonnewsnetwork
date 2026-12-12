// Shared types mirroring CONTRACT.md
export type StoryState =
  | "DISCOVERED" | "INVESTIGATING" | "DRAFTED" | "AWAITING_APPROVAL" | "APPROVED"
  | "PRODUCING" | "ON_AIR" | "NEEDS_HUMAN" | "KILLED";

export type Story = {
  id: string; headline: string; summary?: string; angle?: string; reason?: string;
  state: StoryState; satire: number | boolean; reinvestigations: number;
  target_name?: string | null; target_team?: string | null; target_phone?: string | null;
  questions?: string[]; script?: string | null; script_version?: number; approved_version?: number | null;
  kill_reason?: string | null; human_reason?: string | null; editor_notes?: unknown;
  segment?: Segment | null; breaking?: number; created_at?: string; updated_at?: string;
};

export type Turn = { speaker: "agent" | "interviewee"; text: string; t_start: number | null; t_end: number | null };
export type Interview = {
  id: string; story_id: string; channel: "polyai" | "twilio" | "browser";
  status: string; transcript?: Turn[] | null; audio_path?: string | null; error?: string | null;
  url?: string | null; path?: string | null; created_at?: string | null; interviewee_name?: string | null;
};
export type Claim = { id: string; story_id: string; text: string; kind: "fact" | "opinion"; speaker?: string | null; status: "unverified" | "supported" | "contradicted" };
export type Source = { id: string; story_id: string; kind: "interview" | "tip" | "web"; ref: string; timestamp: string | null; excerpt?: string | null };
export type Evidence = { claim_id: string; source_id: string; relation: "SUPPORTS" | "CONTRADICTS" };
export type Asset = { id: string; kind: string; path?: string; url?: string; provider?: string };

export type StoryDetail = Story & {
  claims: Claim[]; sources: Source[]; evidence: Evidence[]; interviews: Interview[]; assets: Asset[];
};

export type Segment = {
  story_id: string; headline: string; kicker: "BREAKING" | "EXCLUSIVE" | "DEVELOPING"; satire: boolean;
  lower_third: { name: string; title: string }; ticker: string[]; duration_s: number;
  narration_url?: string | null; interview_audio_url?: string | null;
  interview_clip?: { start: number; end: number } | null;
  captions: { t: number; text: string }[]; visual_urls: string[]; quote: string | null;
};

export type HNNEvent = {
  id: number; ts: string; type: string; story_id: string | null; summary: string; data?: Record<string, unknown> | null;
};

export type PublicConfig = {
  tip_url?: string; public_base_url?: string; mission_objective?: string; graph_backend?: "turingdb" | "sqlite";
};
export type Tip = { id: string; name: string; team: string; project: string; tip: string; created_at: string };

export type StepStatus = "done" | "active" | "todo" | "skipped" | "failed";
export type Step = { key: string; label: string; status: StepStatus; detail: string };
export type Progress = {
  story_id: string | null;
  headline: string | null;
  state: string | null;
  target_name?: string | null;
  steps: Step[];
  interview: { id: string; status: string; question: string | null; url: string } | null;
};
