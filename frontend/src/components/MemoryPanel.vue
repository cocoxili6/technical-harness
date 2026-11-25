<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import {
  addMemory,
  attachMemoryTopic,
  createMemoryLink,
  createMemoryTopic,
  deleteMemory,
  deleteMemoryLink,
  deleteMemoryTopic,
  listMemories,
  mergeMemory,
  mergeMemoryTopic,
  rebuildMemoryGraph,
  renameMemoryTopic,
  reviewMemory,
  updateMemory,
} from "../lib/api";
import MemoryEditor from "./MemoryEditor.vue";
import MemoryGraph2D from "./MemoryGraph2D.vue";
import MemoryGraph3D from "./MemoryGraph3D.vue";
import MemoryList from "./MemoryList.vue";
import type {
  MemoryItem,
  MemoryLinkType,
  MemorySnapshot,
  MemoryStats,
  MemoryTopic,
} from "../types";

const props = defineProps<{
  llmConfigured: boolean;
}>();

const emit = defineEmits<{
  (e: "close"): void;
  (e: "changed", stats: MemoryStats): void;
}>();

type Tab = "list" | "graph" | "space";
type Selection = { type: "memory" | "topic"; id: string };

const tab = ref<Tab>("list");
const snapshot = ref<MemorySnapshot | null>(null);
const loading = ref(true);
const error = ref("");
const notice = ref("");
const busy = ref(false);
const busyId = ref("");
const draft = ref("");
const adding = ref(false);
const selected = ref<Selection | null>(null);
const topicFormOpen = ref(false);
const topicDraft = ref("");
const rebuilding = ref(false);

const items = computed(() => snapshot.value?.items ?? []);
const topics = computed(() => snapshot.value?.topics ?? []);
const links = computed(() => snapshot.value?.links ?? []);
const stats = computed(() => snapshot.value?.stats ?? null);

const selectedMemory = computed<MemoryItem | null>(() => {
  if (selected.value?.type !== "memory") return null;
  return items.value.find((item) => item.id === selected.value!.id) ?? null;
});

const selectedTopic = computed<MemoryTopic | null>(() => {
  if (selected.value?.type !== "topic") return null;
  return topics.value.find((topic) => topic.id === selected.value!.id) ?? null;
});

const selectedId = computed(() => selected.value?.id ?? null);

function apply(data: MemorySnapshot): void {
  snapshot.value = data;
  emit("changed", data.stats);
}

function messageFrom(caught: unknown, fallback: string): string {
  return caught instanceof Error && caught.message ? caught.message : fallback;
}

async function run(
  task: () => Promise<MemorySnapshot>,
  id = "",
  fallback = "操作失败，请重试。",
): Promise<boolean> {
  busy.value = true;
  busyId.value = id;
  error.value = "";
  notice.value = "";
  try {
    apply(await task());
    return true;
  } catch (caught) {
    error.value = messageFrom(caught, fallback);
    return false;
  } finally {
    busy.value = false;
    busyId.value = "";
  }
}

async function load(): Promise<void> {
  loading.value = true;
  error.value = "";
  try {
    apply(await listMemories());
  } catch (caught) {
    error.value = messageFrom(caught, "记忆加载失败，请重试。");
  } finally {
    loading.value = false;
  }
}

async function submitAdd(): Promise<void> {
  const text = draft.value.trim();
  if (!text || adding.value) return;
  adding.value = true;
  error.value = "";
  notice.value = "";
  try {
    apply(await addMemory(text));
    draft.value = "";
  } catch (caught) {
    error.value = messageFrom(caught, "保存失败，请重试。");
  } finally {
    adding.value = false;
  }
}

function review(memoryId: string): void {
  void run(() => reviewMemory(memoryId), memoryId, "复习失败，请重试。");
}

async function removeItem(memoryId: string): Promise<void> {
  if (await run(() => deleteMemory(memoryId), memoryId, "删除失败，请重试。")) {
    if (selected.value?.id === memoryId) selected.value = null;
    notice.value = "已删除，并防止自动抽取再写回。";
  }
}

function togglePin(item: MemoryItem): void {
  void run(
    () => updateMemory(item.id, { pinned: !item.pinned }),
    item.id,
    "置顶失败，请重试。",
  );
}

function openMemory(memoryId: string): void {
  selected.value = { type: "memory", id: memoryId };
}

function onGraphSelect(nodeId: string): void {
  if (items.value.some((item) => item.id === nodeId)) {
    selected.value = { type: "memory", id: nodeId };
  } else if (topics.value.some((topic) => topic.id === nodeId)) {
    selected.value = { type: "topic", id: nodeId };
  }
}

async function saveMemory(
  memoryId: string,
  patch: { text: string; kind: string; importance: number; pinned: boolean },
): Promise<void> {
  if (
    await run(
      () => updateMemory(memoryId, patch),
      memoryId,
      "保存失败，请重试。",
    )
  ) {
    notice.value = "修改已保存。";
  }
}

async function mergeSelectedMemory(sourceId: string, targetId: string): Promise<void> {
  if (
    await run(
      () => mergeMemory(sourceId, targetId),
      sourceId,
      "合并失败，请重试。",
    )
  ) {
    selected.value = { type: "memory", id: targetId };
    notice.value = "已合并，关系和主题已转到目标条目。";
  }
}

async function deleteSelectedMemory(memoryId: string): Promise<void> {
  if (await run(() => deleteMemory(memoryId), memoryId, "删除失败，请重试。")) {
    selected.value = null;
    notice.value = "已删除，并防止自动抽取再写回。";
  }
}

async function addTopicToMemory(memoryId: string, name: string): Promise<void> {
  await run(
    () => attachMemoryTopic(memoryId, name),
    memoryId,
    "添加主题失败，请重试。",
  );
}

async function removeRelation(linkId: string): Promise<void> {
  await run(() => deleteMemoryLink(linkId), "", "删除关系失败，请重试。");
}

async function renameTopic(topicId: string, name: string): Promise<void> {
  if (
    await run(
      () => renameMemoryTopic(topicId, name),
      topicId,
      "重命名失败，请重试。",
    )
  ) {
    notice.value = "主题已重命名，旧名保留为别名。";
  }
}

async function deleteSelectedTopic(topicId: string): Promise<void> {
  if (await run(() => deleteMemoryTopic(topicId), topicId, "删除主题失败，请重试。")) {
    selected.value = null;
    notice.value = "主题已删除。";
  }
}

async function mergeSelectedTopic(sourceId: string, targetId: string): Promise<void> {
  if (
    await run(
      () => mergeMemoryTopic(sourceId, targetId),
      sourceId,
      "合并主题失败，请重试。",
    )
  ) {
    selected.value = { type: "topic", id: targetId };
    notice.value = "主题已合并。";
  }
}

async function connectNodes(payload: {
  source: string;
  target: string;
  type: MemoryLinkType;
}): Promise<void> {
  if (
    await run(
      () => createMemoryLink(payload.source, payload.target, payload.type),
      "",
      "建立关系失败，请重试。",
    )
  ) {
    notice.value = "关系已建立。";
  }
}

async function submitTopic(): Promise<void> {
  const name = topicDraft.value.trim();
  if (!name || busy.value) return;
  if (await run(() => createMemoryTopic(name), "", "创建主题失败，请重试。")) {
    topicDraft.value = "";
    topicFormOpen.value = false;
    notice.value = "主题已创建，可把记忆拖到主题附近或手动连线。";
  }
}

async function rebuild(): Promise<void> {
  if (!props.llmConfigured || rebuilding.value) return;
  rebuilding.value = true;
  error.value = "";
  notice.value = "";
  try {
    const result = await rebuildMemoryGraph();
    apply(result.snapshot);
    notice.value = result.tagged
      ? `已整理 ${result.tagged} 条记忆的主题。`
      : "没有需要整理的记忆（或模型未返回结果）。";
  } catch (caught) {
    error.value = messageFrom(caught, "整理失败，请检查模型配置。");
  } finally {
    rebuilding.value = false;
  }
}

function switchTab(next: Tab): void {
  tab.value = next;
}

onMounted(load);
</script>

<template>
  <div class="panel-mask" @click.self="emit('close')">
    <aside
      class="panel"
      :class="{ wide: tab !== 'list' }"
      role="dialog"
      aria-modal="true"
      aria-labelledby="memory-title"
    >
      <header class="panel-head">
        <div>
          <h2 id="memory-title">长期记忆</h2>
          <p class="panel-sub">跨会话记住你，按遗忘曲线衰减；主题与关系可编辑。</p>
        </div>
        <button type="button" class="close-btn" aria-label="关闭" @click="emit('close')">
          <svg viewBox="0 0 16 16" fill="none" aria-hidden="true">
            <path
              d="M4 4l8 8M12 4 4 12"
              stroke="currentColor"
              stroke-width="1.4"
              stroke-linecap="round"
            />
          </svg>
        </button>
      </header>

      <div v-if="stats" class="stats">
        <span>活跃 <strong>{{ stats.active }}</strong></span>
        <span>已淡忘 <strong>{{ stats.forgotten }}</strong></span>
        <span>平均强度 <strong>{{ Math.round(stats.avg_retention * 100) }}%</strong></span>
        <span>置顶 <strong>{{ stats.pinned ?? 0 }}</strong></span>
        <span>主题 <strong>{{ stats.topics ?? 0 }}</strong></span>
        <span>连线 <strong>{{ stats.links ?? 0 }}</strong></span>
      </div>

      <div class="tabs" role="tablist" aria-label="记忆视图">
        <button
          type="button"
          role="tab"
          :aria-selected="tab === 'list'"
          :class="{ active: tab === 'list' }"
          @click="switchTab('list')"
        >
          列表
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="tab === 'graph'"
          :class="{ active: tab === 'graph' }"
          @click="switchTab('graph')"
        >
          图谱
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="tab === 'space'"
          :class="{ active: tab === 'space' }"
          @click="switchTab('space')"
        >
          3D 漫游
        </button>
      </div>

      <p v-if="tab === 'list'" class="curve-note">
        强度 R = e<sup>−t/S</sup>：每条记忆有稳定度 S（天），t 天没被用到就衰减。对话命中、图中点开或「复习」都会强化。注入分三层：置顶常驻、背景/学习偏好常驻、兴趣/目标/进展/事实按问题与主题关系检索。删除会留下墓碑，自动抽取不会再把相同内容写回。
      </p>

      <p v-if="notice" class="panel-status ok">{{ notice }}</p>
      <p v-if="loading" class="panel-status">正在读取记忆…</p>
      <p v-else-if="error && !snapshot" class="panel-status error">
        {{ error }}
        <button type="button" class="retry" @click="load">重试</button>
      </p>

      <div v-else-if="snapshot" class="panel-body" :class="{ 'graph-body': tab !== 'list' }">
        <template v-if="tab === 'list'">
          <form class="add-form" @submit.prevent="submitAdd">
            <input
              v-model="draft"
              type="text"
              maxlength="300"
              placeholder="手动记一条，例如：我在做多智能体强化学习"
              aria-label="新增记忆"
            />
            <button type="submit" :disabled="!draft.trim() || adding">
              {{ adding ? "保存中" : "记住" }}
            </button>
          </form>

          <p v-if="error" class="panel-status error inline">{{ error }}</p>

          <MemoryList
            :items="snapshot.items"
            :busy-id="busyId"
            @review="review"
            @delete="removeItem"
            @edit="openMemory"
            @pin="togglePin"
          />

          <p class="panel-foot">
            记忆保存在本机 <code>backend/data/memories.json</code>；「图谱」里可以给记忆挂主题、连关系、合并重复条目。自动抽取需要配置 DeepSeek Key；未配置时可手动维护。
          </p>
        </template>

        <template v-else-if="tab === 'graph'">
          <div class="graph-tools">
            <button type="button" @click="topicFormOpen = !topicFormOpen">
              ＋ 主题
            </button>
            <button
              type="button"
              :disabled="!llmConfigured || rebuilding"
              :title="llmConfigured ? '为未标注的记忆自动补主题' : '需要配置 DEEPSEEK_API_KEY'"
              @click="rebuild"
            >
              {{ rebuilding ? "整理中…" : "整理主题" }}
            </button>
            <span class="tool-note">
              {{
                llmConfigured
                  ? "自动整理只处理还没有主题的记忆。"
                  : "配置 DeepSeek Key 后可自动整理主题；现在可手动建主题、连线。"
              }}
            </span>
          </div>

          <form v-if="topicFormOpen" class="topic-form" @submit.prevent="submitTopic">
            <input
              v-model="topicDraft"
              type="text"
              maxlength="40"
              placeholder="新主题名，例如：联邦学习隐私保护"
            />
            <button type="submit" :disabled="busy || !topicDraft.trim()">创建</button>
          </form>

          <p v-if="error" class="panel-status error inline">{{ error }}</p>

          <MemoryGraph2D
            :snapshot="snapshot"
            :selected-id="selectedId"
            @select="onGraphSelect"
            @connect="connectNodes"
          />
        </template>

        <template v-else>
          <p v-if="error" class="panel-status error inline">{{ error }}</p>
          <MemoryGraph3D
            :snapshot="snapshot"
            :selected-id="selectedId"
            @select="onGraphSelect"
          />
        </template>
      </div>

      <MemoryEditor
        v-if="snapshot && (selectedMemory || selectedTopic)"
        :memory="selectedMemory"
        :topic="selectedTopic"
        :items="snapshot.items"
        :topics="snapshot.topics"
        :links="snapshot.links"
        :busy="busy"
        @close="selected = null"
        @save-memory="saveMemory"
        @review="review"
        @delete-memory="deleteSelectedMemory"
        @merge-memory="mergeSelectedMemory"
        @add-topic="addTopicToMemory"
        @rename-topic="renameTopic"
        @delete-topic="deleteSelectedTopic"
        @merge-topic="mergeSelectedTopic"
        @remove-link="removeRelation"
      />
    </aside>
  </div>
</template>

<style scoped>
.panel-mask {
  position: fixed;
  inset: 0;
  z-index: 70;
  display: flex;
  justify-content: flex-end;
  background: rgba(32, 30, 26, 0.28);
}

.panel {
  position: relative;
  display: flex;
  flex-direction: column;
  width: min(480px, 100%);
  height: 100%;
  overflow: hidden;
  padding: 22px 26px 0;
  background: var(--surface);
  border-left: 1px solid var(--line);
  box-shadow: -8px 0 24px rgba(32, 30, 26, 0.08);
  animation: slide-in 220ms ease both;
}

.panel.wide {
  width: min(1060px, 100%);
}

.panel-head {
  display: flex;
  flex: none;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.panel h2 {
  margin: 0;
  font-family: var(--font-serif);
  font-size: 20px;
  font-weight: 600;
}

.panel-sub {
  margin: 5px 0 0;
  font-size: 11.5px;
  color: var(--muted);
}

.close-btn {
  flex: none;
  width: 30px;
  height: 30px;
  padding: 0;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--ink-soft);
  cursor: pointer;
}

.close-btn svg {
  width: 14px;
  height: 14px;
}

.close-btn:hover {
  border-color: var(--line-strong);
  color: var(--ink);
}

.stats {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 6px 16px;
  margin-top: 14px;
  padding: 8px 12px;
  border: 1px solid var(--line);
  background: rgba(251, 248, 241, 0.6);
  font-family: var(--font-mono);
  font-size: 10.5px;
  color: var(--muted);
}

.stats strong {
  margin-left: 3px;
  font-weight: 600;
  color: var(--ink);
}

.tabs {
  display: flex;
  flex: none;
  gap: 2px;
  margin-top: 12px;
  border-bottom: 1px solid var(--line);
}

.tabs button {
  padding: 7px 14px;
  border: 0;
  border-bottom: 2px solid transparent;
  background: transparent;
  color: var(--muted);
  font-size: 12px;
  cursor: pointer;
}

.tabs button:hover {
  color: var(--ink);
}

.tabs button.active {
  border-bottom-color: var(--accent);
  color: var(--accent-deep);
}

.curve-note {
  flex: none;
  margin: 10px 0 0;
  font-size: 10.5px;
  line-height: 1.75;
  color: var(--muted);
}

.panel-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding-bottom: 28px;
}

.panel-body.graph-body {
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding-bottom: 18px;
}

.add-form {
  display: flex;
  flex: none;
  gap: 8px;
  margin-top: 14px;
}

.add-form input {
  flex: 1;
  min-width: 0;
  padding: 8px 10px;
  border: 1px solid var(--line);
  background: rgba(251, 248, 241, 0.6);
  color: var(--ink);
  font-size: 12.5px;
}

.add-form button {
  flex: none;
  padding: 0 14px;
  border: 1px solid var(--accent);
  background: var(--accent);
  color: #fbf8f1;
  font-size: 12.5px;
  cursor: pointer;
}

.add-form button:disabled {
  cursor: not-allowed;
  opacity: 0.45;
}

.graph-tools {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 10px 0 0;
}

.graph-tools button {
  padding: 3px 10px;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--ink-soft);
  font-size: 11px;
  cursor: pointer;
}

.graph-tools button:hover:not(:disabled) {
  border-color: var(--accent);
  color: var(--accent-deep);
}

.graph-tools button:disabled {
  cursor: not-allowed;
  opacity: 0.45;
}

.tool-note {
  flex: 1;
  min-width: 180px;
  font-size: 10px;
  color: var(--muted);
}

.topic-form {
  display: flex;
  flex: none;
  gap: 8px;
  margin-top: 8px;
}

.topic-form input {
  flex: 1;
  min-width: 0;
  padding: 6px 9px;
  border: 1px solid var(--line);
  background: rgba(251, 248, 241, 0.7);
  font-size: 12px;
}

.topic-form button {
  flex: none;
  padding: 0 12px;
  border: 1px solid var(--accent);
  background: var(--accent);
  color: #fbf8f1;
  font-size: 11.5px;
  cursor: pointer;
}

.topic-form button:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.panel-status {
  flex: none;
  margin: 16px 0 0;
  font-size: 12px;
  color: var(--muted);
}

.panel-status.inline {
  margin: 8px 0 0;
}

.panel-status.error {
  color: var(--danger);
}

.panel-status.ok {
  color: var(--ok);
}

.retry {
  margin-left: 8px;
  padding: 1px 8px;
  border: 1px solid currentColor;
  background: transparent;
  color: inherit;
  font-size: 12px;
  cursor: pointer;
}

.panel-foot {
  margin: 24px 0 0;
  padding-top: 14px;
  border-top: 1px solid var(--line);
  font-size: 11px;
  line-height: 1.7;
  color: var(--muted);
}

.panel-foot code {
  padding: 1px 4px;
  background: var(--paper-deep);
  font-family: var(--font-mono);
  font-size: 10px;
}

@keyframes slide-in {
  from {
    transform: translateX(24px);
    opacity: 0;
  }
}

@media (max-width: 700px) {
  .panel {
    padding: 18px 16px 0;
  }

  .panel.wide {
    width: 100%;
  }

  .stats {
    gap: 4px 12px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .panel {
    animation: none;
  }
}
</style>