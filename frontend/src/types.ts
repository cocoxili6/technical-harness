export interface Health {
  status: string;
  demo_mode: boolean;
  llm_configured: boolean;
  model: string;
  search: string;
  memory: string;
}

export interface ThreadSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface Source {
  title: string;
  authors: string;
  year: string;
  url: string;
  category?: string;
  summary: string;
}

export interface LearningProfile {
  background?: "none" | "course" | "research";
  goal?: "overview" | "project" | "research";
  weekly_hours?: number;
  preference?: "survey" | "classic" | "recent";
}

export interface PaperAnalysis {
  research_problem: string;
  method: string;
  contributions: string[];
  limitations: string[];
  prerequisites: string[];
  difficulty: "入门" | "中等" | "较难";
  difficulty_reason: string;
  reading_time: string;
  paper_type: "综述" | "方法" | "实证" | "理论" | "系统" | "其他";
}

export type ToolStatus = "running" | "done" | "error";

export interface MemoryItem {
  id: string;
  text: string;
  kind: "interest" | "background" | "goal" | "preference" | "progress" | "fact" | string;
  importance: number;
  stability_days: number;
  retention: number;
  recall_count: number;
  created_at: string;
  last_recalled_at: string;
  forgotten: boolean;
  source: "auto" | "manual" | string;
  pinned: boolean;
  edited_at: string;
}

export type MemoryLinkType = "about" | "related" | "supersedes";

export interface MemoryTopic {
  id: string;
  name: string;
  aliases: string[];
  created_at: string;
  source: "auto" | "manual" | string;
  count: number;
}

export interface MemoryLink {
  id: string;
  source: string;
  target: string;
  type: MemoryLinkType;
  origin: "auto" | "manual" | string;
  created_at: string;
}

export interface MemoryStats {
  active: number;
  forgotten: number;
  avg_retention: number;
  pinned?: number;
  topics?: number;
  links?: number;
  tombstones?: number;
}

export interface MemorySnapshot {
  items: MemoryItem[];
  topics: MemoryTopic[];
  links: MemoryLink[];
  stats: MemoryStats;
}

export interface TraceItem {
  id: string;
  name: string;
  query: string;
  status: ToolStatus;
  summary?: string;
  count?: number;
}

export type MessageStatus = "streaming" | "done" | "error" | "stopped";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  profile?: LearningProfile;
  sources?: Source[];
  trace?: TraceItem[];
  status?: MessageStatus;
  error?: string;
}

export interface ThreadDetail {
  id: string;
  title: string;
  created_at: string;
  messages: Array<{
    role: "user" | "assistant";
    content: string;
    profile?: LearningProfile;
    sources?: Source[];
    trace?: TraceItem[];
  }>;
}

export type BackendState = "connecting" | "online" | "offline";

export type StatusTone = "ok" | "demo" | "offline" | "loading";

export interface StarsUser {
  id: number;
  username: string;
  nickname: string;
  affiliation: string;
}

export interface StarsUserStats {
  favorites: number;
  submissions: number;
  reviews: number;
  is_member: boolean;
  balance_cents: number;
}

export interface StarsAuthor {
  id: number;
  nickname: string;
  affiliation: string;
}

export interface StarsPaperStats {
  views: number;
  favorites: number;
  reviews: number;
  avg_score: number | null;
}

export interface StarsPaperSummary {
  id: number;
  manuscript_no: string;
  title: string;
  field: string;
  abstract: string;
  keywords: string;
  created_at: string;
  author: StarsAuthor;
  stats: StarsPaperStats;
  favorited: boolean;
  reviewed: boolean;
}

export interface StarsReview {
  id: number;
  verdict: string;
  score: number;
  content: string;
  created_at: string;
  reviewer: {
    nickname: string;
    affiliation: string;
  };
}

export interface StarsPaperDetail extends StarsPaperSummary {
  content: string;
  reviews: StarsReview[];
}

export interface StarsOverview {
  papers: number;
  scholars: number;
  reviews: number;
  favorites: number;
  founded: string;
}

export interface StarsMeta {
  overview: StarsOverview;
  fields: string[];
  verdicts: string[];
  salon_price_cents: number;
  recharge_tiers: number[];
}

export interface StarsSalonAuthor {
  id: number | null;
  nickname: string;
  affiliation: string;
  is_member: boolean;
}

export interface StarsSalonMessage {
  id: number;
  paper_id: number;
  role: "user" | "assistant";
  content: string;
  created_at: string;
  author: StarsSalonAuthor;
}

export interface StarsDiscussion {
  messages: StarsSalonMessage[];
  price_cents: number;
  balance_cents: number | null;
  is_member: boolean;
}

export interface StarsMembership {
  stats: StarsUserStats;
  price_cents: number;
  tiers: number[];
}

export interface StarsSessionPayload {
  token: string;
  user: StarsUser;
  stats: StarsUserStats;
}

export type StarsScope = "all" | "favorites" | "mine";
export type StarsSort = "latest" | "hot";
