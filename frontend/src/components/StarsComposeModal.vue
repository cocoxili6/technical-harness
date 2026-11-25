<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { createStarsPaper } from "../lib/starsApi";
import type { StarsPaperDetail } from "../types";

const props = defineProps<{
  fields: string[];
}>();

const emit = defineEmits<{
  (e: "close"): void;
  (e: "created", paper: StarsPaperDetail): void;
}>();

const title = ref("");
const field = ref(props.fields[0] ?? "交叉学科");
const abstract = ref("");
const keywords = ref("");
const content = ref("");
const busy = ref(false);
const error = ref("");

async function submit(): Promise<void> {
  if (busy.value) return;
  error.value = "";
  const trimmedTitle = title.value.trim();
  const trimmedAbstract = abstract.value.trim();
  const trimmedContent = content.value.trim();
  if (trimmedTitle.length < 2) {
    error.value = "标题至少 2 个字。本刊不接受无题投稿。";
    return;
  }
  if (!field.value) {
    error.value = "请选择一个栏目。";
    return;
  }
  if (trimmedAbstract.length < 10) {
    error.value = "摘要至少 10 个字，否则审稿人无法一本正经地评审。";
    return;
  }
  if (trimmedContent.length < 20) {
    error.value = "正文至少 20 个字。短诗请投其他刊物。";
    return;
  }

  busy.value = true;
  try {
    const paper = await createStarsPaper({
      title: trimmedTitle,
      field: field.value,
      abstract: trimmedAbstract,
      keywords: keywords.value.trim(),
      content: trimmedContent,
    });
    emit("created", paper);
    emit("close");
  } catch (err) {
    error.value = err instanceof Error ? err.message : "投稿失败，请重试。";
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
    <div class="stars-modal" role="dialog" aria-modal="true" aria-label="投稿">
      <header class="modal-head">
        <div>
          <div class="modal-kicker">MANUSCRIPT SUBMISSION</div>
          <h2>提交新论文</h2>
          <p class="modal-sub">格式必须正经，内容不做任何要求。</p>
        </div>
        <button class="icon-btn" type="button" aria-label="关闭" @click="emit('close')">
          ×
        </button>
      </header>

      <form class="modal-form" @submit.prevent="submit">
        <label>
          <span>标题 <em>TITLE</em></span>
          <input
            v-model="title"
            maxlength="120"
            placeholder="例如：对母亲都是女性议题的探讨"
            required
          />
        </label>

        <div class="form-row">
          <label>
            <span>栏目 <em>COLUMN</em></span>
            <select v-model="field" required>
              <option v-for="item in fields" :key="item" :value="item">{{ item }}</option>
            </select>
          </label>
          <label>
            <span>关键词 <em>KEYWORDS</em></span>
            <input v-model="keywords" maxlength="120" placeholder="用分号隔开，例如：母亲；女性" />
          </label>
        </div>

        <label>
          <span>摘要 <em>ABSTRACT</em></span>
          <textarea
            v-model="abstract"
            rows="4"
            maxlength="1200"
            placeholder="用一段不带感情的话，概述一个不太需要研究的问题。"
            required
          ></textarea>
        </label>

        <label>
          <span>正文 <em>MANUSCRIPT</em></span>
          <textarea
            v-model="content"
            class="body-input"
            rows="12"
            maxlength="20000"
            placeholder="支持 Markdown：# 小标题、- 列表、**加粗**。参考文献请随意但格式要像。"
            required
          ></textarea>
        </label>

        <p v-if="error" class="modal-error">{{ error }}</p>

        <div class="modal-actions">
          <p class="modal-note">投稿即视为同意本刊对内容不作任何学术性担保。</p>
          <div class="buttons">
            <button class="text-btn" type="button" @click="emit('close')">取消</button>
            <button class="primary" type="submit" :disabled="busy">
              {{ busy ? "提交中…" : "提交投稿" }}
            </button>
          </div>
        </div>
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
  background: rgba(32, 30, 26, 0.4);
  backdrop-filter: blur(3px);
}

.stars-modal {
  width: min(720px, 100%);
  max-height: 92vh;
  padding: 24px 26px 20px;
  overflow-y: auto;
  border: 1px solid var(--line-strong);
  background: var(--surface);
  box-shadow: 0 40px 100px -46px rgba(32, 30, 26, 0.72);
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
  font-size: 22px;
  font-weight: 600;
  letter-spacing: 0.04em;
}

.modal-sub {
  margin: 5px 0 0;
  font-size: 11px;
  color: var(--muted);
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

.modal-form {
  display: flex;
  flex-direction: column;
  gap: 13px;
  margin-top: 16px;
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

.form-row {
  display: grid;
  grid-template-columns: 180px 1fr;
  gap: 12px;
}

.modal-form input,
.modal-form select,
.modal-form textarea {
  width: 100%;
  padding: 9px 11px;
  border: 1px solid var(--line-strong);
  background: rgba(251, 248, 241, 0.6);
  color: var(--ink);
  font-family: var(--font-sans);
  font-size: 13px;
  line-height: 1.7;
  resize: vertical;
}

.modal-form .body-input {
  font-family: var(--font-serif);
  font-size: 14px;
}

.modal-form input:focus,
.modal-form select:focus,
.modal-form textarea:focus {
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

.modal-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-top: 6px;
  border-top: 1px solid var(--line);
}

.modal-note {
  margin: 0;
  font-size: 10.5px;
  color: var(--muted);
}

.buttons {
  display: flex;
  align-items: center;
  gap: 14px;
}

.text-btn {
  padding: 0;
  border: 0;
  background: none;
  color: var(--muted);
  font-size: 12.5px;
  text-decoration: underline;
  text-underline-offset: 3px;
}

.text-btn:hover {
  color: var(--accent);
}

.primary {
  padding: 9px 18px;
  border: 1px solid var(--accent);
  background: var(--accent);
  color: #fbf8f1;
  font-family: var(--font-serif);
  font-size: 13px;
  letter-spacing: 0.1em;
}

.primary:hover:not(:disabled) {
  background: var(--accent-deep);
}

.primary:disabled {
  cursor: default;
  opacity: 0.6;
}

@media (max-width: 640px) {
  .stars-mask {
    padding: 12px;
  }

  .stars-modal {
    padding: 20px 18px 16px;
  }

  .form-row {
    grid-template-columns: 1fr;
  }
}
</style>