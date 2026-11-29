<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import MarkdownBody from "./MarkdownBody.vue";
import StarsAuthModal from "./StarsAuthModal.vue";
import StarsAvatar from "./StarsAvatar.vue";
import StarsComposeModal from "./StarsComposeModal.vue";
import StarsMemberModal from "./StarsMemberModal.vue";
import { relativeTime } from "../lib/format";
import {
  createStarsReview,
  getStarsDiscussion,
  getStarsMe,
  getStarsMeta,
  getStarsPaper,
  listStarsPapers,
  logoutScholar,
  setStarsToken,
  starsToken,
  StarsApiError,
  streamStarsSalon,
  toggleStarsFavorite,
} from "../lib/starsApi";
import type {
  StarsMeta,
  StarsPaperDetail,
  StarsPaperSummary,
  StarsSalonMessage,
  StarsScope,
  StarsSort,
  StarsUser,
  StarsUserStats,
} from "../types";

const emit = defineEmits<{
  (e: "back"): void;
}>();

const root = ref<HTMLElement | null>(null);
const meta = ref<StarsMeta | null>(null);
const papers = ref<StarsPaperSummary[]>([]);
const loading = ref(false);
const error = ref("");
const notice = ref("");

const user = ref<StarsUser | null>(null);
const userStats = ref<StarsUserStats | null>(null);
const authOpen = ref(false);
const authMode = ref<"login" | "register">("login");
const pending = ref<StarsScope | "compose" | null>(null);

const composeOpen = ref(false);
const detail = ref<StarsPaperDetail | null>(null);
const detailLoading = ref(false);

const query = ref("");
const activeField = ref("");
const sort = ref<StarsSort>("latest");
const scope = ref<StarsScope>("all");

const favoriteBusy = ref(false);
const reviewVerdict = ref("");
const reviewScore = ref(5);
const reviewContent = ref("");
const reviewSubmitting = ref(false);

const memberOpen = ref(false);
const salonMessages = ref<StarsSalonMessage[]>([]);
const salonListEl = ref<HTMLElement | null>(null);
const salonLoading = ref(false);
const salonError = ref("");
const salonText = ref("");
const salonStreaming = ref(false);
const salonStreamText = ref("");
const salonStatus = ref("");
let salonAbort: AbortController | null = null;

const tabs: Array<{ key: StarsScope; label: string }> = [
  { key: "all", label: "本期目录" },
  { key: "favorites", label: "我的文献库" },
  { key: "mine", label: "我的投稿" },
];

const fields = computed(() => meta.value?.fields ?? []);
const verdicts = computed(() => meta.value?.verdicts ?? []);
const salonPrice = computed(() => meta.value?.salon_price_cents ?? 2);
const repliesLeft = computed(() => {
  if (!salonPrice.value) return 0;
  return Math.floor((userStats.value?.balance_cents ?? 0) / salonPrice.value);
});
const isAuthor = computed(
  () => Boolean(user.value && detail.value && detail.value.author.id === user.value.id),
);
const canReview = computed(
  () => Boolean(user.value && detail.value && !detail.value.reviewed && !isAuthor.value),
);
const listCaption = computed(() => {
  if (scope.value === "favorites") return `我的文献库 · 共 ${papers.value.length} 篇`;
  if (scope.value === "mine") return `我的投稿 · 共 ${papers.value.length} 篇`;
  return `本期目录 · 共 ${papers.value.length} 篇`;
});
const emptyHint = computed(() => {
  if (scope.value === "favorites") {
    return "文献库里还没有收录任何论文。看到顺眼的，点进详情点个收录。";
  }
  if (scope.value === "mine") {
    return "你还没有投稿。本刊对内容不设门槛，对格式略有要求。";
  }
  if (query.value.trim() || activeField.value) {
    return "没有检索到匹配的论文。换个关键词，或者降低一点学术期待。";
  }
  return "本期暂无论文。";
});

let filterTimer: number | undefined;
let noticeTimer: number | undefined;

watch([query, activeField, sort, scope], () => {
  window.clearTimeout(filterTimer);
  filterTimer = window.setTimeout(() => void loadPapers(), 200);
});

function flash(message: string): void {
  notice.value = message;
  window.clearTimeout(noticeTimer);
  noticeTimer = window.setTimeout(() => {
    notice.value = "";
  }, 3200);
}

function fail(err: unknown): void {
  if (err instanceof StarsApiError && err.status === 401 && user.value) {
    clearSession();
  }
  error.value = err instanceof Error ? err.message : "操作失败，请重试。";
}

function clearSession(): void {
  setStarsToken(null);
  user.value = null;
  userStats.value = null;
}

async function loadMeta(): Promise<void> {
  try {
    meta.value = await getStarsMeta();
  } catch (err) {
    fail(err);
  }
}

async function loadPapers(): Promise<void> {
  loading.value = true;
  try {
    const result = await listStarsPapers({
      q: query.value.trim(),
      field: activeField.value,
      sort: sort.value,
      scope: scope.value,
    });
    papers.value = result.papers;
  } catch (err) {
    if (err instanceof StarsApiError && err.status === 401) {
      clearSession();
      if (scope.value !== "all") scope.value = "all";
    }
    fail(err);
  } finally {
    loading.value = false;
  }
}

function money(cents: number): string {
  return (cents / 100).toFixed(2);
}

function scrollSalonToBottom(force = false): void {
  requestAnimationFrame(() => {
    const element = salonListEl.value;
    if (!element) return;
    const distance = element.scrollHeight - element.scrollTop - element.clientHeight;
    if (!force && distance > 140) return;
    element.scrollTop = element.scrollHeight;
  });
}

async function loadDiscussion(paperId = detail.value?.id): Promise<void> {
  if (!paperId) return;
  salonLoading.value = true;
  salonError.value = "";
  try {
    const data = await getStarsDiscussion(paperId);
    salonMessages.value = data.messages;
  } catch (err) {
    salonError.value =
      err instanceof Error ? err.message : "沙龙记录加载失败。";
  } finally {
    salonLoading.value = false;
    void nextTick(() => scrollSalonToBottom(true));
  }
}

async function refreshUserStats(): Promise<void> {
  if (!starsToken()) return;
  try {
    const me = await getStarsMe();
    user.value = me.user;
    userStats.value = me.stats;
  } catch {
    // 余额刷新失败不影响论文阅读
  }
}

function stopSalonStream(): void {
  salonAbort?.abort();
  salonAbort = null;
}

function onRecharged(stats: StarsUserStats): void {
  userStats.value = stats;
  flash(`充值成功，当前余额 ¥${money(stats.balance_cents)}。`);
}

async function sendSalon(): Promise<void> {
  if (!detail.value || !user.value || salonStreaming.value) return;
  if (!userStats.value?.is_member) {
    memberOpen.value = true;
    return;
  }
  if ((userStats.value.balance_cents ?? 0) < salonPrice.value) {
    memberOpen.value = true;
    return;
  }
  const text = salonText.value.trim();
  if (!text) return;

  salonError.value = "";
  salonStatus.value = "";
  salonStreamText.value = "";
  salonText.value = "";
  salonStreaming.value = true;

  const pendingId = -Date.now();
  salonMessages.value.push({
    id: pendingId,
    paper_id: detail.value.id,
    role: "user",
    content: text,
    created_at: new Date().toISOString(),
    author: {
      id: user.value.id,
      nickname: user.value.nickname,
      affiliation: user.value.affiliation,
      is_member: Boolean(userStats.value?.is_member),
    },
  });

  void nextTick(() => scrollSalonToBottom(true));

  const controller = new AbortController();
  salonAbort = controller;
  let saved = false;
  let streamed = "";

  try {
    await streamStarsSalon(
      detail.value.id,
      text,
      {
        onMeta: (data) => {
          saved = true;
          const index = salonMessages.value.findIndex(
            (message) => message.id === pendingId,
          );
          if (index >= 0) salonMessages.value[index] = data.message;
          else salonMessages.value.push(data.message);
          if (userStats.value) {
            userStats.value.balance_cents = data.balance_cents;
          }
          void nextTick(() => scrollSalonToBottom(true));
        },
        onStatus: ({ text: status }) => {
          salonStatus.value = status;
        },
        onToken: ({ text: token }) => {
          streamed += token;
          salonStreamText.value = streamed;
          salonStatus.value = "";
          scrollSalonToBottom();
        },
        onDone: ({ reply, balance_cents }) => {
          salonMessages.value.push(reply);
          if (userStats.value) {
            userStats.value.balance_cents = balance_cents;
          }
          salonStreamText.value = "";
          salonStatus.value = "";
          void nextTick(() => scrollSalonToBottom());
        },
        onError: (data) => {
          salonError.value = data.message;
          if (userStats.value && data.balance_cents !== null) {
            userStats.value.balance_cents = data.balance_cents;
          }
          salonStreamText.value = "";
          salonStatus.value = "";
        },
      },
      controller.signal,
    );
    if (!saved && !controller.signal.aborted) {
      salonError.value = "发言未送达，请重试。";
    }
  } catch (err) {
    const aborted =
      controller.signal.aborted ||
      (err instanceof DOMException && err.name === "AbortError");
    if (!aborted) {
      salonError.value =
        err instanceof Error ? err.message : "发言失败，请重试。";
      if (!saved) {
        const index = salonMessages.value.findIndex(
          (message) => message.id === pendingId,
        );
        if (index >= 0) salonMessages.value.splice(index, 1);
        salonText.value = text;
      }
      if (err instanceof StarsApiError && err.status === 401) {
        clearSession();
        memberOpen.value = false;
      }
      void refreshUserStats();
    }
  } finally {
    if (salonAbort === controller) salonAbort = null;
    salonStreaming.value = false;
    salonStreamText.value = "";
    salonStatus.value = "";
  }
}

async function boot(): Promise<void> {
  await Promise.all([loadMeta(), loadPapers()]);
  if (!starsToken()) return;
  try {
    const me = await getStarsMe();
    user.value = me.user;
    userStats.value = me.stats;
    await loadPapers();
  } catch {
    clearSession();
  }
}

function openAuth(
  mode: "login" | "register",
  action: StarsScope | "compose" | null = null,
): void {
  authMode.value = mode;
  pending.value = action;
  authOpen.value = true;
}

function onAuthed(payload: { user: StarsUser; stats: StarsUserStats }): void {
  user.value = payload.user;
  userStats.value = payload.stats;
  const action = pending.value;
  pending.value = null;
  if (action === "compose") {
    composeOpen.value = true;
  } else if (action) {
    scope.value = action;
  }
  flash(`欢迎，${payload.user.nickname} 学者。`);
  void loadMeta();
  void loadPapers();
}

function chooseScope(next: StarsScope): void {
  if (next !== "all" && !user.value) {
    openAuth("login", next);
    return;
  }
  scope.value = next;
}

function openCompose(): void {
  if (!user.value) {
    openAuth("register", "compose");
    return;
  }
  composeOpen.value = true;
}

async function openPaper(id: number): Promise<void> {
  stopSalonStream();
  salonMessages.value = [];
  salonText.value = "";
  salonError.value = "";
  salonStreamText.value = "";
  salonStatus.value = "";
  detailLoading.value = true;
  error.value = "";
  try {
    detail.value = await getStarsPaper(id);
    reviewVerdict.value = "";
    reviewScore.value = 5;
    reviewContent.value = "";
    root.value?.scrollTo({ top: 0, behavior: "smooth" });
    void loadDiscussion(id);
  } catch (err) {
    fail(err);
  } finally {
    detailLoading.value = false;
  }
}

function closePaper(): void {
  stopSalonStream();
  void refreshUserStats();
  detail.value = null;
  salonMessages.value = [];
  salonText.value = "";
  salonError.value = "";
  salonStreamText.value = "";
  salonStatus.value = "";
  void loadPapers();
}

function onCreated(paper: StarsPaperDetail): void {
  composeOpen.value = false;
  flash("投稿已受理，请等待同行评审。");
  if (userStats.value) userStats.value.submissions += 1;
  detail.value = paper;
  void loadMeta();
  void loadPapers();
  root.value?.scrollTo({ top: 0 });
}

async function toggleFavorite(): Promise<void> {
  if (!detail.value) return;
  if (!user.value) {
    openAuth("login");
    return;
  }
  favoriteBusy.value = true;
  try {
    const result = await toggleStarsFavorite(detail.value.id);
    detail.value.favorited = result.favorited;
    detail.value.stats.favorites = result.favorites;
    const item = papers.value.find((paper) => paper.id === detail.value?.id);
    if (item) {
      item.favorited = result.favorited;
      item.stats.favorites = result.favorites;
    }
    if (userStats.value && result.favorited) {
      userStats.value.favorites += 1;
    } else if (userStats.value && userStats.value.favorites > 0) {
      userStats.value.favorites -= 1;
    }
    flash(result.favorited ? "已收录进你的文献库。" : "已从文献库中移出。");
  } catch (err) {
    fail(err);
  } finally {
    favoriteBusy.value = false;
  }
}

async function submitReview(): Promise<void> {
  if (!detail.value || reviewSubmitting.value) return;
  if (!user.value) {
    openAuth("login");
    return;
  }
  if (!reviewVerdict.value) {
    error.value = "请选择一个审稿结论。";
    return;
  }
  if (reviewContent.value.trim().length < 2) {
    error.value = "评审意见太短了，至少写两个字。";
    return;
  }
  reviewSubmitting.value = true;
  error.value = "";
  try {
    const updated = await createStarsReview(detail.value.id, {
      verdict: reviewVerdict.value,
      score: reviewScore.value,
      content: reviewContent.value.trim(),
    });
    detail.value = updated;
    reviewVerdict.value = "";
    reviewScore.value = 5;
    reviewContent.value = "";
    flash("评审意见已提交，感谢你为学术界做出的贡献。");
    void loadMeta();
    void loadPapers();
  } catch (err) {
    fail(err);
  } finally {
    reviewSubmitting.value = false;
  }
}

async function logout(): Promise<void> {
  stopSalonStream();
  memberOpen.value = false;
  try {
    await logoutScholar();
  } catch {
    // token 已失效时也照常清理本地状态
  }
  clearSession();
  if (detail.value) {
    void loadDiscussion(detail.value.id);
  }
  scope.value = "all";
  if (detail.value) {
    detail.value.favorited = false;
    detail.value.reviewed = false;
  }
  void loadPapers();
  flash("已退出登录。");
}

function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
}

function stars(score: number): string {
  const value = Math.max(1, Math.min(5, Math.round(score)));
  return "★".repeat(value) + "☆".repeat(5 - value);
}

function verdictClass(verdict: string): string {
  if (verdict === "建议录用") return "accept";
  if (verdict === "小修后录用") return "minor";
  if (verdict === "大修后重审") return "major";
  if (verdict === "建议拒稿") return "reject";
  return "confused";
}

function onKey(event: KeyboardEvent): void {
  if (event.key !== "Escape") return;
  if (authOpen.value || composeOpen.value) return;
  if (detail.value) closePaper();
}

onMounted(() => {
  void boot();
  window.addEventListener("keydown", onKey);
});

onBeforeUnmount(() => {
  stopSalonStream();
  window.removeEventListener("keydown", onKey);
  window.clearTimeout(filterTimer);
  window.clearTimeout(noticeTimer);
});
</script>

<template>
  <div ref="root" class="stars-shell">
    <header class="stars-topbar">
      <button class="stars-back" type="button" @click="emit('back')">
        ← 返回研途
      </button>

      <div class="stars-brandline">
        <span class="stars-seal" aria-hidden="true">星</span>
        <div class="stars-brandtext">
          <span class="stars-name">群星闪耀</span>
          <span class="stars-sub">JOURNAL OF SHINING STARS</span>
        </div>
      </div>

      <div class="stars-account">
        <template v-if="user">
          <StarsAvatar
            :name="user.nickname"
            :member="userStats?.is_member"
            size="sm"
          />
          <span class="account-name">{{ user.nickname }}</span>
          <button class="balance-chip" type="button" @click="memberOpen = true">
            {{
              userStats?.is_member
                ? `余额 ¥${money(userStats.balance_cents)}`
                : "开通会员"
            }}
          </button>
          <span class="account-meta">
            收录 {{ userStats?.favorites ?? 0 }} · 投稿 {{ userStats?.submissions ?? 0 }}
          </span>
          <button class="text-btn" type="button" @click="logout">退出</button>
        </template>
        <template v-else>
          <button class="text-btn" type="button" @click="openAuth('login')">登录</button>
          <button class="small-primary" type="button" @click="openAuth('register')">
            申请学者档案
          </button>
        </template>
      </div>
    </header>

    <main class="stars-main" :class="{ 'detail-main': detail }">
      <div v-if="notice" class="stars-notice" role="status">{{ notice }}</div>
      <div v-if="error" class="stars-error" role="status">
        <span>{{ error }}</span>
        <button type="button" @click="error = ''">关闭</button>
      </div>

      <div v-if="detailLoading" class="stars-hint">正在调阅论文…</div>

      <template v-else-if="detail">
        <button class="back-to-list" type="button" @click="closePaper">
          ← 返回本期目录
        </button>

        <div class="paper-detail-layout">
          <article class="paper-detail">
            <header class="detail-head">
            <div class="detail-kicker">
              {{ detail.field }}
              <span aria-hidden="true">·</span>
              {{ detail.manuscript_no }}
              <span aria-hidden="true">·</span>
              群星闪耀学报
            </div>
            <h1>{{ detail.title }}</h1>
            <p class="detail-authors">
              {{ detail.author.nickname }}
              <span v-if="detail.author.affiliation"> · {{ detail.author.affiliation }}</span>
            </p>
            <div class="detail-meta">
              <span>收稿 {{ formatDate(detail.created_at) }}</span>
              <span>阅读 {{ detail.stats.views }}</span>
              <span>收录 {{ detail.stats.favorites }}</span>
              <span>评审 {{ detail.stats.reviews }}</span>
              <span v-if="detail.stats.avg_score !== null">
                均分 {{ detail.stats.avg_score }}
              </span>
            </div>
          </header>

          <section class="abstract-block">
            <div class="block-label">摘要 · ABSTRACT</div>
            <p>{{ detail.abstract }}</p>
            <p v-if="detail.keywords" class="keywords">关键词：{{ detail.keywords }}</p>
          </section>

          <div class="detail-tools">
            <button
              class="fav-btn"
              :class="{ active: detail.favorited }"
              type="button"
              :disabled="favoriteBusy"
              @click="toggleFavorite"
            >
              <span aria-hidden="true">{{ detail.favorited ? "★" : "☆" }}</span>
              {{ detail.favorited ? "已收录 · 移出文献库" : "收录进我的文献库" }}
            </button>
            <span class="detail-hint">
              {{
                detail.favorited
                  ? "这篇论文已进入你的个人文献库。"
                  : "收录表示你认为这篇论文值得被引用（大概）。"
              }}
            </span>
          </div>

          <section class="paper-body">
            <MarkdownBody :content="detail.content" />
          </section>

          <section class="review-section">
            <div class="review-heading">
              <h2>同行评审</h2>
              <span>PEER REVIEW · {{ detail.reviews.length }} 份</span>
            </div>
            <p class="review-note">
              本刊实行单盲评审：审稿人知道作者是谁，作者也大概猜得到。
            </p>

            <div v-for="review in detail.reviews" :key="review.id" class="review-card">
              <div class="review-top">
                <span class="verdict" :class="verdictClass(review.verdict)">
                  {{ review.verdict }}
                </span>
                <span class="review-stars" :aria-label="`${review.score} 分`">
                  {{ stars(review.score) }}
                </span>
                <span class="reviewer">
                  {{ review.reviewer.nickname }}
                  <template v-if="review.reviewer.affiliation">
                    · {{ review.reviewer.affiliation }}
                  </template>
                </span>
                <span class="review-time">{{ relativeTime(review.created_at) }}</span>
              </div>
              <p>{{ review.content }}</p>
            </div>

            <p v-if="!detail.reviews.length" class="review-empty">
              暂无评审意见，欢迎第一位审稿人。
            </p>

            <div v-if="canReview" class="review-form-block">
              <h3>提交评审意见 <span>SUBMIT REVIEW</span></h3>
              <div class="review-form-row">
                <label class="review-select">
                  <span>审稿结论</span>
                  <select v-model="reviewVerdict">
                    <option value="" disabled>请选择</option>
                    <option v-for="item in verdicts" :key="item" :value="item">
                      {{ item }}
                    </option>
                  </select>
                </label>
                <div class="score-picker">
                  <span>严谨性评分</span>
                  <div class="score-stars">
                    <button
                      v-for="n in 5"
                      :key="n"
                      type="button"
                      :class="{ on: n <= reviewScore }"
                      :aria-label="`${n} 分`"
                      @click="reviewScore = n"
                    >
                      ★
                    </button>
                  </div>
                </div>
              </div>
              <textarea
                v-model="reviewContent"
                rows="4"
                maxlength="2000"
                placeholder="请从创新性、严谨性与可读性三个维度，给出你一本正经的看法。"
              ></textarea>
              <button
                class="small-primary submit-review"
                type="button"
                :disabled="reviewSubmitting"
                @click="submitReview"
              >
                {{ reviewSubmitting ? "提交中…" : "提交评审意见" }}
              </button>
            </div>

            <div v-else-if="!user" class="review-gate">
              <button class="text-btn accent" type="button" @click="openAuth('login')">
                登录后提交同行评审
              </button>
            </div>
            <p v-else-if="isAuthor" class="review-empty">
              作者不能给自己的论文写评审意见。这是本刊为数不多的坚持。
            </p>
            <p v-else class="review-empty">
              你已提交过评审意见。本刊原则上不接受同一审稿人重复评审。
            </p>
          </section>
          </article>

          <aside class="salon-rail" aria-label="学术沙龙">
            <section class="salon-section">
              <div class="salon-heading">
              <h2>学术沙龙</h2>
              <span>AI SALON · {{ salonMessages.length }} 条发言</span>
              <button
                class="salon-refresh"
                type="button"
                :disabled="salonLoading || salonStreaming"
                @click="loadDiscussion(detail.id)"
              >
                刷新
              </button>
            </div>
            <p class="salon-note">
              值班编辑由 AI 扮演，只记得这篇论文和本沙龙的讨论；仅会员可发言，
              每次发言扣除 ¥{{ money(salonPrice) }}。
            </p>

            <div v-if="salonLoading" class="salon-hint">正在调取沙龙记录…</div>
            <div v-else ref="salonListEl" class="salon-list">
              <div
                v-for="message in salonMessages"
                :key="message.id"
                class="salon-message"
                :class="{ ai: message.role === 'assistant' }"
              >
                <StarsAvatar
                  :name="message.author.nickname"
                  :ai="message.role === 'assistant'"
                  :member="message.author.is_member"
                />
                <div class="salon-bubble">
                  <div class="salon-meta">
                    <strong>{{ message.author.nickname }}</strong>
                    <span v-if="message.author.affiliation" class="salon-affiliation">
                      {{ message.author.affiliation }}
                    </span>
                    <span v-if="message.role === 'assistant'" class="ai-badge">AI</span>
                    <span v-else-if="message.author.is_member" class="member-badge">
                      会员
                    </span>
                    <span class="salon-time">{{ relativeTime(message.created_at) }}</span>
                  </div>
                  <p class="salon-content">{{ message.content }}</p>
                </div>
              </div>

              <div v-if="salonStreaming" class="salon-message ai streaming">
                <StarsAvatar name="值班编辑" ai />
                <div class="salon-bubble">
                  <div class="salon-meta">
                    <strong>值班编辑</strong>
                    <span class="ai-badge">AI</span>
                    <span class="salon-time">正在发言</span>
                  </div>
                  <p class="salon-content">
                    <template v-if="salonStreamText">{{ salonStreamText }}</template>
                    <template v-else>
                      {{ salonStatus || "值班编辑正在翻阅论文…" }}
                    </template>
                    <span class="salon-caret" aria-hidden="true"></span>
                  </p>
                </div>
              </div>

              <p
                v-if="!salonMessages.length && !salonStreaming"
                class="salon-empty"
              >
                沙龙尚未开讲。第一位发言的学者将获得值班编辑的全部注意。
              </p>
            </div>

            <p v-if="salonError" class="salon-error">{{ salonError }}</p>

            <div class="salon-composer">
              <template v-if="!user">
                <button
                  class="text-btn accent"
                  type="button"
                  @click="openAuth('login')"
                >
                  登录后参加学术沙龙
                </button>
              </template>
              <template v-else-if="!userStats?.is_member">
                <div class="salon-gate">
                  <span>学术沙龙仅对会员开放。充值 1 元即可入会，并按次计费。</span>
                  <button
                    class="small-primary"
                    type="button"
                    @click="memberOpen = true"
                  >
                    充值入会
                  </button>
                </div>
              </template>
              <template v-else-if="(userStats?.balance_cents ?? 0) < salonPrice">
                <div class="salon-gate">
                  <span>
                    余额不足：本次发言需要 ¥{{ money(salonPrice) }}，当前余额
                    ¥{{ money(userStats?.balance_cents ?? 0) }}。
                  </span>
                  <button
                    class="small-primary"
                    type="button"
                    @click="memberOpen = true"
                  >
                    去充值
                  </button>
                </div>
              </template>
              <template v-else>
                <textarea
                  v-model="salonText"
                  rows="3"
                  maxlength="1000"
                  :disabled="salonStreaming"
                  placeholder="就这篇论文向值班编辑提问，或发表你的学术意见…"
                  @keydown.enter.exact.prevent="sendSalon"
                ></textarea>
                <div class="salon-send-row">
                  <span>
                    本次发言 ¥{{ money(salonPrice) }} · 余额
                    ¥{{ money(userStats?.balance_cents ?? 0) }}（还可发言
                    {{ repliesLeft }} 次）
                  </span>
                  <button
                    class="small-primary"
                    type="button"
                    :disabled="salonStreaming || !salonText.trim()"
                    @click="sendSalon"
                  >
                    {{ salonStreaming ? "值班编辑思考中…" : "发言" }}
                  </button>
                </div>
              </template>
            </div>
            </section>
          </aside>
        </div>
      </template>

      <template v-else>
        <section class="masthead">
          <div class="masthead-kicker">
            第 {{ new Date().getFullYear() }} 卷 · 内部交流 · 非核心期刊（大概）
          </div>
          <h1>群星闪耀学报</h1>
          <p class="masthead-sub">
            本刊只收格式端正的论文，内容概不负责
          </p>
          <div class="masthead-stats">
            <div class="stat">
              <strong>{{ meta?.overview.papers ?? "—" }}</strong>
              <span>在架论文</span>
            </div>
            <div class="stat">
              <strong>{{ meta?.overview.scholars ?? "—" }}</strong>
              <span>注册学者</span>
            </div>
            <div class="stat">
              <strong>{{ meta?.overview.reviews ?? "—" }}</strong>
              <span>评审意见</span>
            </div>
            <div class="stat">
              <strong>{{ meta?.overview.favorites ?? "—" }}</strong>
              <span>累计收录</span>
            </div>
          </div>
        </section>

        <div class="directory-head">
          <div class="scope-tabs" role="tablist" aria-label="期刊分区">
            <button
              v-for="tab in tabs"
              :key="tab.key"
              type="button"
              :class="{ active: scope === tab.key }"
              @click="chooseScope(tab.key)"
            >
              {{ tab.label }}
            </button>
          </div>
          <button class="small-primary" type="button" @click="openCompose">
            投稿
          </button>
        </div>

        <div class="filter-bar">
          <input
            v-model="query"
            class="search-input"
            type="search"
            placeholder="检索标题、摘要或关键词"
            aria-label="检索论文"
          />
          <select v-model="activeField" class="field-select" aria-label="栏目筛选">
            <option value="">全部栏目</option>
            <option v-for="item in fields" :key="item" :value="item">{{ item }}</option>
          </select>
          <div class="sort-group" role="group" aria-label="排序">
            <button
              type="button"
              :class="{ active: sort === 'latest' }"
              @click="sort = 'latest'"
            >
              最新
            </button>
            <button type="button" :class="{ active: sort === 'hot' }" @click="sort = 'hot'">
              最热
            </button>
          </div>
        </div>

        <p class="list-caption">{{ listCaption }}</p>

        <div v-if="loading" class="stars-hint">正在调阅本期目录…</div>
        <div v-else-if="!papers.length" class="stars-hint">{{ emptyHint }}</div>

        <article
          v-for="paper in papers"
          :key="paper.id"
          class="paper-card"
          role="link"
          tabindex="0"
          @click="openPaper(paper.id)"
          @keydown.enter.prevent="openPaper(paper.id)"
        >
          <div class="paper-card-head">
            <span class="field-tag">{{ paper.field }}</span>
            <span class="paper-no">{{ paper.manuscript_no }}</span>
            <span v-if="paper.favorited" class="paper-faved">★ 已收录</span>
          </div>
          <h2>{{ paper.title }}</h2>
          <p class="paper-authors">
            {{ paper.author.nickname }}
            <template v-if="paper.author.affiliation">
              · {{ paper.author.affiliation }}
            </template>
          </p>
          <p class="paper-quote">{{ paper.abstract }}</p>
          <div class="paper-foot">
            <span>阅读 {{ paper.stats.views }}</span>
            <span>收录 {{ paper.stats.favorites }}</span>
            <span>评审 {{ paper.stats.reviews }}</span>
            <span v-if="paper.stats.avg_score !== null">均分 {{ paper.stats.avg_score }}</span>
            <span class="paper-time">{{ relativeTime(paper.created_at) }}</span>
            <span class="paper-enter">阅读全文 →</span>
          </div>
        </article>
      </template>
    </main>

    <footer class="stars-footer">
      群星闪耀学报 · 所有论文均以严肃格式呈现不严肃内容 · 仅供学术幽默
    </footer>

    <StarsAuthModal
      v-if="authOpen"
      :mode="authMode"
      @close="authOpen = false"
      @authed="onAuthed"
    />
    <StarsComposeModal
      v-if="composeOpen"
      :fields="fields"
      @close="composeOpen = false"
      @created="onCreated"
    />
    <StarsMemberModal
      v-if="memberOpen && user && userStats"
      :user="user"
      :stats="userStats"
      :price-cents="salonPrice"
      :tiers="meta?.recharge_tiers ?? [100, 500, 2000]"
      @close="memberOpen = false"
      @updated="onRecharged"
    />
  </div>
</template>

<style scoped>
.stars-shell {
  height: 100vh;
  height: 100dvh;
  overflow-y: auto;
  background:
    radial-gradient(900px 420px at 50% -6%, rgba(255, 252, 245, 0.95), rgba(255, 252, 245, 0) 62%),
    var(--paper);
}

.stars-topbar {
  position: sticky;
  top: 0;
  z-index: 30;
  display: flex;
  align-items: center;
  gap: 18px;
  padding: 11px 28px;
  border-bottom: 1px solid var(--line);
  background: rgba(243, 238, 227, 0.86);
  backdrop-filter: blur(10px);
}

.stars-back {
  flex: 0 0 auto;
  padding: 4px 0;
  border: 0;
  background: none;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 9.5px;
  letter-spacing: 0.08em;
}

.stars-back:hover {
  color: var(--accent);
}

.stars-brandline {
  display: flex;
  align-items: center;
  gap: 9px;
  padding-left: 18px;
  border-left: 1px solid var(--line);
}

.stars-seal {
  display: grid;
  place-items: center;
  width: 27px;
  height: 27px;
  background: var(--accent);
  color: #fbf8f1;
  font-family: var(--font-serif);
  font-size: 14px;
  transform: rotate(-3deg);
}

.stars-brandtext {
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.stars-name {
  font-family: var(--font-serif);
  font-size: 14px;
  letter-spacing: 0.1em;
  line-height: 1.2;
}

.stars-sub {
  font-family: var(--font-mono);
  font-size: 7.5px;
  letter-spacing: 0.16em;
  color: var(--muted);
}

.stars-account {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-left: auto;
}

.account-name {
  font-family: var(--font-serif);
  font-size: 13px;
  color: var(--ink);
}

.account-meta {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: 0.06em;
  color: var(--muted);
}

.balance-chip {
  padding: 4px 8px;
  border: 1px solid rgba(180, 132, 43, 0.45);
  background: rgba(180, 132, 43, 0.08);
  color: #7a5a1e;
  font-family: var(--font-mono);
  font-size: 8.5px;
  letter-spacing: 0.04em;
  white-space: nowrap;
}

.balance-chip:hover {
  border-color: var(--accent);
  color: var(--accent);
}

.text-btn {
  padding: 2px 0;
  border: 0;
  background: none;
  color: var(--muted);
  font-size: 11.5px;
  text-decoration: underline;
  text-underline-offset: 3px;
}

.text-btn:hover,
.text-btn.accent {
  color: var(--accent);
}

.small-primary {
  padding: 7px 15px;
  border: 1px solid var(--accent);
  background: transparent;
  color: var(--accent);
  font-family: var(--font-serif);
  font-size: 12.5px;
  letter-spacing: 0.1em;
  transition:
    background-color 150ms ease,
    color 150ms ease;
}

.small-primary:hover {
  background: var(--accent);
  color: #fbf8f1;
}

.stars-main {
  width: 100%;
  max-width: 980px;
  margin: 0 auto;
  padding: 34px 32px 54px;
}

.stars-main.detail-main {
  max-width: 1240px;
}

.stars-notice {
  margin-bottom: 14px;
  padding: 9px 12px;
  border-left: 2px solid var(--ok);
  background: rgba(92, 107, 69, 0.08);
  font-size: 11.5px;
  color: #4a5737;
}

.stars-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
  padding: 9px 12px;
  border-left: 2px solid var(--danger);
  background: rgba(158, 47, 36, 0.07);
  font-size: 11.5px;
  color: var(--danger);
}

.stars-error button {
  padding: 0;
  border: 0;
  background: none;
  color: inherit;
  font-size: 11px;
  text-decoration: underline;
}

.masthead {
  padding: 20px 0 30px;
  border-bottom: 3px double var(--line-strong);
  text-align: center;
}

.masthead-kicker {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: 0.22em;
  color: var(--muted);
}

.masthead h1 {
  margin: 16px 0 10px;
  font-family: var(--font-serif);
  font-size: clamp(44px, 7vw, 68px);
  font-weight: 600;
  letter-spacing: 0.1em;
  line-height: 1.2;
  color: var(--ink);
}

.masthead-sub {
  margin: 0 auto;
  max-width: 520px;
  font-family: var(--font-serif);
  font-size: 12.5px;
  letter-spacing: 0.12em;
  color: var(--muted);
}

.masthead-stats {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  margin-top: 26px;
}

.stat {
  padding: 2px 10px;
  border-left: 1px solid var(--line);
}

.stat:first-child {
  border-left: 0;
}

.stat strong {
  display: block;
  font-family: var(--font-serif);
  font-size: 23px;
  font-weight: 600;
  color: var(--ink);
}

.stat span {
  display: block;
  margin-top: 3px;
  font-family: var(--font-mono);
  font-size: 8.5px;
  letter-spacing: 0.14em;
  color: var(--muted);
}

.directory-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  margin-top: 28px;
}

.scope-tabs {
  display: flex;
  gap: 22px;
}

.scope-tabs button {
  padding: 5px 1px;
  border: 0;
  border-bottom: 2px solid transparent;
  background: none;
  color: var(--muted);
  font-family: var(--font-serif);
  font-size: 13.5px;
  letter-spacing: 0.06em;
  transition: color 140ms ease;
}

.scope-tabs button:hover {
  color: var(--ink);
}

.scope-tabs button.active {
  border-bottom-color: var(--accent);
  color: var(--ink);
}

.filter-bar {
  display: flex;
  align-items: stretch;
  gap: 10px;
  margin-top: 16px;
}

.search-input {
  flex: 1;
  min-width: 0;
  padding: 8px 12px;
  border: 1px solid var(--line-strong);
  background: rgba(251, 248, 241, 0.55);
  font-size: 12.5px;
  color: var(--ink);
}

.search-input:focus {
  border-color: var(--accent);
  outline: none;
}

.field-select {
  width: 140px;
  padding: 8px 10px;
  border: 1px solid var(--line-strong);
  background: rgba(251, 248, 241, 0.55);
  font-size: 12px;
  color: var(--ink-soft);
}

.sort-group {
  display: flex;
  border: 1px solid var(--line-strong);
}

.sort-group button {
  padding: 0 13px;
  border: 0;
  background: transparent;
  color: var(--muted);
  font-size: 11.5px;
}

.sort-group button + button {
  border-left: 1px solid var(--line);
}

.sort-group button.active {
  background: rgba(166, 58, 43, 0.08);
  color: var(--accent);
}

.list-caption {
  margin: 24px 0 0;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--line-strong);
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: 0.16em;
  color: var(--muted);
}

.paper-card {
  padding: 20px 10px 19px;
  border-bottom: 1px solid var(--line);
  cursor: pointer;
  transition:
    background-color 150ms ease,
    padding-left 150ms ease;
}

.paper-card:hover,
.paper-card:focus-visible {
  padding-left: 16px;
  background: rgba(251, 248, 241, 0.6);
  outline: none;
}

.paper-card-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.field-tag {
  padding: 2px 7px;
  border: 1px solid rgba(166, 58, 43, 0.3);
  background: rgba(166, 58, 43, 0.07);
  color: var(--accent);
  font-size: 9.5px;
  letter-spacing: 0.08em;
}

.paper-no {
  font-family: var(--font-mono);
  font-size: 8.5px;
  letter-spacing: 0.1em;
  color: var(--muted);
}

.paper-faved {
  margin-left: auto;
  font-family: var(--font-mono);
  font-size: 8.5px;
  letter-spacing: 0.08em;
  color: #b4842b;
}

.paper-card h2 {
  margin: 9px 0 5px;
  font-family: var(--font-serif);
  font-size: 21px;
  font-weight: 600;
  line-height: 1.5;
  letter-spacing: 0.01em;
  color: var(--ink);
}

.paper-card:hover h2 {
  color: var(--accent-deep);
}

.paper-authors {
  margin: 0;
  font-size: 11px;
  color: var(--muted);
}

.paper-quote {
  display: -webkit-box;
  margin: 9px 0 0;
  overflow: hidden;
  font-family: var(--font-serif);
  font-size: 13px;
  line-height: 1.85;
  color: var(--ink-soft);
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.paper-foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 14px;
  margin-top: 11px;
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: 0.04em;
  color: var(--muted);
}

.paper-time {
  margin-left: auto;
}

.paper-enter {
  color: var(--accent);
}

.stars-hint {
  padding: 44px 10px;
  border-bottom: 1px solid var(--line);
  font-family: var(--font-serif);
  font-size: 13.5px;
  color: var(--muted);
  text-align: center;
}

.back-to-list {
  margin-bottom: 18px;
  padding: 2px 0;
  border: 0;
  background: none;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 9.5px;
  letter-spacing: 0.08em;
}

.back-to-list:hover {
  color: var(--accent);
}

.paper-detail {
  max-width: 780px;
  margin: 0 auto;
}

.paper-detail-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 352px;
  gap: 30px;
  align-items: start;
}

.paper-detail-layout .paper-detail {
  max-width: none;
  margin: 0;
}

.salon-rail {
  min-width: 0;
}

@media (min-width: 1021px) {
  .salon-rail {
    position: sticky;
    top: 72px;
  }

  .salon-rail .salon-section {
    display: flex;
    flex-direction: column;
    height: clamp(380px, calc(100vh - 96px), 860px);
    margin-top: 0;
    padding: 0;
    border: 1px solid var(--line-strong);
    background: rgba(251, 248, 241, 0.55);
  }

  .salon-rail .salon-heading {
    padding: 13px 14px 0;
  }

  .salon-rail .salon-note {
    padding: 0 14px;
  }

  .salon-rail .salon-list {
    flex: 1;
    min-height: 0;
    margin-top: 8px;
    padding: 0 14px;
    overflow-y: auto;
    overscroll-behavior: contain;
  }

  .salon-rail .salon-message {
    gap: 9px;
    padding: 12px 0;
  }

  .salon-rail .salon-content {
    font-size: 12.5px;
    line-height: 1.8;
  }

  .salon-rail .salon-composer {
    margin-top: 0;
    padding: 10px 14px 12px;
    border: 0;
    border-top: 1px solid var(--line);
    background: transparent;
  }

  .salon-rail .salon-error {
    margin: 0 14px 10px;
  }

  .salon-rail .salon-hint,
  .salon-rail .salon-empty {
    padding: 18px 0;
  }
}

@media (max-width: 1020px) {
  .stars-main.detail-main {
    max-width: 980px;
  }

  .paper-detail-layout {
    grid-template-columns: 1fr;
    gap: 0;
  }

  .paper-detail-layout .paper-detail {
    max-width: 780px;
    margin: 0 auto;
  }

  .salon-rail {
    width: 100%;
    max-width: 780px;
    margin: 0 auto;
  }
}

.detail-head {
  padding-bottom: 20px;
  border-bottom: 3px double var(--line-strong);
}

.detail-kicker {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: 0.12em;
  color: var(--muted);
}

.detail-head h1 {
  margin: 13px 0 10px;
  font-family: var(--font-serif);
  font-size: clamp(26px, 4vw, 34px);
  font-weight: 600;
  line-height: 1.45;
  letter-spacing: 0.01em;
}

.detail-authors {
  margin: 0;
  font-family: var(--font-serif);
  font-size: 13.5px;
  color: var(--ink-soft);
}

.detail-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  margin-top: 12px;
  font-family: var(--font-mono);
  font-size: 8.5px;
  letter-spacing: 0.06em;
  color: var(--muted);
}

.abstract-block {
  margin: 22px 0 0;
  padding: 16px 18px;
  border-left: 2px solid var(--accent);
  background: rgba(166, 58, 43, 0.045);
}

.block-label {
  margin-bottom: 8px;
  font-family: var(--font-mono);
  font-size: 8.5px;
  letter-spacing: 0.16em;
  color: var(--accent);
}

.abstract-block p {
  margin: 0;
  font-family: var(--font-serif);
  font-size: 13.5px;
  line-height: 1.95;
  color: var(--ink-soft);
}

.abstract-block .keywords {
  margin-top: 10px;
  font-family: var(--font-sans);
  font-size: 10.5px;
  color: var(--muted);
}

.detail-tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin: 20px 0 4px;
}

.fav-btn {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 8px 14px;
  border: 1px solid var(--line-strong);
  background: transparent;
  color: var(--ink-soft);
  font-family: var(--font-serif);
  font-size: 12px;
  letter-spacing: 0.04em;
  transition:
    border-color 140ms ease,
    color 140ms ease,
    background-color 140ms ease;
}

.fav-btn span {
  color: #b4842b;
  font-size: 14px;
}

.fav-btn:hover:not(:disabled) {
  border-color: var(--accent);
  color: var(--accent);
}

.fav-btn.active {
  border-color: rgba(180, 132, 43, 0.55);
  background: rgba(180, 132, 43, 0.08);
  color: #7a5a1e;
}

.fav-btn:disabled {
  cursor: default;
  opacity: 0.6;
}

.detail-hint {
  font-size: 10.5px;
  color: var(--muted);
}

.paper-body {
  margin-top: 24px;
  padding-top: 20px;
  border-top: 1px solid var(--line);
}

.review-section {
  margin-top: 42px;
  padding-top: 22px;
  border-top: 3px double var(--line-strong);
}

.review-heading {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}

.review-heading h2 {
  margin: 0;
  font-family: var(--font-serif);
  font-size: 20px;
  font-weight: 600;
  letter-spacing: 0.04em;
}

.review-heading span {
  font-family: var(--font-mono);
  font-size: 8.5px;
  letter-spacing: 0.12em;
  color: var(--muted);
}

.review-note {
  margin: 7px 0 4px;
  font-size: 10.5px;
  line-height: 1.7;
  color: var(--muted);
}

.review-card {
  padding: 14px 0 15px;
  border-bottom: 1px solid var(--line);
}

.review-top {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
}

.verdict {
  padding: 2px 7px;
  border: 1px solid var(--line-strong);
  font-size: 9.5px;
  letter-spacing: 0.06em;
}

.verdict.accept {
  border-color: rgba(92, 107, 69, 0.5);
  background: rgba(92, 107, 69, 0.08);
  color: #4a5737;
}

.verdict.minor {
  border-color: rgba(111, 106, 42, 0.45);
  background: rgba(111, 106, 42, 0.08);
  color: #6f6a2a;
}

.verdict.major {
  border-color: rgba(166, 106, 43, 0.45);
  background: rgba(166, 106, 43, 0.08);
  color: #8a5a22;
}

.verdict.reject {
  border-color: rgba(158, 47, 36, 0.45);
  background: rgba(158, 47, 36, 0.07);
  color: var(--danger);
}

.verdict.confused {
  background: rgba(122, 114, 99, 0.08);
  color: var(--muted);
}

.review-stars {
  color: #b4842b;
  font-size: 11px;
  letter-spacing: 2px;
}

.reviewer {
  font-size: 10.5px;
  color: var(--ink-soft);
}

.review-time {
  margin-left: auto;
  font-family: var(--font-mono);
  font-size: 8.5px;
  color: var(--muted);
}

.review-card p {
  margin: 8px 0 0;
  font-family: var(--font-serif);
  font-size: 13px;
  line-height: 1.9;
  color: var(--ink-soft);
}

.review-empty {
  margin: 14px 0 0;
  font-size: 11px;
  line-height: 1.8;
  color: var(--muted);
}

.review-form-block {
  margin-top: 20px;
  padding: 17px 18px 18px;
  border: 1px solid var(--line-strong);
  background: rgba(251, 248, 241, 0.55);
}

.review-form-block h3 {
  margin: 0 0 13px;
  font-family: var(--font-serif);
  font-size: 15.5px;
  font-weight: 600;
}

.review-form-block h3 span {
  margin-left: 8px;
  font-family: var(--font-mono);
  font-size: 8px;
  letter-spacing: 0.14em;
  color: var(--muted);
}

.review-form-row {
  display: flex;
  flex-wrap: wrap;
  gap: 14px 26px;
  margin-bottom: 12px;
}

.review-select {
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-size: 10.5px;
  color: var(--muted);
}

.review-select select {
  min-width: 150px;
  padding: 7px 9px;
  border: 1px solid var(--line-strong);
  background: var(--surface);
  font-size: 12px;
  color: var(--ink);
}

.score-picker {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 10.5px;
  color: var(--muted);
}

.score-stars {
  display: flex;
  gap: 2px;
}

.score-stars button {
  padding: 0 1px;
  border: 0;
  background: none;
  color: var(--line-strong);
  font-size: 19px;
  line-height: 1.3;
}

.score-stars button.on {
  color: #b4842b;
}

.review-form-block textarea {
  width: 100%;
  padding: 9px 11px;
  border: 1px solid var(--line-strong);
  background: var(--surface);
  font-family: var(--font-serif);
  font-size: 13px;
  line-height: 1.8;
  color: var(--ink);
  resize: vertical;
}

.review-form-block textarea:focus {
  border-color: var(--accent);
  outline: none;
}

.submit-review {
  margin-top: 11px;
}

.review-gate {
  margin-top: 16px;
}

.salon-section {
  margin-top: 42px;
  padding-top: 22px;
  border-top: 3px double var(--line-strong);
}

.salon-heading {
  display: flex;
  align-items: baseline;
  gap: 10px;
}

.salon-heading h2 {
  margin: 0;
  font-family: var(--font-serif);
  font-size: 20px;
  font-weight: 600;
  letter-spacing: 0.04em;
}

.salon-heading > span {
  font-family: var(--font-mono);
  font-size: 8.5px;
  letter-spacing: 0.12em;
  color: var(--muted);
}

.salon-refresh {
  margin-left: auto;
  padding: 2px 0;
  border: 0;
  background: none;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 8.5px;
  letter-spacing: 0.08em;
  text-decoration: underline;
  text-underline-offset: 3px;
}

.salon-refresh:hover:not(:disabled) {
  color: var(--accent);
}

.salon-refresh:disabled {
  cursor: default;
  opacity: 0.45;
}

.salon-note {
  margin: 7px 0 0;
  font-size: 10.5px;
  line-height: 1.7;
  color: var(--muted);
}

.salon-list {
  margin-top: 8px;
}

.salon-message {
  display: flex;
  gap: 12px;
  padding: 15px 0;
  border-bottom: 1px solid var(--line);
}

.salon-bubble {
  flex: 1;
  min-width: 0;
}

.salon-message.ai .salon-bubble {
  padding: 10px 13px;
  border-left: 2px solid var(--accent);
  background: rgba(166, 58, 43, 0.035);
}

.salon-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 9px;
}

.salon-meta strong {
  font-family: var(--font-serif);
  font-size: 12.5px;
  font-weight: 600;
  color: var(--ink);
}

.salon-affiliation {
  font-size: 9.5px;
  color: var(--muted);
}

.ai-badge {
  padding: 1px 5px;
  border: 1px solid rgba(166, 58, 43, 0.35);
  background: rgba(166, 58, 43, 0.07);
  color: var(--accent);
  font-family: var(--font-mono);
  font-size: 7.5px;
  letter-spacing: 0.06em;
}

.member-badge {
  padding: 1px 5px;
  border: 1px solid rgba(180, 132, 43, 0.4);
  background: rgba(180, 132, 43, 0.08);
  color: #7a5a1e;
  font-size: 8px;
  letter-spacing: 0.04em;
}

.salon-time {
  margin-left: auto;
  font-family: var(--font-mono);
  font-size: 8px;
  color: var(--muted);
}

.salon-content {
  margin: 7px 0 0;
  overflow-wrap: break-word;
  font-family: var(--font-serif);
  font-size: 13.5px;
  line-height: 1.9;
  color: var(--ink-soft);
  white-space: pre-wrap;
}

.salon-caret {
  display: inline-block;
  width: 6px;
  height: 1em;
  margin-left: 3px;
  vertical-align: -0.12em;
  background: var(--accent);
  animation: salon-blink 1.05s steps(1) infinite;
}

@keyframes salon-blink {
  0%,
  49% {
    opacity: 1;
  }
  50%,
  100% {
    opacity: 0;
  }
}

.salon-hint {
  padding: 24px 0;
  border-bottom: 1px solid var(--line);
  font-size: 11.5px;
  color: var(--muted);
}

.salon-empty {
  margin: 0;
  padding: 20px 0;
  border-bottom: 1px solid var(--line);
  font-family: var(--font-serif);
  font-size: 12.5px;
  line-height: 1.8;
  color: var(--muted);
}

.salon-error {
  margin: 12px 0 0;
  padding: 8px 10px;
  border-left: 2px solid var(--danger);
  background: rgba(158, 47, 36, 0.06);
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--danger);
}

.salon-composer {
  margin-top: 16px;
  padding: 14px 16px;
  border: 1px solid var(--line-strong);
  background: rgba(251, 248, 241, 0.5);
}

.salon-composer textarea {
  width: 100%;
  padding: 9px 11px;
  border: 1px solid var(--line-strong);
  background: var(--surface);
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 13px;
  line-height: 1.8;
  resize: vertical;
}

.salon-composer textarea:focus {
  border-color: var(--accent);
  outline: none;
}

.salon-send-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: 9px;
}

.salon-send-row > span {
  font-family: var(--font-mono);
  font-size: 8.5px;
  letter-spacing: 0.03em;
  color: var(--muted);
}

.salon-gate {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  font-size: 11.5px;
  line-height: 1.7;
  color: var(--muted);
}

.stars-footer {
  padding: 26px 20px 34px;
  border-top: 1px solid var(--line);
  font-family: var(--font-mono);
  font-size: 8.5px;
  letter-spacing: 0.12em;
  color: var(--muted);
  text-align: center;
}

@media (max-width: 760px) {
  .stars-topbar {
    gap: 10px;
    padding: 10px 14px;
  }

  .stars-brandline {
    padding-left: 10px;
  }

  .stars-sub {
    display: none;
  }

  .account-meta {
    display: none;
  }

  .stars-main {
    padding: 24px 16px 42px;
  }

  .masthead h1 {
    font-size: clamp(34px, 10vw, 46px);
    letter-spacing: 0.06em;
  }

  .masthead-stats {
    grid-template-columns: repeat(2, 1fr);
    gap: 16px 0;
  }

  .stat:nth-child(odd) {
    border-left: 0;
  }

  .directory-head {
    flex-wrap: wrap;
    align-items: center;
  }

  .filter-bar {
    flex-wrap: wrap;
  }

  .search-input {
    flex-basis: 100%;
  }

  .field-select {
    flex: 1;
    width: auto;
  }

  .paper-time {
    margin-left: 0;
  }

  .paper-enter {
    margin-left: auto;
  }

  .paper-card h2 {
    font-size: 19px;
  }

  .detail-head h1 {
    font-size: 25px;
  }

  .review-time {
    margin-left: 0;
  }

  .salon-message {
    gap: 10px;
  }

  .salon-time {
    margin-left: 0;
  }
}

@media (max-width: 640px) {
  .stars-brandtext {
    display: none;
  }

  .stars-brandline {
    padding-left: 10px;
  }

  .stars-account {
    gap: 8px;
  }

  .account-name {
    display: none;
  }
}

@media (prefers-reduced-motion: reduce) {
  .paper-card,
  .small-primary,
  .fav-btn {
    transition: none;
  }

  .salon-caret {
    animation: none;
  }
}
</style>