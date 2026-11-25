<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { loginScholar, registerScholar } from "../lib/starsApi";
import type { StarsUser, StarsUserStats } from "../types";

const props = defineProps<{
  mode: "login" | "register";
}>();

const emit = defineEmits<{
  (e: "close"): void;
  (e: "authed", payload: { user: StarsUser; stats: StarsUserStats }): void;
}>();

const mode = ref<"login" | "register">(props.mode);
const username = ref("");
const password = ref("");
const nickname = ref("");
const affiliation = ref("");
const busy = ref(false);
const error = ref("");

function switchMode(next: "login" | "register"): void {
  mode.value = next;
  error.value = "";
}

async function submit(): Promise<void> {
  if (busy.value) return;
  error.value = "";
  busy.value = true;
  try {
    const payload =
      mode.value === "login"
        ? await loginScholar({
            username: username.value.trim(),
            password: password.value,
          })
        : await registerScholar({
            username: username.value.trim(),
            password: password.value,
            nickname: nickname.value.trim(),
            affiliation: affiliation.value.trim(),
          });
    emit("authed", { user: payload.user, stats: payload.stats });
    emit("close");
  } catch (err) {
    error.value = err instanceof Error ? err.message : "提交失败，请重试。";
  } finally {
    busy.value = false;
  }
}

function onKey(event: KeyboardEvent): void {
  if (event.key === "Escape") emit("close");
}

onMounted(() => window.addEventListener("keydown", onKey));
onBeforeUnmount(() => window.removeEventListener("keydown", onKey));
</script>

<template>
  <div class="stars-mask" @click.self="emit('close')">
    <div class="stars-modal" role="dialog" aria-modal="true" aria-label="学者入口">
      <header class="modal-head">
        <div>
          <div class="modal-kicker">SCHOLAR ACCESS</div>
          <h2>{{ mode === "login" ? "登录科研门户" : "申请学者档案" }}</h2>
        </div>
        <button class="icon-btn" type="button" aria-label="关闭" @click="emit('close')">
          ×
        </button>
      </header>

      <div class="mode-tabs">
        <button
          type="button"
          :class="{ active: mode === 'login' }"
          @click="switchMode('login')"
        >
          登录
        </button>
        <button
          type="button"
          :class="{ active: mode === 'register' }"
          @click="switchMode('register')"
        >
          注册
        </button>
      </div>

      <form class="modal-form" @submit.prevent="submit">
        <label>
          <span>账号 <em>USERNAME</em></span>
          <input
            v-model="username"
            autocomplete="username"
            maxlength="20"
            placeholder="3-20 位字母、数字或下划线"
            required
          />
        </label>
        <label>
          <span>密码 <em>PASSWORD</em></span>
          <input
            v-model="password"
            type="password"
            :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
            maxlength="64"
            placeholder="至少 6 位"
            required
          />
        </label>

        <template v-if="mode === 'register'">
          <label>
            <span>署名 <em>DISPLAY NAME</em></span>
            <input v-model="nickname" maxlength="20" placeholder="将出现在论文作者栏" required />
          </label>
          <label>
            <span>单位 <em>AFFILIATION</em></span>
            <input
              v-model="affiliation"
              maxlength="40"
              placeholder="例如：家里蹲大学 睡眠科学与工程学院"
            />
          </label>
        </template>

        <p v-if="error" class="modal-error">{{ error }}</p>

        <button class="primary" type="submit" :disabled="busy">
          {{ busy ? "提交中…" : mode === "login" ? "登录" : "注册并登录" }}
        </button>
        <p class="modal-note">本刊实行单盲评审：审稿人知道你是谁，作者也大概猜得到。</p>
      </form>
    </div>
  </div>
</template>

<style scoped>
.stars-mask {
  position: fixed;
  inset: 0;
  z-index: 90;
  display: grid;
  place-items: center;
  padding: 24px;
  background: rgba(32, 30, 26, 0.38);
  backdrop-filter: blur(3px);
}

.stars-modal {
  width: min(430px, 100%);
  max-height: 90vh;
  padding: 24px 26px 22px;
  overflow-y: auto;
  border: 1px solid var(--line-strong);
  background: var(--surface);
  box-shadow: 0 34px 90px -46px rgba(32, 30, 26, 0.7);
}

.modal-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--line);
}

.modal-kicker {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: 0.18em;
  color: var(--muted);
}

.modal-head h2 {
  margin: 5px 0 0;
  font-family: var(--font-serif);
  font-size: 21px;
  font-weight: 600;
  letter-spacing: 0.03em;
}

.icon-btn {
  flex: 0 0 auto;
  width: 28px;
  height: 28px;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--muted);
  font-size: 17px;
  line-height: 1;
}

.icon-btn:hover {
  border-color: var(--accent);
  color: var(--accent);
}

.mode-tabs {
  display: flex;
  gap: 0;
  margin: 16px 0 14px;
  border: 1px solid var(--line);
}

.mode-tabs button {
  flex: 1;
  padding: 8px 0;
  border: 0;
  background: transparent;
  color: var(--muted);
  font-family: var(--font-serif);
  font-size: 13px;
  letter-spacing: 0.08em;
}

.mode-tabs button + button {
  border-left: 1px solid var(--line);
}

.mode-tabs button.active {
  background: rgba(166, 58, 43, 0.07);
  color: var(--accent);
}

.modal-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.modal-form label {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.modal-form label > span {
  font-size: 11px;
  color: var(--ink-soft);
}

.modal-form em {
  margin-left: 4px;
  font-family: var(--font-mono);
  font-size: 8.5px;
  font-style: normal;
  letter-spacing: 0.1em;
  color: var(--muted);
}

.modal-form input {
  width: 100%;
  padding: 9px 11px;
  border: 1px solid var(--line-strong);
  background: rgba(251, 248, 241, 0.6);
  font-size: 13px;
  color: var(--ink);
}

.modal-form input:focus {
  border-color: var(--accent);
  outline: none;
}

.modal-error {
  margin: 0;
  padding: 8px 10px;
  border-left: 2px solid var(--danger);
  background: rgba(158, 47, 36, 0.06);
  font-size: 12px;
  line-height: 1.6;
  color: var(--danger);
}

.primary {
  padding: 10px 14px;
  border: 1px solid var(--accent);
  background: var(--accent);
  color: #fbf8f1;
  font-family: var(--font-serif);
  font-size: 13.5px;
  letter-spacing: 0.12em;
  transition: background-color 150ms ease;
}

.primary:hover:not(:disabled) {
  background: var(--accent-deep);
}

.primary:disabled {
  cursor: default;
  opacity: 0.6;
}

.modal-note {
  margin: 0;
  font-size: 10.5px;
  line-height: 1.7;
  color: var(--muted);
}
</style>