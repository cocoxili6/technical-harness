import type {
  StarsMeta,
  StarsPaperDetail,
  StarsPaperSummary,
  StarsScope,
  StarsSessionPayload,
  StarsSort,
  StarsUser,
  StarsUserStats,
} from "../types";

const API_BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/+$/, "");
const TOKEN_KEY = "stars.token";

let token: string | null = localStorage.getItem(TOKEN_KEY);

export class StarsApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export function starsToken(): string | null {
  return token;
}

export function setStarsToken(value: string | null): void {
  token = value;
  if (value) {
    localStorage.setItem(TOKEN_KEY, value);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function errorFromResponse(response: Response): Promise<StarsApiError> {
  let message = `请求失败（${response.status}）`;
  try {
    const body = await response.json();
    if (typeof body?.detail === "string") {
      message = body.detail;
    } else if (Array.isArray(body?.detail) && typeof body.detail[0]?.msg === "string") {
      message = body.detail[0].msg;
    }
  } catch {
    // keep the status-based message
  }
  return new StarsApiError(message, response.status);
}

async function starsRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    Accept: "application/json",
    ...(init?.headers as Record<string, string> | undefined),
  };
  if (token) headers["X-Stars-Token"] = token;
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!response.ok) {
    throw await errorFromResponse(response);
  }
  return (await response.json()) as T;
}

function jsonBody(body: unknown): RequestInit {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

export function getStarsMeta(): Promise<StarsMeta> {
  return starsRequest<StarsMeta>("/api/stars/overview");
}

export interface StarsAuthInput {
  username: string;
  password: string;
  nickname?: string;
  affiliation?: string;
}

export async function registerScholar(
  input: StarsAuthInput,
): Promise<StarsSessionPayload> {
  const payload = await starsRequest<StarsSessionPayload>(
    "/api/stars/register",
    jsonBody(input),
  );
  setStarsToken(payload.token);
  return payload;
}

export async function loginScholar(
  input: StarsAuthInput,
): Promise<StarsSessionPayload> {
  const payload = await starsRequest<StarsSessionPayload>(
    "/api/stars/login",
    jsonBody(input),
  );
  setStarsToken(payload.token);
  return payload;
}

export function logoutScholar(): Promise<{ ok: boolean }> {
  return starsRequest<{ ok: boolean }>("/api/stars/logout", { method: "POST" });
}

export function getStarsMe(): Promise<{ user: StarsUser; stats: StarsUserStats }> {
  return starsRequest<{ user: StarsUser; stats: StarsUserStats }>("/api/stars/me");
}

export interface StarsPaperQuery {
  q?: string;
  field?: string;
  sort?: StarsSort;
  scope?: StarsScope;
}

export function listStarsPapers(
  query: StarsPaperQuery = {},
): Promise<{ papers: StarsPaperSummary[]; total: number }> {
  const params = new URLSearchParams();
  if (query.q) params.set("q", query.q);
  if (query.field) params.set("field", query.field);
  if (query.sort) params.set("sort", query.sort);
  if (query.scope) params.set("scope", query.scope);
  const suffix = params.toString() ? `?${params.toString()}` : "";
  return starsRequest<{ papers: StarsPaperSummary[]; total: number }>(
    `/api/stars/papers${suffix}`,
  );
}

export function getStarsPaper(paperId: number): Promise<StarsPaperDetail> {
  return starsRequest<StarsPaperDetail>(`/api/stars/papers/${paperId}`);
}

export interface StarsPaperInput {
  title: string;
  field: string;
  abstract: string;
  keywords: string;
  content: string;
}

export function createStarsPaper(input: StarsPaperInput): Promise<StarsPaperDetail> {
  return starsRequest<StarsPaperDetail>("/api/stars/papers", jsonBody(input));
}

export function toggleStarsFavorite(
  paperId: number,
): Promise<{ favorited: boolean; favorites: number }> {
  return starsRequest<{ favorited: boolean; favorites: number }>(
    `/api/stars/papers/${paperId}/favorite`,
    { method: "POST" },
  );
}

export interface StarsReviewInput {
  verdict: string;
  score: number;
  content: string;
}

export function createStarsReview(
  paperId: number,
  input: StarsReviewInput,
): Promise<StarsPaperDetail> {
  return starsRequest<StarsPaperDetail>(
    `/api/stars/papers/${paperId}/reviews`,
    jsonBody(input),
  );
}