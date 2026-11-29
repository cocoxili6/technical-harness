import type {
  StarsDiscussion,
  StarsMembership,
  StarsMeta,
  StarsPaperDetail,
  StarsPaperSummary,
  StarsSalonMessage,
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

export function getStarsDiscussion(paperId: number): Promise<StarsDiscussion> {
  return starsRequest<StarsDiscussion>(
    `/api/stars/papers/${paperId}/discussion`,
  );
}

export function getStarsMembership(): Promise<StarsMembership> {
  return starsRequest<StarsMembership>("/api/stars/membership");
}

export function rechargeStars(amountCents: number): Promise<StarsMembership> {
  return starsRequest<StarsMembership>(
    "/api/stars/recharge",
    jsonBody({ amount_cents: amountCents }),
  );
}

export interface StarsSalonHandlers {
  onMeta?: (data: {
    message: StarsSalonMessage;
    price_cents: number;
    balance_cents: number;
  }) => void;
  onStatus?: (data: { text: string }) => void;
  onToken?: (data: { text: string }) => void;
  onDone?: (data: { reply: StarsSalonMessage; balance_cents: number }) => void;
  onError?: (data: { message: string; balance_cents: number | null }) => void;
}

interface SalonSseEvent {
  event: string;
  data: Record<string, unknown>;
}

function parseSalonEvent(block: string): SalonSseEvent | null {
  let event = "message";
  const dataLines: string[] = [];

  for (const rawLine of block.split(/\r?\n/)) {
    if (!rawLine || rawLine.startsWith(":")) continue;
    const separator = rawLine.indexOf(":");
    const field = separator === -1 ? rawLine : rawLine.slice(0, separator);
    let value = separator === -1 ? "" : rawLine.slice(separator + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") event = value;
    else if (field === "data") dataLines.push(value);
  }

  if (dataLines.length === 0) return null;
  try {
    return {
      event,
      data: JSON.parse(dataLines.join("\n")) as Record<string, unknown>,
    };
  } catch {
    return null;
  }
}

function dispatchSalon(event: SalonSseEvent, handlers: StarsSalonHandlers): void {
  const data = event.data;
  switch (event.event) {
    case "meta":
      if (data.message) {
        handlers.onMeta?.(data as unknown as Parameters<NonNullable<StarsSalonHandlers["onMeta"]>>[0]);
      }
      break;
    case "status":
      if (typeof data.text === "string") handlers.onStatus?.({ text: data.text });
      break;
    case "token":
      if (typeof data.text === "string") handlers.onToken?.({ text: data.text });
      break;
    case "done":
      if (data.reply) {
        handlers.onDone?.(data as unknown as Parameters<NonNullable<StarsSalonHandlers["onDone"]>>[0]);
      }
      break;
    case "error":
      handlers.onError?.({
        message:
          typeof data.message === "string" ? data.message : "发言失败，请重试。",
        balance_cents:
          typeof data.balance_cents === "number" ? data.balance_cents : null,
      });
      break;
    default:
      break;
  }
}

export async function streamStarsSalon(
  paperId: number,
  message: string,
  handlers: StarsSalonHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Accept: "text/event-stream",
  };
  if (token) headers["X-Stars-Token"] = token;

  const response = await fetch(
    `${API_BASE}/api/stars/papers/${paperId}/discussion/stream`,
    {
      method: "POST",
      headers,
      body: JSON.stringify({ message }),
      signal,
    },
  );
  if (!response.ok) {
    throw await errorFromResponse(response);
  }
  if (!response.body) {
    throw new Error("当前浏览器不支持流式响应。");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split(/\r?\n\r?\n/);
      buffer = blocks.pop() ?? "";
      for (const block of blocks) {
        const parsed = parseSalonEvent(block);
        if (parsed) dispatchSalon(parsed, handlers);
      }
    }

    buffer += decoder.decode();
    if (buffer.trim()) {
      const parsed = parseSalonEvent(buffer);
      if (parsed) dispatchSalon(parsed, handlers);
    }
  } catch (error) {
    await reader.cancel().catch(() => undefined);
    throw error;
  }
}