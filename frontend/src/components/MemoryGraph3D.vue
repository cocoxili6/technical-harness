<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  buildGraph,
  computeLayout,
  graphSignature,
  KIND_COLORS,
  KIND_LABELS,
  KIND_ORDER,
  truncateLabel,
  type GraphNode,
  type Vec3,
} from "../lib/memoryGraph";
import type { MemorySnapshot } from "../types";

const props = defineProps<{
  snapshot: MemorySnapshot;
  selectedId: string | null;
}>();

const emit = defineEmits<{ (e: "select", id: string): void }>();

const wrapEl = ref<HTMLDivElement | null>(null);
const canvasEl = ref<HTMLCanvasElement | null>(null);
const includeForgotten = ref(false);
const hoverId = ref<string | null>(null);

const graph = computed(() =>
  buildGraph(props.snapshot, {
    kinds: new Set(KIND_ORDER),
    includeForgotten: includeForgotten.value,
  }),
);

const layout = ref<Record<string, Vec3>>({});
const camera = { yaw: 0.72, pitch: -0.24, distance: 3.1 };
const size = { width: 0, height: 0 };
let context: CanvasRenderingContext2D | null = null;
let observer: ResizeObserver | null = null;
let dragState: {
  startX: number;
  startY: number;
  yaw: number;
  pitch: number;
  moved: boolean;
} | null = null;
let renderedNodes: Array<{
  id: string;
  x: number;
  y: number;
  radius: number;
  depth: number;
}> = [];

const signature = computed(() => graphSignature(graph.value, 3));

function applyLayout(): void {
  const computedLayout = computeLayout(graph.value, 3, 240);
  const next: Record<string, Vec3> = {};
  for (const node of graph.value.nodes) {
    const point = computedLayout.get(node.id);
    if (point) next[node.id] = point;
  }
  layout.value = next;
  draw();
}

watch(
  () => props.selectedId,
  () => draw(),
);

function hexToRgba(hex: string, alpha: number): string {
  const value = hex.replace("#", "");
  const red = parseInt(value.slice(0, 2), 16);
  const green = parseInt(value.slice(2, 4), 16);
  const blue = parseInt(value.slice(4, 6), 16);
  return `rgba(${red}, ${green}, ${blue}, ${Math.max(0, Math.min(1, alpha))})`;
}

const serifFont = '"Songti SC", "Noto Serif SC", "STSong", "SimSun", Georgia, serif';

function project(point: Vec3): { x: number; y: number; scale: number; depth: number } {
  const cosYaw = Math.cos(camera.yaw);
  const sinYaw = Math.sin(camera.yaw);
  const x1 = point.x * cosYaw + point.z * sinYaw;
  const z1 = -point.x * sinYaw + point.z * cosYaw;
  const cosPitch = Math.cos(camera.pitch);
  const sinPitch = Math.sin(camera.pitch);
  const y1 = point.y * cosPitch - z1 * sinPitch;
  const z2 = point.y * sinPitch + z1 * cosPitch;
  const depth = Math.max(0.45, camera.distance - z2);
  const scale = 2.55 / depth;
  const base = Math.min(size.width, size.height) * 0.42;
  return {
    x: size.width / 2 + x1 * scale * base,
    y: size.height / 2 - y1 * scale * base,
    scale,
    depth,
  };
}

function nodeRadius(node: GraphNode, scale: number): number {
  const base =
    node.type === "topic"
      ? 8 + Math.min(7, node.count * 0.5)
      : 3.6 + node.importance * 1.15;
  return Math.max(2.5, base * scale * 1.35);
}

function focusSet(): Set<string> | null {
  const focus = hoverId.value ?? props.selectedId;
  if (!focus) return null;
  const set = new Set<string>([focus]);
  for (const edge of graph.value.edges) {
    if (edge.source === focus) set.add(edge.target);
    if (edge.target === focus) set.add(edge.source);
  }
  return set;
}

function draw(): void {
  const canvas = canvasEl.value;
  if (!canvas || !context || !size.width || !size.height) return;
  const ctx = context;
  ctx.clearRect(0, 0, size.width, size.height);

  const focus = focusSet();
  const projected = new Map<string, ReturnType<typeof project>>();
  for (const node of graph.value.nodes) {
    const point = layout.value[node.id];
    if (point) projected.set(node.id, project(point));
  }

  // 连线：按类型区分颜色与虚线，深度越远越淡
  for (const edge of graph.value.edges) {
    const from = projected.get(edge.source);
    const to = projected.get(edge.target);
    if (!from || !to) continue;
    const dimmed =
      focus !== null && !focus.has(edge.source) && !focus.has(edge.target);
    const near = Math.max(0, Math.min(1, (camera.distance + 1 - (from.depth + to.depth) / 2) / 2));
    const alpha = (dimmed ? 0.025 : 0.06 + 0.2 * near);
    ctx.beginPath();
    ctx.moveTo(from.x, from.y);
    ctx.lineTo(to.x, to.y);
    ctx.lineWidth = 1;
    if (edge.type === "related") {
      ctx.strokeStyle = `rgba(166, 58, 43, ${alpha + 0.05})`;
      ctx.setLineDash([3, 4]);
    } else if (edge.type === "supersedes") {
      ctx.strokeStyle = `rgba(158, 47, 36, ${alpha + 0.12})`;
      ctx.setLineDash([]);
    } else {
      ctx.strokeStyle = `rgba(76, 71, 61, ${alpha})`;
      ctx.setLineDash([]);
    }
    ctx.stroke();
    ctx.setLineDash([]);

    if (edge.type === "supersedes" && !dimmed) {
      const angle = Math.atan2(to.y - from.y, to.x - from.x);
      const marker = 5 * to.scale;
      ctx.beginPath();
      ctx.moveTo(to.x, to.y);
      ctx.lineTo(
        to.x - Math.cos(angle - 0.4) * marker,
        to.y - Math.sin(angle - 0.4) * marker,
      );
      ctx.lineTo(
        to.x - Math.cos(angle + 0.4) * marker,
        to.y - Math.sin(angle + 0.4) * marker,
      );
      ctx.closePath();
      ctx.fillStyle = `rgba(158, 47, 36, ${alpha + 0.2})`;
      ctx.fill();
    }
  }

  const ordered = [...graph.value.nodes].sort((left, right) => {
    const leftDepth = projected.get(left.id)?.depth ?? 0;
    const rightDepth = projected.get(right.id)?.depth ?? 0;
    return rightDepth - leftDepth;
  });

  renderedNodes = [];
  for (const node of ordered) {
    const point = projected.get(node.id);
    if (!point) continue;
    const radius = nodeRadius(node, point.scale);
    renderedNodes.push({
      id: node.id,
      x: point.x,
      y: point.y,
      radius,
      depth: point.depth,
    });
    if (
      point.x < -40 ||
      point.x > size.width + 40 ||
      point.y < -40 ||
      point.y > size.height + 40
    ) {
      continue;
    }

    const dimmed = focus !== null && !focus.has(node.id);
    const near = Math.max(0, Math.min(1, 1 - (point.depth - (camera.distance - 1)) / 2));
    const alpha = (dimmed ? 0.12 : 0.35 + 0.65 * near) * (node.forgotten ? 0.5 : 1);
    const selected = node.id === props.selectedId;
    const hovered = node.id === hoverId.value;

    if (node.type === "topic") {
      ctx.beginPath();
      ctx.arc(point.x, point.y, radius, 0, Math.PI * 2);
      ctx.fillStyle = hexToRgba("#4c473d", dimmed ? 0.15 : 0.2 + 0.45 * near);
      ctx.fill();
      ctx.strokeStyle = selected
        ? "rgba(166, 58, 43, 0.95)"
        : `rgba(76, 71, 61, ${dimmed ? 0.2 : 0.55})`;
      ctx.lineWidth = selected ? 1.8 : 1;
      ctx.stroke();
    } else {
      ctx.beginPath();
      ctx.arc(point.x, point.y, radius, 0, Math.PI * 2);
      ctx.fillStyle = hexToRgba(
        KIND_COLORS[node.kind] ?? KIND_COLORS.fact,
        Math.min(1, alpha),
      );
      ctx.fill();
      ctx.strokeStyle = selected
        ? "rgba(166, 58, 43, 0.95)"
        : `rgba(251, 248, 241, ${dimmed ? 0.2 : 0.75})`;
      ctx.lineWidth = selected ? 2 : 0.9;
      ctx.stroke();
    }

    if (selected || hovered) {
      ctx.beginPath();
      ctx.arc(point.x, point.y, radius + 4, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(166, 58, 43, 0.5)";
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 3]);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    if (node.pinned) {
      ctx.beginPath();
      ctx.arc(point.x + radius * 0.72, point.y - radius * 0.72, 2.1, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(166, 58, 43, 0.95)";
      ctx.fill();
    }

    const labelLimit = 36;
    const showLabel =
      node.type === "topic" ||
      selected ||
      hovered ||
      topMemoryIds.value.has(node.id);
    if (showLabel) {
      const topicRank = topicRankMap.value.get(node.id) ?? 99;
      if (node.type === "topic" && topicRank >= labelLimit && !selected && !hovered) {
        continue;
      }
      const label = truncateLabel(node.label, node.type === "topic" ? 14 : 20);
      ctx.font = `11px ${serifFont}`;
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.lineWidth = 3;
      ctx.strokeStyle = "rgba(243, 238, 227, 0.92)";
      ctx.strokeText(label, point.x, point.y + radius + 5);
      ctx.fillStyle = selected || hovered ? "#822a1f" : "rgba(76, 71, 61, 0.9)";
      ctx.fillText(label, point.x, point.y + radius + 5);
    }
  }
}

const topMemoryIds = computed(() => {
  const set = new Set<string>();
  const memories = graph.value.nodes
    .filter((node) => node.type === "memory")
    .sort(
      (left, right) =>
        right.importance * (0.3 + 0.7 * right.retention) -
        left.importance * (0.3 + 0.7 * left.retention),
    )
    .slice(0, 10);
  for (const node of memories) set.add(node.id);
  return set;
});

const topicRankMap = computed(() => {
  const map = new Map<string, number>();
  const topics = graph.value.nodes
    .filter((node) => node.type === "topic")
    .sort((left, right) => right.count - left.count);
  topics.forEach((node, index) => map.set(node.id, index));
  return map;
});

watch(signature, applyLayout, { immediate: true });

function resize(): void {
  const wrap = wrapEl.value;
  const canvas = canvasEl.value;
  if (!wrap || !canvas) return;
  const rect = wrap.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  size.width = Math.max(1, rect.width);
  size.height = Math.max(1, rect.height);
  canvas.width = Math.round(size.width * dpr);
  canvas.height = Math.round(size.height * dpr);
  context = canvas.getContext("2d");
  if (context) context.setTransform(dpr, 0, 0, dpr, 0, 0);
  draw();
}

function pick(clientX: number, clientY: number): string | null {
  const canvas = canvasEl.value;
  if (!canvas) return null;
  const rect = canvas.getBoundingClientRect();
  const x = clientX - rect.left;
  const y = clientY - rect.top;
  let best: { id: string; score: number } | null = null;
  for (const node of renderedNodes) {
    const distance = Math.hypot(node.x - x, node.y - y);
    if (distance > node.radius + 6) continue;
    const score = distance - node.depth * 0.5;
    if (!best || score < best.score) best = { id: node.id, score };
  }
  return best?.id ?? null;
}

function onPointerDown(event: PointerEvent): void {
  if (event.button !== 0) return;
  try {
    canvasEl.value?.setPointerCapture(event.pointerId);
  } catch {
    // 合成事件没有真实指针，忽略捕获失败
  }
  dragState = {
    startX: event.clientX,
    startY: event.clientY,
    yaw: camera.yaw,
    pitch: camera.pitch,
    moved: false,
  };
}

function onPointerMove(event: PointerEvent): void {
  if (dragState) {
    const dx = event.clientX - dragState.startX;
    const dy = event.clientY - dragState.startY;
    if (Math.abs(dx) > 3 || Math.abs(dy) > 3) dragState.moved = true;
    camera.yaw = dragState.yaw + dx * 0.008;
    camera.pitch = Math.max(-1.2, Math.min(1.2, dragState.pitch + dy * 0.008));
    draw();
    return;
  }
  const id = pick(event.clientX, event.clientY);
  if (id !== hoverId.value) {
    hoverId.value = id;
    draw();
  }
  const canvas = canvasEl.value;
  if (canvas) canvas.style.cursor = id ? "pointer" : "grab";
}

function onPointerUp(event: PointerEvent): void {
  const canvas = canvasEl.value;
  try {
    if (canvas?.hasPointerCapture(event.pointerId)) {
      canvas.releasePointerCapture(event.pointerId);
    }
  } catch {
    // 合成事件没有真实指针
  }
  if (!dragState) return;
  const wasClick = !dragState.moved;
  dragState = null;
  if (wasClick) {
    const id = pick(event.clientX, event.clientY);
    if (id) emit("select", id);
  }
}

function onWheel(event: WheelEvent): void {
  camera.distance = Math.max(1.8, Math.min(5.4, camera.distance + event.deltaY * 0.0016));
  draw();
}

function onPointerCancel(): void {
  dragState = null;
}

function resetView(): void {
  camera.yaw = 0.72;
  camera.pitch = -0.24;
  camera.distance = 3.1;
  draw();
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key === "r" && !event.metaKey && !event.ctrlKey) resetView();
}

onMounted(() => {
  resize();
  observer = new ResizeObserver(resize);
  if (wrapEl.value) observer.observe(wrapEl.value);
  window.addEventListener("keydown", onKeydown);
});

onBeforeUnmount(() => {
  observer?.disconnect();
  window.removeEventListener("keydown", onKeydown);
});

const nodeCount = computed(() => graph.value.nodes.length);
const edgeCount = computed(() => graph.value.edges.length);
</script>

<template>
  <div class="space-shell">
    <div class="space-bar">
      <div class="legend">
        <span v-for="kind in KIND_ORDER" :key="kind" class="legend-item">
          <span class="dot" :style="{ background: KIND_COLORS[kind] }"></span>
          {{ KIND_LABELS[kind] }}
        </span>
        <span class="legend-item"><span class="topic-dot"></span>主题</span>
      </div>
      <label class="toggle">
        <input v-model="includeForgotten" type="checkbox" />
        含淡忘
      </label>
      <button type="button" class="reset" @click="resetView">重置视角</button>
    </div>

    <div ref="wrapEl" class="canvas-wrap">
      <canvas
        ref="canvasEl"
        class="space-canvas"
        role="img"
        aria-label="长期记忆三维关系图，点击节点可打开编辑"
        @pointerdown="onPointerDown"
        @pointermove="onPointerMove"
        @pointerup="onPointerUp"
        @pointercancel="onPointerCancel"
        @wheel.prevent="onWheel"
        @dblclick="resetView"
      ></canvas>
      <p v-if="!nodeCount" class="space-empty">
        还没有可展示的记忆。先在「列表」里添加，或对话几轮后回来。
      </p>
      <div class="space-foot">
        <span>{{ nodeCount }} 节点 · {{ edgeCount }} 连线</span>
        <span>拖拽旋转 · 滚轮缩放 · 点击节点编辑（3D 只读巡览）</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.space-shell {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}

.space-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 14px;
  padding: 10px 0;
  border-bottom: 1px solid var(--line);
}

.legend {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
  flex: 1;
  font-size: 10px;
  color: var(--muted);
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
}

.topic-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: rgba(76, 71, 61, 0.45);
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
  min-height: 420px;
  margin-top: 4px;
  border: 1px solid var(--line);
  background:
    radial-gradient(circle at 50% 46%, rgba(255, 252, 245, 0.85), rgba(234, 227, 212, 0.3) 72%),
    rgba(234, 227, 212, 0.18);
  overflow: hidden;
}

.space-canvas {
  display: block;
  width: 100%;
  height: 100%;
  cursor: grab;
  touch-action: none;
}

.space-canvas:active {
  cursor: grabbing;
}

.space-empty {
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

.space-foot {
  position: absolute;
  left: 10px;
  right: 10px;
  bottom: 8px;
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 4px 12px;
  padding: 4px 8px;
  border: 1px solid var(--line);
  background: rgba(251, 248, 241, 0.82);
  font-family: var(--font-mono);
  font-size: 9px;
  color: var(--muted);
  pointer-events: none;
}

@media (max-width: 640px) {
  .space-foot {
    flex-direction: column;
  }

  .canvas-wrap {
    min-height: 360px;
  }
}
</style>