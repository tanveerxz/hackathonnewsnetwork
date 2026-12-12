import type { PublicConfig, Story, StoryDetail, HNNEvent, Interview, Progress } from "./types";

export const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export async function api<T = unknown>(path: string, method = "GET", body?: unknown): Promise<T> {
  const r = await fetch(path, {
    method,
    headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) {
    let msg = `${r.status}`;
    try { const j = await r.json(); msg = j.detail ? (typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail)) : msg; } catch {}
    throw new Error(r.status === 404 ? `Not available yet (404) ${path}` : msg);
  }
  const t = await r.text();
  return (t ? JSON.parse(t) : {}) as T;
}

export const getStories = () => api<Story[]>("/api/stories");
export const getStory = (id: string) => api<StoryDetail>(`/api/stories/${id}`);
export const getProgress = (id: string) => api<Progress>(`/api/stories/${id}/progress`);
export const getTipProgress = (id: string) => api<Progress>(`/api/tips/${id}/progress`);
export const getConfig = () => api<PublicConfig>("/api/config/public");
export const getRecentEvents = (limit = 100) => api<HNNEvent[]>(`/api/events/recent?limit=${limit}`);
export const approve = (id: string) => api(`/api/stories/${id}/approve`, "POST");
export const review = (id: string) => api(`/api/stories/${id}/review`, "POST");
export const kill = (id: string, reason: string) => api(`/api/stories/${id}/kill`, "POST", { reason });
export const edit = (id: string, b: { headline?: string; script?: string }) => api(`/api/stories/${id}/edit`, "POST", b);
export const resolve = (id: string, action: "investigate" | "draft" | "kill", note?: string) =>
  api(`/api/stories/${id}/resolve`, "POST", { action, note });
export const requestInterview = (id: string, channel?: string) =>
  api<Interview>(`/api/stories/${id}/interview`, "POST", channel ? { channel } : {});
export const setMission = (objective: string) => api("/api/mission", "POST", { objective });
export const runReporter = () => api("/api/reporter/run", "POST");
export const startBreaking = (who: { name?: string; phone?: string } = {}) =>
  api<{ run_id: string; story_id: string }>("/api/breaking/start", "POST", {
    ...(who.name?.trim() ? { name: who.name.trim() } : {}),
    ...(who.phone?.trim() ? { phone: who.phone.trim() } : {}),
  });
