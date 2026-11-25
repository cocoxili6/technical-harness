<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  KIND_LABELS,
  KIND_ORDER,
  LINK_LABELS,
  truncateLabel,
} from "../lib/memoryGraph";
import type {
  MemoryItem,
  MemoryLink,
  MemoryLinkType,
  MemoryTopic,
} from "../types";

const props = defineProps<{
  memory: MemoryItem | null;
  topic: MemoryTopic | null;
  items: MemoryItem[];
  topics: MemoryTopic[];
  links: MemoryLink[];
  busy: boolean;
}>();

const emit = defineEmits<{
  (e: "close"): void;
  (
    e: "saveMemory",
    id: string,
    patch: { text: string; kind: string; importance: number; pinned: boolean },
  ): void;
  (e: "review", id: string): void;
  (e: "deleteMemory", id: string): void;
  (e: "mergeMemory", sourceId: string, targetId: string): void;
  (e: "addTopic", memoryId: string, name: string): void;
  (e: "renameTopic", topicId: string, name: string): void;
  (e: "deleteTopic", topicId: string): void;
  (e: "mergeTopic", sourceId: string, targetId: string): void;
  (e: "removeLink", linkId: string): void;
}>();

const text = ref("");
const kind = ref("fact");
const importance = ref(3);
const pinned = ref(false);
const topicName = ref("");
const topicDraft = ref("");
const mergeTarget = ref("");
const mergeTopicTarget = ref("");
const confirmDelete = ref(false);
const confirmMerge = ref(false);

const topicById = computed(() => new Map(props.topics.map((entry) => [entry.id, entry])));
const itemById = computed(() => new Map(props.items.map((entry) => [entry.id, entry])));
const nodeId = computed(() => props.memory?.id ?? props.topic?.id ?? "");

const incident = computed(() =>
  props.links.filter(
    (link) => link.source === nodeId.value || link.target === nodeId.value,
  ),
);

const topicChips = computed(() => {
  if (!props.memory) return [];
  return incident.value
    .filter((link) => link.type === "about" && link.source === props.memory!.id)
    .map((link) => ({ link, topic: topicById.value.get(link.target) }))
    .filter((entry): entry is { link: MemoryLink; topic: MemoryTopic } => !!entry.topic);
});

function otherLabel(id: string): string {
  const memory = itemById.value.get(id);
  if (memory) return truncateLabel(memory.text, 26);
  const topic = topicById.value.get(id);
  if (topic) return topic.name;
  return "已删除节点";
}

interface RelationRow {
  link: MemoryLink;
  type: MemoryLinkType;
  otherLabel: string;
  direction: string;
}

const relations = computed<RelationRow[]>(() => {
  if (!nodeId.value) return [];
  return incident.value
    .filter((link) => {
      if (link.type !== "about") return true;
      return props.topic !== null;
    })
    .slice(0, 12)
    .map((link) => {
      const outgoing = link.source === nodeId.value;
      const other = outgoing ? link.target : link.source;
      return {
        link,
        type: link.type,
        otherLabel: otherLabel(other),
        direction: outgoing ? "→" : "←",
      };
    });
});

const hiddenRelations = computed(() =>
  Math.max(
    0,
    incident.value.filter((link) => (link.type === "about" ? props.topic !== null : true)).length - 12,
  ),
);

const mergeTargets = computed(() => {
  if (!props.memory) return [];
  const current = props.memory;
  return props.items
    .filter((item) => item.id !== current.id)
    .sort((left, right) => {
      const leftSame = left.kind === current.kind ? 0 : 1;
      const rightSame = right.kind === current.kind ? 0 : 1;
      if (leftSame !== rightSame) return leftSame - rightSame;
      return right.importance - left.importance;
    });
});

const mergeTopicTargets = computed(() => {
  if (!props.topic) return [];
  return props.topics.filter((entry) => entry.id !== props.topic!.id);
});

const aliasText = computed(() =>
  props.topic && props.topic.aliases.length ? props.topic.aliases.join("、") : "无",
);

function syncMemory(): void {
  text.value = props.memory?.text ?? "";
  kind.value = props.memory?.kind ?? "fact";
  importance.value = props.memory?.importance ?? 3;
  pinned.value = props.memory?.pinned ?? false;
  topicDraft.value = "";
  mergeTarget.value = "";
  confirmDelete.value = false;
  confirmMerge.value = false;
}

function syncTopic(): void {
  topicName.value = props.topic?.name ?? "";
  mergeTopicTarget.value = "";
  confirmDelete.value = false;
  confirmMerge.value = false;
}

watch(() => props.memory?.id ?? "", syncMemory, { immediate: true });
watch(() => props.topic?.id ?? "", syncTopic, { immediate: true });

function submitMemory(): void {
  if (!props.memory || props.busy) return;
  emit("saveMemory", props.memory.id, {
    text: text.value.trim(),
    kind: kind.value,
    importance: importance.value,
    pinned: pinned.value,
  });
}

function submitTopic(): void {
  if (!props.topic || props.busy || !topicName.value.trim()) return;
  emit("renameTopic", props.topic.id, topicName.value.trim());
}

function addTopic(): void {
  if (!props.memory || props.busy) return;
  const name = topicDraft.value.trim();
  if (!name) return;
  emit("addTopic", props.memory.id, name);
  topicDraft.value = "";
}

function doMerge(): void {
  if (!props.memory || !mergeTarget.value || props.busy) return;
  emit("mergeMemory", props.memory.id, mergeTarget.value);
  confirmMerge.value = false;
}

function doMergeTopic(): void {
  if (!props.topic || !mergeTopicTarget.value || props.busy) return;
  emit("mergeTopic", props.topic.id, mergeTopicTarget.value);
  confirmMerge.value = false;
}
</script>

<template>
  <section class="editor" aria-label="记忆编辑器">
    <header class="editor-head">
      <div>
        <h3>{{ memory ? "编辑记忆" : "编辑主题" }}</h3>
        <p class="editor-sub">
          {{ memory ? "改动会立刻影响后续会话的记忆注入。" : "主题连接记忆，改名会保留旧名为别名。" }}
        </p>
      </div>
      <button type="button" class="icon-btn" aria-label="关闭编辑器" @click="emit('close')">
        <svg viewBox="0 0 16 16" fill="none" aria-hidden="true">
          <path d="M4 4l8 8M12 4 4 12" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" />
        </svg>
      </button>
    </header>

    <template v-if="memory">
      <label class="field">
        <span class="field-label">内容</span>
        <textarea
          v-model="text"
          rows="4"
          maxlength="300"
          placeholder="用户……"
        ></textarea>
        <span class="counter">{{ text.length }}/300</span>
      </label>

      <div class="field-row">
        <label class="field grow">
          <span class="field-label">类别</span>
          <select v-model="kind">
            <option v-for="entry in KIND_ORDER" :key="entry" :value="entry">
              {{ KIND_LABELS[entry] }}
            </option>
          </select>
        </label>
        <label class="field">
          <span class="field-label">重要度 {{ importance }}/5</span>
          <input v-model.number="importance" type="range" min="1" max="5" step="1" />
        </label>
      </div>

      <label class="check">
        <input v-model="pinned" type="checkbox" />
        <span>置顶：每轮对话都参考，且不参与淘汰</span>
      </label>

      <section class="block">
        <h4>主题</h4>
        <div class="chips">
          <span v-for="entry in topicChips" :key="entry.link.id" class="chip">
            {{ entry.topic.name }}
            <button
              type="button"
              :disabled="busy"
              :aria-label="`移除主题 ${entry.topic.name}`"
              @click="emit('removeLink', entry.link.id)"
            >
              ×
            </button>
          </span>
          <span v-if="!topicChips.length" class="muted">还没有主题，添加一个让记忆进入图谱。</span>
        </div>
        <div class="inline-form">
          <input
            v-model="topicDraft"
            list="memory-topic-options"
            maxlength="40"
            placeholder="选择或新建主题"
            @keydown.enter.prevent="addTopic"
          />
          <datalist id="memory-topic-options">
            <option v-for="entry in topics" :key="entry.id" :value="entry.name" />
          </datalist>
          <button type="button" :disabled="busy || !topicDraft.trim()" @click="addTopic">
            加入
          </button>
        </div>
      </section>

      <section v-if="relations.length" class="block">
        <h4>关系</h4>
        <ul class="relations">
          <li v-for="row in relations" :key="row.link.id">
            <span class="rel-type">{{ LINK_LABELS[row.type] }}</span>
            <span class="rel-direction">{{ row.direction }}</span>
            <span class="rel-target">{{ row.otherLabel }}</span>
            <button
              type="button"
              class="rel-remove"
              :disabled="busy"
              aria-label="删除这条关系"
              @click="emit('removeLink', row.link.id)"
            >
              ×
            </button>
          </li>
        </ul>
        <p v-if="hiddenRelations" class="muted">还有 {{ hiddenRelations }} 条关系未显示，可在图谱中删除。</p>
      </section>

      <p class="meta">
        来源 {{ memory.source === "manual" ? "手动" : "自动" }} · 创建
        {{ memory.created_at.slice(0, 10) }} · 回想 {{ memory.recall_count }} 次 · 稳定度
        {{ memory.stability_days }} 天
        <template v-if="memory.edited_at"> · 上次编辑 {{ memory.edited_at.slice(0, 16).replace("T", " ") }}</template>
      </p>

      <div class="actions">
        <button type="button" class="primary" :disabled="busy || !text.trim()" @click="submitMemory">
          保存修改
        </button>
        <button type="button" :disabled="busy" @click="emit('review', memory.id)">复习</button>
      </div>

      <section class="block danger-zone">
        <h4>整理</h4>
        <div class="inline-form">
          <select v-model="mergeTarget">
            <option value="">合并到…</option>
            <option v-for="entry in mergeTargets" :key="entry.id" :value="entry.id">
              [{{ KIND_LABELS[entry.kind] ?? entry.kind }}] {{ truncateLabel(entry.text, 24) }}
            </option>
          </select>
          <button
            type="button"
            :disabled="busy || !mergeTarget"
            @click="confirmMerge = true"
          >
            合并
          </button>
        </div>
        <p v-if="confirmMerge" class="confirm-row">
          合并后本条会被删除，主题和关系转到目标条目。
          <button type="button" class="danger" :disabled="busy" @click="doMerge">确认合并</button>
          <button type="button" :disabled="busy" @click="confirmMerge = false">取消</button>
        </p>
        <p v-if="confirmDelete" class="confirm-row">
          删除后会自动抽取的相同内容不会再出现。
          <button type="button" class="danger" :disabled="busy" @click="emit('deleteMemory', memory.id)">
            确认删除
          </button>
          <button type="button" :disabled="busy" @click="confirmDelete = false">取消</button>
        </p>
        <button
          v-else
          type="button"
          class="danger ghost"
          :disabled="busy"
          @click="confirmDelete = true"
        >
          删除这条记忆
        </button>
      </section>
    </template>

    <template v-else-if="topic">
      <label class="field">
        <span class="field-label">主题名</span>
        <input v-model="topicName" type="text" maxlength="40" />
      </label>
      <p class="meta">旧名会保留为别名：{{ aliasText }}</p>
      <p class="meta">
        包含 {{ topic.count }} 条记忆 · 来源
        {{ topic.source === "manual" ? "手动创建" : "自动抽取" }}
      </p>

      <div class="actions">
        <button type="button" class="primary" :disabled="busy || !topicName.trim()" @click="submitTopic">
          保存名称
        </button>
      </div>

      <section v-if="relations.length" class="block">
        <h4>关系</h4>
        <ul class="relations">
          <li v-for="row in relations" :key="row.link.id">
            <span class="rel-type">{{ LINK_LABELS[row.type] }}</span>
            <span class="rel-direction">{{ row.direction }}</span>
            <span class="rel-target">{{ row.otherLabel }}</span>
            <button
              type="button"
              class="rel-remove"
              :disabled="busy"
              aria-label="删除这条关系"
              @click="emit('removeLink', row.link.id)"
            >
              ×
            </button>
          </li>
        </ul>
        <p v-if="hiddenRelations" class="muted">还有 {{ hiddenRelations }} 条关系未显示，可在图谱中删除。</p>
      </section>

      <section class="block danger-zone">
        <h4>整理</h4>
        <div class="inline-form">
          <select v-model="mergeTopicTarget">
            <option value="">合并到…</option>
            <option v-for="entry in mergeTopicTargets" :key="entry.id" :value="entry.id">
              {{ entry.name }}
            </option>
          </select>
          <button type="button" :disabled="busy || !mergeTopicTarget" @click="confirmMerge = true">
            合并
          </button>
        </div>
        <p v-if="confirmMerge" class="confirm-row">
          合并后本主题会消失，旧名转为目标主题的别名。
          <button type="button" class="danger" :disabled="busy" @click="doMergeTopic">确认合并</button>
          <button type="button" :disabled="busy" @click="confirmMerge = false">取消</button>
        </p>
        <p v-if="confirmDelete" class="confirm-row">
          删除主题会同时移除它的所有关系。
          <button type="button" class="danger" :disabled="busy" @click="emit('deleteTopic', topic.id)">
            确认删除
          </button>
          <button type="button" :disabled="busy" @click="confirmDelete = false">取消</button>
        </p>
        <button
          v-else
          type="button"
          class="danger ghost"
          :disabled="busy"
          @click="confirmDelete = true"
        >
          删除这个主题
        </button>
      </section>
    </template>
  </section>
</template>

<style scoped>
.editor {
  position: absolute;
  top: 0;
  right: 0;
  bottom: 0;
  z-index: 6;
  width: min(380px, 100%);
  overflow-y: auto;
  padding: 18px 20px 32px;
  border-left: 1px solid var(--line-strong);
  background: var(--surface);
  box-shadow: -12px 0 28px rgba(32, 30, 26, 0.09);
}

.editor-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.editor h3 {
  margin: 0;
  font-family: var(--font-serif);
  font-size: 16px;
  font-weight: 600;
}

.editor-sub {
  margin: 5px 0 0;
  font-size: 10.5px;
  line-height: 1.6;
  color: var(--muted);
}

.icon-btn {
  flex: none;
  width: 28px;
  height: 28px;
  padding: 0;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--ink-soft);
  cursor: pointer;
}

.icon-btn svg {
  width: 13px;
  height: 13px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 16px;
}

.field.grow {
  flex: 1;
}

.field-label {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: 0.08em;
  color: var(--muted);
}

.field textarea,
.field select,
.field input[type="text"],
.inline-form input,
.inline-form select {
  width: 100%;
  padding: 7px 9px;
  border: 1px solid var(--line);
  background: rgba(251, 248, 241, 0.7);
  color: var(--ink);
  font-size: 12.5px;
}

.field textarea {
  resize: vertical;
  line-height: 1.7;
}

.field input[type="range"] {
  width: 100%;
  accent-color: var(--accent);
}

.counter {
  align-self: flex-end;
  font-family: var(--font-mono);
  font-size: 9.5px;
  color: var(--muted);
}

.field-row {
  display: flex;
  align-items: flex-end;
  gap: 14px;
}

.check {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 14px;
  font-size: 11.5px;
  color: var(--ink-soft);
}

.check input {
  accent-color: var(--accent);
}

.block {
  margin-top: 20px;
  padding-top: 14px;
  border-top: 1px solid var(--line);
}

.block h4 {
  margin: 0 0 9px;
  font-family: var(--font-mono);
  font-size: 10px;
  font-weight: 500;
  letter-spacing: 0.12em;
  color: var(--accent);
}

.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 8px;
}

.chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 6px 2px 8px;
  border: 1px solid var(--line);
  background: rgba(251, 248, 241, 0.8);
  font-size: 11px;
  color: var(--ink-soft);
}

.chip button {
  padding: 0;
  border: 0;
  background: none;
  color: var(--muted);
  font-size: 13px;
  line-height: 1;
}

.chip button:hover {
  color: var(--danger);
}

.muted {
  margin: 0;
  font-size: 10.5px;
  line-height: 1.7;
  color: var(--muted);
}

.inline-form {
  display: flex;
  gap: 6px;
  align-items: center;
}

.inline-form input,
.inline-form select {
  flex: 1;
  min-width: 0;
}

.inline-form button {
  flex: none;
  height: 31px;
  padding: 0 11px;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--ink-soft);
  font-size: 11.5px;
  cursor: pointer;
}

.inline-form button:hover:not(:disabled) {
  border-color: var(--accent);
  color: var(--accent-deep);
}

.inline-form button:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.relations {
  margin: 0;
  padding: 0;
  list-style: none;
}

.relations li {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 5px 0;
  border-bottom: 1px dashed var(--line);
  font-size: 11px;
  color: var(--ink-soft);
}

.rel-type {
  flex: none;
  color: var(--muted);
}

.rel-direction {
  flex: none;
  color: var(--line-strong);
}

.rel-target {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rel-remove {
  flex: none;
  padding: 0 4px;
  border: 0;
  background: none;
  color: var(--muted);
  font-size: 13px;
}

.rel-remove:hover {
  color: var(--danger);
}

.meta {
  margin: 16px 0 0;
  font-family: var(--font-mono);
  font-size: 9.5px;
  line-height: 1.8;
  color: var(--muted);
}

.actions {
  display: flex;
  gap: 8px;
  margin-top: 16px;
}

.actions button,
.confirm-row button {
  padding: 6px 12px;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--ink-soft);
  font-size: 12px;
  cursor: pointer;
}

.actions button.primary {
  border-color: var(--accent);
  background: var(--accent);
  color: #fbf8f1;
}

.actions button:disabled,
.confirm-row button:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.danger-zone .ghost {
  margin-top: 10px;
  padding: 5px 10px;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--muted);
  font-size: 11.5px;
}

.danger-zone .ghost:hover {
  border-color: var(--danger);
  color: var(--danger);
}

.confirm-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 10px 0 0;
  font-size: 11px;
  line-height: 1.7;
  color: var(--danger);
}

.confirm-row button.danger {
  border-color: var(--danger);
  color: var(--danger);
}

.danger-zone select {
  flex: 1;
}

@media (max-width: 640px) {
  .editor {
    width: 100%;
  }
}

@media (prefers-reduced-motion: reduce) {
  .editor {
    box-shadow: none;
  }
}
</style>