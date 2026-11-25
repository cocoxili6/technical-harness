<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import {
  buildGraph,
  computeLayout,
  graphSignature,
  isConnectValid,
  KIND_COLORS,
  KIND_LABELS,
  KIND_ORDER,
  LINK_LABELS,
  LINK_ORDER,
  truncateLabel,
  type GraphNode,
  type Vec3,
} from "../lib/memoryGraph";
import type { MemoryLinkType, MemorySnapshot } from "../types";

const props = defineProps<{
  snapshot: MemorySnapshot;
  selectedId: string | null;
}>();

const emit = defineEmits<{
  (e: "select", id: string): void;
  (
    e: "connect",
    payload: { source: string; target: string; type: MemoryLinkType },
  ): void;
}>();

const VIEW_W = 1000;
const VIEW_H = 640;
const STORAGE_KEY = "yantu.memoryGraph2d.positions";

const kinds = ref<Set<string>>(new Set(KIND_ORDER));
const includeForgotten = ref(false);
const search = ref("");
const hoverId = ref<string | null>(null);
const connectType = ref<MemoryLinkType | "">("");
const connectFrom = ref<string | null>(null);
const cursorInner = ref<{ x: number; y: number } | null>(null);

const graph = computed(() =>
  buildGraph(props.snapshot, {
    kinds: kinds.value,
    includeForgotten: includeForgotten.value,
  }),
);

const svgEl = ref<SVGSVGElement | null>(null);
const view = ref({ x: 0, y: 0, k: 1 });
const layout = ref<Record<string, Vec3>>({});
const pinnedPositions = ref<Record<string, { x: number; y: number }>>(loadPositions());

function loadPositions(): Record<string, { x: number; y: number }> {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return {};
    const data = JSON.parse(raw);
    if (data && typeof data === "object") return data as Record<string, { x: number; y: number }>;
  } catch {
    // ignore malformed layout
  }
  return {};
}

function savePositions(): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(pinnedPositions.value));
  } catch {
    // storage may be unavailable
  }
}

function project(point: Vec3): { x: number; y: number } {
  return {
    x: VIEW_W / 2 + point.x * VIEW_W * 0.46,
    y: VIEW_H / 2 + point.y * VIEW_H * 0.46,
  };
}

const signature = computed(() => graphSignature(graph.value, 2));

function relayout(): void {
  const computedLayout = computeLayout(graph.value, 2);
  const next: Record<string, Vec3> = {};
  for (const node of graph.value.nodes) {
    const saved = pinnedPositions.value[node.id];
    if (saved) {
      next[node.id] = { x: saved.x, y: saved.y, z: 0 };
      continue;
    }
    const point = computedLayout.get(node.id);
    if (point) {
      const projected = project(point);
      next[node.id] = { x: projected.x, y: projected.y, z: 0 };
    }
  }
  const visible = new Set(graph.value.nodes.map((node) => node.id));
  const pruned: Record<string, { x: number; y: number }> = {};
  for (const [id, point] of Object.entries(pinnedPositions.value)) {
    if (visible.has(id)) pruned[id] = point;
  }
  if (Object.keys(pruned).length !== Object.keys(pinnedPositions.value).length) {
    pinnedPositions.value = pruned;
    savePositions();
  }
  layout.value = next;
}

watch(signature, relayout, { immediate: true });

function resetLayout(): void {
  pinnedPositions.value = {};
  savePositions();
  relayout();
  view.value = { x: 0, y: 0, k: 1 };
}

function pos(id: string): { x: number; y: number } {
  const point = layout.value[id];
  return point ? { x: point.x, y: point.y } : { x: VIEW_W / 2, y: VIEW_H / 2 };
}

const nodeById = computed(
  () => new Map(graph.value.nodes.map((node) => [node.id, node])),
);

function toggleKind(kind: string): void {
  const next = new Set(kinds.value);
  if (next.has(kind)) next.delete(kind);
  else next.add(kind);
  if (next.size === 0) next.add(kind);
  kinds.value = next;
}

const focusId = computed(() => hoverId.value ?? props.selectedId);
const focusSet = computed(() => {
  if (!focusId.value) return null;
  const set = new Set<string>([focusId.value]);
  for (const edge of graph.value.edges) {
    if (edge.source === focusId.value) set.add(edge.target);
    if (edge.target === focusId.value) set.add(edge.source);
  }
  return set;
});

const searchTerm = computed(() => search.value.trim().toLowerCase());
const matchedIds = computed(() => {
  if (!searchTerm.value) return null;
  const set = new Set<string>();
  for (const node of graph.value.nodes) {
    if (node.label.toLowerCase().includes(searchTerm.value)) set.add(node.id);
  }
  return set;
});

const topLabels = computed(() => {
  const memories = graph.value.nodes
    .filter((node) => node.type === "memory")
    .sort(
      (left, right) =>
        right.importance * (0.3 + 0.7 * right.retention) -
        left.importance * (0.3 + 0.7 * left.retention),
    )
    .slice(0, 16);
  return new Set(memories.map((node) => node.id));
});

function isDim(node: GraphNode): boolean {
  if (focusSet.value && !focusSet.value.has(node.id)) return true;
  if (matchedIds.value && !matchedIds.value.has(node.id)) return true;
  return false;
}

function edgeDim(source: string, target: string): boolean {
  if (focusSet.value && !focusSet.value.has(source) && !focusSet.value.has(target)) {
    return true;
  }
  if (
    matchedIds.value &&
    !matchedIds.value.has(source) &&
    !matchedIds.value.has(target)
  ) {
    return true;
  }
  return false;
}

function memoryRadius(node: GraphNode): number {
  return 4.6 + node.importance * 1.3 + (node.pinned ? 0.8 : 0);
}

function topicWidth(node: GraphNode): number {
  return Math.min(176, Math.max(58, truncateLabel(node.label, 14).length * 11.5 + 20));
}

function showMemoryLabel(node: GraphNode): boolean {
  return (
    node.id === props.selectedId ||
    node.id === hoverId.value ||
    topLabels.value.has(node.id) ||
    matchedIds.value?.has(node.id) === true
  );
}

const connectHint = computed(() => {
  if (!connectType.value) return "拖动节点 · 滚轮缩放 · 空白处拖拽平移";
  const target = connectFrom.value
    ? `已选起点「${truncateLabel(nodeById.value.get(connectFrom.value)?.label ?? "", 14)}」，再点目标节点`
    : "请选择起点";
  if (connectType.value === "about") return `${target}（记忆 → 主题）`;
  if (connectType.value === "related") return `${target}（主题 → 主题）`;
  return `${target}（新记忆 → 被替代的旧记忆）`;
});

function toggleConnect(type: MemoryLinkType): void {
  connectType.value = connectType.value === type ? "" : type;
  connectFrom.value = null;
}

function clientToSvg(event: PointerEvent | WheelEvent): { x: number; y: number } {
  const svg = svgEl.value;
  if (!svg) return { x: 0, y: 0 };
  const matrix = svg.getScreenCTM();
  if (!matrix) return { x: 0, y: 0 };
  const point = svg.createSVGPoint();
  point.x = event.clientX;
  point.y = event.clientY;
  const transformed = point.matrixTransform(matrix.inverse());
  return { x: transformed.x, y: transformed.y };
}

type DragState =
  | {
      mode: "node";
      id: string;
      startClientX: number;
      startClientY: number;
      startSvg: { x: number; y: number };
      startPos: { x: number; y: number };
      moved: boolean;
    }
  | {
      mode: "pan";
      startSvg: { x: number; y: number };
      startView: { x: number; y: number };
    }
  | null;

let drag: DragState = null;

function onNodeDown(event: PointerEvent, node: GraphNode): void {
  if (event.button !== 0) return;
  const svg = svgEl.value;
  if (!svg) return;
  try {
    svg.setPointerCapture(event.pointerId);
  } catch {
    // 合成事件没有真实指针，忽略捕获失败
  }
  const point = pos(node.id);
  drag = {
    mode: "node",
    id: node.id,
    startClientX: event.clientX,
    startClientY: event.clientY,
    startSvg: clientToSvg(event),
    startPos: { x: point.x, y: point.y },
    moved: false,
  };
}

function onBackgroundDown(event: PointerEvent): void {
  if (event.button !== 0) return;
  const svg = svgEl.value;
  if (!svg) return;
  try {
    svg.setPointerCapture(event.pointerId);
  } catch {
    // 合成事件没有真实指针，忽略捕获失败
  }
  drag = {
    mode: "pan",
    startSvg: clientToSvg(event),
    startView: { x: view.value.x, y: view.value.y },
  };
}

function onPointerMove(event: PointerEvent): void {
  const outer = clientToSvg(event);
  if (connectType.value) {
    cursorInner.value = {
      x: (outer.x - view.value.x) / view.value.k,
      y: (outer.y - view.value.y) / view.value.k,
    };
  } else {
    cursorInner.value = null;
  }
  if (!drag) return;

  if (drag.mode === "pan") {
    view.value = {
      ...view.value,
      x: drag.startView.x + (outer.x - drag.startSvg.x),
      y: drag.startView.y + (outer.y - drag.startSvg.y),
    };
    return;
  }

  const dx = (outer.x - drag.startSvg.x) / view.value.k;
  const dy = (outer.y - drag.startSvg.y) / view.value.k;
  if (
    Math.abs(event.clientX - drag.startClientX) > 3 ||
    Math.abs(event.clientY - drag.startClientY) > 3
  ) {
    drag.moved = true;
  }
  const next = { x: drag.startPos.x + dx, y: drag.startPos.y + dy };
  layout.value[drag.id] = { x: next.x, y: next.y, z: 0 };
  pinnedPositions.value[drag.id] = next;
}

function onPointerUp(event: PointerEvent): void {
  const svg = svgEl.value;
  try {
    if (svg?.hasPointerCapture(event.pointerId)) {
      svg.releasePointerCapture(event.pointerId);
    }
  } catch {
    // 合成事件没有真实指针
  }
  if (!drag) return;
  if (drag.mode === "node" && !drag.moved) {
    activateNode(drag.id);
  }
  if (drag.mode === "node" && drag.moved) {
    savePositions();
  }
  drag = null;
}

function onPointerCancel(): void {
  drag = null;
  cursorInner.value = null;
}

function activateNode(id: string): void {
  if (connectType.value) {
    if (!connectFrom.value) {
      connectFrom.value = id;
      return;
    }
    if (connectFrom.value === id) {
      connectFrom.value = null;
      return;
    }
    const source = nodeById.value.get(connectFrom.value);
    const target = nodeById.value.get(id);
    if (!isConnectValid(connectType.value, source, target)) {
      connectFrom.value = id;
      return;
    }
    emit("connect", {
      source: connectFrom.value,
      target: id,
      type: connectType.value,
    });
    connectFrom.value = null;
    return;
  }
  emit("select", id);
}

function onWheel(event: WheelEvent): void {
  const outer = clientToSvg(event);
  const factor = Math.exp(-event.deltaY * 0.0014);
  const nextK = Math.min(2.8, Math.max(0.4, view.value.k * factor));
  const ratio = nextK / view.value.k;
  view.value = {
    k: nextK,
    x: outer.x - (outer.x - view.value.x) * ratio,
    y: outer.y - (outer.y - view.value.y) * ratio,
  };
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key === "Escape" && connectType.value) {
    connectType.value = "";
    connectFrom.value = null;
  }
}

onBeforeUnmount(() => {
  window.removeEventListener("keydown", onKeydown);
});

window.addEventListener("keydown", onKeydown);

const edgeStroke = (type: MemoryLinkType): string => {
  if (type === "about") return "rgba(76, 71, 61, 0.28)";
  if (type === "related") return "rgba(166, 58, 43, 0.38)";
  return "rgba(158, 47, 36, 0.55)";
};

const nodeCount = computed(() => graph.value.nodes.length);
const edgeCount = computed(() => graph.value.edges.length);
</script>

<template>
  <div class="graph-shell">
    <div class="graph-bar">
      <input
        v-model="search"
        class="search"
        type="search"
        placeholder="搜索记忆或主题"
        aria-label="搜索记忆或主题"
      />
      <label class="toggle">
        <input v-model="includeForgotten" type="checkbox" />
        含淡忘
      </label>
      <div class="kind-filters" role="group" aria-label="按类别筛选">
        <button
          v-for="kind in KIND_ORDER"
          :key="kind"
          type="button"
          class="kind-chip"
          :class="{ off: !kinds.has(kind) }"
          @click="toggleKind(kind)"
        >
          <span class="dot" :style="{ background: KIND_COLORS[kind] }"></span>
          {{ KIND_LABELS[kind] }}
        </button>
      </div>
    </div>

    <div class="graph-bar second">
      <span class="bar-label">连线</span>
      <button
        v-for="type in LINK_ORDER"
        :key="type"
        type="button"
        class="link-mode"
        :class="{ active: connectType === type }"
        @click="toggleConnect(type)"
      >
        {{ LINK_LABELS[type] }}
      </button>
      <span class="hint">{{ connectHint }}</span>
      <button type="button" class="reset" @click="resetLayout">重置布局</button>
    </div>

    <div class="canvas-wrap">
      <svg
        ref="svgEl"
        class="graph-svg"
        :viewBox="`0 0 ${VIEW_W} ${VIEW_H}`"
        role="application"
        aria-label="长期记忆关系图"
        :class="{ connecting: !!connectType }"
        @wheel.prevent="onWheel"
        @pointerdown="onBackgroundDown"
        @pointermove="onPointerMove"
        @pointerup="onPointerUp"
        @pointerleave="onPointerCancel"
      >
        <defs>
          <marker
            id="arrow-supersedes"
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="7"
            markerHeight="7"
            orient="auto-start-reverse"
          >
            <path d="M0 0L10 5L0 10z" fill="#9e2f24" />
          </marker>
        </defs>

        <g :transform="`translate(${view.x} ${view.y}) scale(${view.k})`">
          <g class="edges">
            <line
              v-for="edge in graph.edges"
              :key="edge.id"
              :x1="pos(edge.source).x"
              :y1="pos(edge.source).y"
              :x2="pos(edge.target).x"
              :y2="pos(edge.target).y"
              :stroke="edgeStroke(edge.type)"
              :stroke-width="edge.type === 'related' ? 1.3 : 1"
              :stroke-dasharray="edge.type === 'related' ? '4 4' : undefined"
              :marker-end="edge.type === 'supersedes' ? 'url(#arrow-supersedes)' : undefined"
              :opacity="edgeDim(edge.source, edge.target) ? 0.08 : 0.9"
            />
          </g>

          <line
            v-if="connectType && connectFrom && cursorInner"
            :x1="pos(connectFrom).x"
            :y1="pos(connectFrom).y"
            :x2="cursorInner.x"
            :y2="cursorInner.y"
            stroke="rgba(166, 58, 43, 0.6)"
            stroke-width="1.2"
            stroke-dasharray="5 5"
            class="preview-line"
          />

          <g class="nodes">
            <g
              v-for="node in graph.nodes"
              :key="node.id"
              class="node"
              :class="{
                dim: isDim(node),
                selected: node.id === selectedId,
                endpoint: node.id === connectFrom,
                topic: node.type === 'topic',
              }"
              :transform="`translate(${pos(node.id).x} ${pos(node.id).y})`"
              @pointerdown.stop="onNodeDown($event, node)"
              @pointerenter="hoverId = node.id"
              @pointerleave="hoverId = null"
            >
              <template v-if="node.type === 'topic'">
                <rect
                  class="topic-box"
                  :x="-topicWidth(node) / 2"
                  y="-12"
                  :width="topicWidth(node)"
                  height="24"
                  rx="3"
                  :fill="node.source === 'manual' ? 'rgba(166, 58, 43, 0.05)' : 'rgba(251, 248, 241, 0.92)'"
                />
                <text class="topic-label" y="4" text-anchor="middle">
                  {{ truncateLabel(node.label, 14) }}
                </text>
              </template>
              <template v-else>
                <circle
                  class="memory-dot"
                  :r="memoryRadius(node)"
                  :fill="KIND_COLORS[node.kind] ?? KIND_COLORS.fact"
                  :fill-opacity="node.forgotten ? 0.28 : 0.34 + 0.66 * node.retention"
                  :stroke-dasharray="node.forgotten ? '2 2' : undefined"
                />
                <circle
                  v-if="node.pinned"
                  class="pin-dot"
                  :cx="memoryRadius(node) * 0.78"
                  :cy="-memoryRadius(node) * 0.78"
                  r="2.4"
                />
                <text
                  v-if="showMemoryLabel(node)"
                  class="memory-label"
                  :y="memoryRadius(node) + 12"
                  text-anchor="middle"
                >
                  {{ truncateLabel(node.label, 22) }}
                </text>
              </template>
              <circle
                v-if="node.id === selectedId"
                class="select-ring"
                :r="node.type === 'topic' ? topicWidth(node) / 2 + 5 : memoryRadius(node) + 4"
              />
            </g>
          </g>
        </g>
      </svg>

      <p v-if="!nodeCount" class="graph-empty">
        还没有可展示的记忆。先在「列表」里添加，或对话几轮后回来。
      </p>

      <div class="legend">
        <span>{{ nodeCount }} 节点 · {{ edgeCount }} 连线</span>
        <span>● 记忆</span>
        <span>▭ 主题</span>
        <span>— 属于</span>
        <span class="dash">┅ 相关</span>
        <span class="arrow">→ 替代</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.graph-shell {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}

.graph-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 10px;
  padding: 10px 0;
  border-bottom: 1px solid var(--line);
}

.graph-bar.second {
  padding: 8px 0;
}

.search {
  width: 180px;
  padding: 5px 8px;
  border: 1px solid var(--line);
  background: rgba(251, 248, 241, 0.7);
  font-size: 11.5px;
}

.toggle {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  color: var(--muted);
}

.toggle input {
  accent-color: var(--accent);
}

.kind-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.kind-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 7px;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--ink-soft);
  font-size: 10.5px;
}

.kind-chip .dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
}

.kind-chip.off {
  opacity: 0.38;
  text-decoration: line-through;
}

.bar-label {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: 0.08em;
  color: var(--muted);
}

.link-mode {
  padding: 2px 8px;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--ink-soft);
  font-size: 10.5px;
}

.link-mode.active {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent-deep);
}

.hint {
  flex: 1;
  min-width: 160px;
  font-size: 10.5px;
  color: var(--muted);
}

.reset {
  padding: 2px 8px;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--muted);
  font-size: 10.5px;
}

.reset:hover {
  border-color: var(--accent);
  color: var(--accent-deep);
}

.canvas-wrap {
  position: relative;
  flex: 1;
  min-height: 360px;
  margin-top: 4px;
  border: 1px solid var(--line);
  background:
    radial-gradient(circle at 50% 45%, rgba(255, 252, 245, 0.75), rgba(243, 238, 227, 0) 70%),
    rgba(234, 227, 212, 0.22);
  overflow: hidden;
}

.graph-svg {
  display: block;
  width: 100%;
  height: 100%;
  cursor: grab;
  touch-action: none;
}

.graph-svg:active {
  cursor: grabbing;
}

.graph-svg.connecting {
  cursor: crosshair;
}

.node {
  cursor: pointer;
}

.node.dim {
  opacity: 0.16;
}

.node.selected .memory-dot {
  stroke: var(--accent);
  stroke-width: 1.6;
}

.node.endpoint .topic-label {
  fill: var(--accent-deep);
}

.topic-box {
  stroke: var(--line-strong);
  stroke-width: 1.1;
}

.node.selected .topic-box {
  stroke: var(--accent);
  stroke-width: 1.6;
}

.topic-label {
  fill: var(--ink);
  font-family: var(--font-serif);
  font-size: 11px;
  letter-spacing: 0.01em;
  pointer-events: none;
}

.memory-dot {
  stroke: var(--surface);
  stroke-width: 1.1;
}

.pin-dot {
  fill: var(--accent);
  stroke: var(--surface);
  stroke-width: 0.8;
}

.memory-label {
  fill: var(--ink-soft);
  font-family: var(--font-serif);
  font-size: 10px;
  paint-order: stroke;
  stroke: var(--paper);
  stroke-width: 3px;
  stroke-linejoin: round;
  pointer-events: none;
}

.select-ring {
  fill: none;
  stroke: rgba(166, 58, 43, 0.55);
  stroke-width: 1;
  stroke-dasharray: 3 3;
  pointer-events: none;
}

.preview-line {
  pointer-events: none;
}

.graph-empty {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  margin: 0;
  padding: 20px;
  color: var(--muted);
  font-size: 12px;
  text-align: center;
}

.legend {
  position: absolute;
  left: 10px;
  bottom: 8px;
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  padding: 4px 8px;
  border: 1px solid var(--line);
  background: rgba(251, 248, 241, 0.82);
  font-family: var(--font-mono);
  font-size: 9px;
  color: var(--muted);
  pointer-events: none;
}

.legend .dash {
  letter-spacing: -1px;
}

.legend .arrow {
  color: var(--danger);
}

@media (max-width: 640px) {
  .search {
    width: 100%;
  }

  .hint {
    flex-basis: 100%;
    order: 10;
  }

  .canvas-wrap {
    min-height: 300px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .graph-svg {
    cursor: default;
  }
}
</style>