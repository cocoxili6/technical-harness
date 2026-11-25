<script setup lang="ts">
import { computed } from "vue";
import { relativeTime } from "../lib/format";
import type { MemoryItem } from "../types";

const props = defineProps<{
  items: MemoryItem[];
  busyId: string;
}>();

const emit = defineEmits<{
  (e: "review", id: string): void;
  (e: "delete", id: string): void;
  (e: "edit", id: string): void;
  (e: "pin", item: MemoryItem): void;
}>();

const KIND_LABELS: Record<string, string> = {
  interest: "兴趣",
  background: "背景",
  goal: "目标",
  preference: "偏好",
  progress: "进展",
  fact: "事实",
};

const activeItems = computed(() => props.items.filter((item) => !item.forgotten));
const forgottenItems = computed(() => props.items.filter((item) => item.forgotten));

function percent(item: MemoryItem): number {
  return Math.max(0, Math.min(100, Math.round(item.retention * 100)));
}

function tone(item: MemoryItem): string {
  const value = percent(item);
  if (value >= 60) return "strong";
  if (value >= 30) return "medium";
  return "weak";
}
</script>

<template>
  <div>
    <section class="group">
      <h3>活跃记忆 <span>{{ activeItems.length }}</span></h3>
      <p v-if="!activeItems.length" class="empty">
        还没有长期记忆。对话几轮后，关于你的兴趣、背景和进展会记录在这里；也可以在上方手动添加。
      </p>
      <article v-for="item in activeItems" :key="item.id" class="memory-item">
        <div class="item-top">
          <span class="kind">
            {{ KIND_LABELS[item.kind] ?? item.kind }}
            <span v-if="item.pinned" class="pin-badge">置顶</span>
          </span>
          <span class="score" :class="tone(item)">{{ percent(item) }}%</span>
        </div>
        <p class="item-text">{{ item.text }}</p>
        <div class="bar"><span class="fill" :class="tone(item)" :style="{ width: `${percent(item)}%` }"></span></div>
        <p class="item-meta">
          重要度 {{ item.importance }}/5 · 稳定度 {{ item.stability_days }} 天 · 回想
          {{ item.recall_count }} 次 · 上次 {{ relativeTime(item.last_recalled_at) }}
        </p>
        <div class="item-actions">
          <button type="button" :disabled="busyId === item.id" @click="emit('edit', item.id)">
            编辑
          </button>
          <button type="button" :disabled="busyId === item.id" @click="emit('pin', item)">
            {{ item.pinned ? "取消置顶" : "置顶" }}
          </button>
          <button type="button" :disabled="busyId === item.id" @click="emit('review', item.id)">
            复习
          </button>
          <button
            type="button"
            class="danger"
            :disabled="busyId === item.id"
            @click="emit('delete', item.id)"
          >
            删除
          </button>
        </div>
      </article>
    </section>

    <section v-if="forgottenItems.length" class="group">
      <h3>已淡忘 <span>{{ forgottenItems.length }}</span></h3>
      <article
        v-for="item in forgottenItems"
        :key="item.id"
        class="memory-item forgotten"
      >
        <div class="item-top">
          <span class="kind">{{ KIND_LABELS[item.kind] ?? item.kind }}</span>
          <span class="score weak">{{ percent(item) }}%</span>
        </div>
        <p class="item-text">{{ item.text }}</p>
        <div class="bar"><span class="fill weak" :style="{ width: `${percent(item)}%` }"></span></div>
        <p class="item-meta">稳定度 {{ item.stability_days }} 天 · 回想 {{ item.recall_count }} 次</p>
        <div class="item-actions">
          <button type="button" :disabled="busyId === item.id" @click="emit('edit', item.id)">
            编辑
          </button>
          <button type="button" :disabled="busyId === item.id" @click="emit('review', item.id)">
            恢复并复习
          </button>
          <button
            type="button"
            class="danger"
            :disabled="busyId === item.id"
            @click="emit('delete', item.id)"
          >
            删除
          </button>
        </div>
      </article>
      <p class="forgotten-note">淡忘的记忆不参与回答；恢复后强度回到 100%。</p>
    </section>
  </div>
</template>

<style scoped>
.group {
  margin-top: 22px;
}

.group h3 {
  margin: 0 0 10px;
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 500;
  letter-spacing: 0.14em;
  color: var(--accent);
}

.group h3 span {
  color: var(--muted);
}

.empty {
  margin: 0;
  font-size: 12px;
  line-height: 1.8;
  color: var(--muted);
}

.memory-item {
  padding: 12px 13px 13px;
  border: 1px solid var(--line);
  background: rgba(251, 248, 241, 0.55);
}

.memory-item + .memory-item {
  margin-top: 8px;
}

.memory-item.forgotten {
  opacity: 0.72;
}

.item-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.kind {
  padding: 0 7px;
  border: 1px solid var(--line);
  font-family: var(--font-mono);
  font-size: 10px;
  line-height: 1.8;
  color: var(--ink-soft);
}

.pin-badge {
  margin-left: 6px;
  color: var(--accent);
}

.score {
  font-family: var(--font-mono);
  font-size: 11px;
}

.score.strong {
  color: var(--ok);
}

.score.medium {
  color: #b4842b;
}

.score.weak {
  color: var(--danger);
}

.item-text {
  margin: 8px 0 0;
  font-size: 13px;
  line-height: 1.7;
  color: var(--ink);
}

.bar {
  height: 3px;
  margin-top: 9px;
  background: var(--paper-deep);
  overflow: hidden;
}

.fill {
  display: block;
  height: 100%;
  transition: width 240ms ease;
}

.fill.strong {
  background: var(--ok);
}

.fill.medium {
  background: #b4842b;
}

.fill.weak {
  background: var(--danger);
}

.item-meta {
  margin: 8px 0 0;
  font-family: var(--font-mono);
  font-size: 10px;
  line-height: 1.7;
  color: var(--muted);
}

.item-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}

.item-actions button {
  padding: 2px 10px;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--ink-soft);
  font-size: 11.5px;
  cursor: pointer;
}

.item-actions button:hover:not(:disabled) {
  border-color: var(--accent);
  color: var(--accent-deep);
}

.item-actions button.danger:hover:not(:disabled) {
  border-color: var(--danger);
  color: var(--danger);
}

.item-actions button:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.forgotten-note {
  margin: 8px 0 0;
  font-size: 10.5px;
  color: var(--muted);
}

@media (prefers-reduced-motion: reduce) {
  .fill {
    transition: none;
  }
}
</style>