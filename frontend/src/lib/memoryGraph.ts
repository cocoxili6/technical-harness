import type {
  MemoryItem,
  MemoryLinkType,
  MemorySnapshot,
  MemoryTopic,
} from "../types";

export const KIND_ORDER = [
  "interest",
  "goal",
  "progress",
  "fact",
  "background",
  "preference",
] as const;

export const KIND_LABELS: Record<string, string> = {
  interest: "兴趣",
  background: "背景",
  goal: "目标",
  preference: "偏好",
  progress: "进展",
  fact: "事实",
};

export const KIND_COLORS: Record<string, string> = {
  interest: "#a63a2b",
  goal: "#b4842b",
  progress: "#3f6b7a",
  fact: "#7a7263",
  background: "#5c6b45",
  preference: "#6c5b8c",
};

export const LINK_LABELS: Record<MemoryLinkType, string> = {
  about: "属于",
  related: "相关",
  supersedes: "替代",
};

export const LINK_ORDER: MemoryLinkType[] = ["about", "related", "supersedes"];

export interface GraphNode {
  id: string;
  type: "memory" | "topic";
  label: string;
  kind: string;
  importance: number;
  retention: number;
  forgotten: boolean;
  pinned: boolean;
  count: number;
  source: string;
  text: string;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  type: MemoryLinkType;
}

export interface GraphData {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface GraphFilters {
  kinds: Set<string>;
  includeForgotten: boolean;
}

export function memoryNode(item: MemoryItem): GraphNode {
  return {
    id: item.id,
    type: "memory",
    label: item.text,
    kind: item.kind,
    importance: item.importance,
    retention: item.retention,
    forgotten: item.forgotten,
    pinned: item.pinned,
    count: 0,
    source: item.source,
    text: item.text,
  };
}

export function topicNode(topic: MemoryTopic): GraphNode {
  return {
    id: topic.id,
    type: "topic",
    label: topic.name,
    kind: "topic",
    importance: 0,
    retention: 1,
    forgotten: false,
    pinned: false,
    count: topic.count,
    source: topic.source,
    text: topic.name,
  };
}

export function buildGraph(
  snapshot: MemorySnapshot,
  filters: GraphFilters,
): GraphData {
  const memories = snapshot.items.filter(
    (item) =>
      filters.kinds.has(item.kind) &&
      (filters.includeForgotten || !item.forgotten),
  );
  const visibleMemoryIds = new Set(memories.map((item) => item.id));
  const links = snapshot.links.filter((link) => {
    if (link.type === "about") {
      return visibleMemoryIds.has(link.source);
    }
    if (link.type === "supersedes") {
      return visibleMemoryIds.has(link.source) && visibleMemoryIds.has(link.target);
    }
    return true;
  });
  const usedTopicIds = new Set<string>();
  for (const link of links) {
    if (link.type === "about" || link.type === "related") {
      usedTopicIds.add(link.source);
      usedTopicIds.add(link.target);
    }
  }
  const topics = snapshot.topics.filter(
    (topic) => topic.source === "manual" || usedTopicIds.has(topic.id),
  );
  const visibleTopicIds = new Set(topics.map((topic) => topic.id));
  const edges = links.filter((link) => {
    if (link.type === "related") {
      return visibleTopicIds.has(link.source) && visibleTopicIds.has(link.target);
    }
    if (link.type === "about") {
      return visibleMemoryIds.has(link.source) && visibleTopicIds.has(link.target);
    }
    return visibleMemoryIds.has(link.source) && visibleMemoryIds.has(link.target);
  });

  return {
    nodes: [
      ...memories.map(memoryNode),
      ...topics.map(topicNode),
    ],
    edges: edges.map((link) => ({
      id: link.id,
      source: link.source,
      target: link.target,
      type: link.type,
    })),
  };
}

export interface Vec3 {
  x: number;
  y: number;
  z: number;
}

function hashSeed(id: string): number {
  let hash = 2166136261;
  for (let index = 0; index < id.length; index += 1) {
    hash ^= id.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0) / 4294967295;
}

export function graphSignature(data: GraphData, dims: number): string {
  const nodes = [...data.nodes].map((node) => node.id).sort();
  const edges = [...data.edges]
    .map((edge) => `${edge.id}:${edge.type}`)
    .sort();
  return `${dims}|${nodes.join(",")}|${edges.join(",")}`;
}

/**
 * 确定性力导向布局：分离度、边弹簧、向心引力，跑固定轮数后冻结。
 * 坐标归一化到 [-0.92, 0.92]，渲染层再映射到像素/相机。
 */
export function computeLayout(
  data: GraphData,
  dims: 2 | 3,
  iterations = 220,
): Map<string, Vec3> {
  const nodes = data.nodes;
  const count = nodes.length;
  const result = new Map<string, Vec3>();
  if (!count) return result;

  const index = new Map<string, number>();
  nodes.forEach((node, position) => index.set(node.id, position));

  const xs = new Float64Array(count);
  const ys = new Float64Array(count);
  const zs = new Float64Array(count);
  const topicNodes = nodes.filter((node) => node.type === "topic");
  const topicPosition = new Map<string, Vec3>();
  const golden = Math.PI * (3 - Math.sqrt(5));

  topicNodes.forEach((node, position) => {
    const share = topicNodes.length === 1 ? 0.5 : (position + 0.5) / topicNodes.length;
    let point: Vec3;
    if (dims === 2) {
      const angle = share * Math.PI * 2 + 0.35;
      point = { x: Math.cos(angle) * 0.46, y: Math.sin(angle) * 0.46, z: 0 };
    } else {
      const y = 1 - 2 * share;
      const radius = Math.sqrt(Math.max(0, 1 - y * y));
      const theta = golden * position;
      point = {
        x: Math.cos(theta) * radius * 0.5,
        y: y * 0.5,
        z: Math.sin(theta) * radius * 0.5,
      };
    }
    topicPosition.set(node.id, point);
  });

  const primaryTopic = new Map<string, string>();
  for (const edge of data.edges) {
    if (edge.type === "about" && !primaryTopic.has(edge.source)) {
      primaryTopic.set(edge.source, edge.target);
    }
  }

  nodes.forEach((node, position) => {
    const seed = hashSeed(node.id);
    if (node.type === "topic") {
      const point = topicPosition.get(node.id)!;
      xs[position] = point.x;
      ys[position] = point.y;
      zs[position] = point.z;
      return;
    }
    const topicId = primaryTopic.get(node.id);
    const base = topicId ? topicPosition.get(topicId) : undefined;
    if (dims === 2) {
      if (base) {
        const anchor = Math.atan2(base.y, base.x);
        const angle = anchor + (seed - 0.5) * 0.9;
        const distance = 0.58 + seed * 0.2;
        xs[position] = Math.cos(angle) * distance;
        ys[position] = Math.sin(angle) * distance;
      } else {
        const angle = seed * Math.PI * 2;
        const distance = 0.88 + seed * 0.1;
        xs[position] = Math.cos(angle) * distance;
        ys[position] = Math.sin(angle) * distance;
      }
      zs[position] = 0;
      return;
    }
    if (base) {
      const theta = seed * Math.PI * 2;
      const phi = Math.acos(2 * seed - 1);
      const spread = 0.3 + seed * 0.16;
      xs[position] = base.x * 0.55 + Math.sin(phi) * Math.cos(theta) * spread;
      ys[position] = base.y * 0.55 + Math.cos(phi) * spread;
      zs[position] = base.z * 0.55 + Math.sin(phi) * Math.sin(theta) * spread;
    } else {
      const theta = seed * Math.PI * 2;
      const phi = Math.acos(2 * seed - 1);
      const distance = 0.85 + seed * 0.12;
      xs[position] = Math.sin(phi) * Math.cos(theta) * distance;
      ys[position] = Math.cos(phi) * distance;
      zs[position] = Math.sin(phi) * Math.sin(theta) * distance;
    }
  });

  const resolved = data.edges
    .map((edge) => ({
      source: index.get(edge.source),
      target: index.get(edge.target),
      type: edge.type,
    }))
    .filter(
      (edge): edge is { source: number; target: number; type: MemoryLinkType } =>
        edge.source !== undefined && edge.target !== undefined,
    );

  const forcesX = new Float64Array(count);
  const forcesY = new Float64Array(count);
  const forcesZ = new Float64Array(count);
  const isTopic = nodes.map((node) => node.type === "topic");
  const ideaLength = dims === 2 ? 0.24 : 0.27;
  const cutoff = 0.62;

  for (let iteration = 0; iteration < iterations; iteration += 1) {
    forcesX.fill(0);
    forcesY.fill(0);
    forcesZ.fill(0);

    for (let left = 0; left < count; left += 1) {
      for (let right = left + 1; right < count; right += 1) {
        const dx = xs[right] - xs[left];
        const dy = ys[right] - ys[left];
        const dz = dims === 3 ? zs[right] - zs[left] : 0;
        const squared = dx * dx + dy * dy + dz * dz;
        if (squared < 1e-8 || squared > cutoff * cutoff) continue;
        const distance = Math.sqrt(squared);
        const force = Math.min(0.018, 0.0015 / (squared + 0.0006));
        const fx = (dx / distance) * force;
        const fy = (dy / distance) * force;
        const fz = (dz / distance) * force;
        forcesX[left] -= fx;
        forcesY[left] -= fy;
        forcesZ[left] -= fz;
        forcesX[right] += fx;
        forcesY[right] += fy;
        forcesZ[right] += fz;
      }
    }

    for (const edge of resolved) {
      const dx = xs[edge.target] - xs[edge.source];
      const dy = ys[edge.target] - ys[edge.source];
      const dz = dims === 3 ? zs[edge.target] - zs[edge.source] : 0;
      const distance = Math.sqrt(dx * dx + dy * dy + dz * dz) || 0.0001;
      const goal = edge.type === "about" ? ideaLength : ideaLength * 1.25;
      const strength = edge.type === "about" ? 0.06 : edge.type === "supersedes" ? 0.02 : 0.045;
      const pull = (distance - goal) * strength;
      const ux = (dx / distance) * pull;
      const uy = (dy / distance) * pull;
      const uz = (dz / distance) * pull;
      const sourceMass = isTopic[edge.source] ? 1.7 : 1;
      const targetMass = isTopic[edge.target] ? 1.7 : 1;
      forcesX[edge.source] += ux / sourceMass;
      forcesY[edge.source] += uy / sourceMass;
      forcesZ[edge.source] += uz / sourceMass;
      forcesX[edge.target] -= ux / targetMass;
      forcesY[edge.target] -= uy / targetMass;
      forcesZ[edge.target] -= uz / targetMass;
    }

    const cooling = 1 - (iteration / iterations) * 0.78;
    for (let position = 0; position < count; position += 1) {
      const gravity = isTopic[position] ? 0.05 : 0.02;
      forcesX[position] -= xs[position] * gravity;
      forcesY[position] -= ys[position] * gravity;
      if (dims === 3) forcesZ[position] -= zs[position] * gravity;
      const step = 0.55 * cooling;
      xs[position] += Math.max(-0.03, Math.min(0.03, forcesX[position] * step));
      ys[position] += Math.max(-0.03, Math.min(0.03, forcesY[position] * step));
      if (dims === 3) {
        zs[position] += Math.max(-0.03, Math.min(0.03, forcesZ[position] * step));
      }
    }
  }

  let centerX = 0;
  let centerY = 0;
  let centerZ = 0;
  for (let position = 0; position < count; position += 1) {
    centerX += xs[position];
    centerY += ys[position];
    centerZ += zs[position];
  }
  centerX /= count;
  centerY /= count;
  centerZ /= count;

  let extent = 0.0001;
  for (let position = 0; position < count; position += 1) {
    xs[position] -= centerX;
    ys[position] -= centerY;
    if (dims === 3) zs[position] -= centerZ;
    extent = Math.max(
      extent,
      Math.abs(xs[position]),
      Math.abs(ys[position]),
      dims === 3 ? Math.abs(zs[position]) : 0,
    );
  }
  const scale = Math.min(1, 0.92 / extent);

  nodes.forEach((node, position) => {
    result.set(node.id, {
      x: xs[position] * scale,
      y: ys[position] * scale,
      z: dims === 3 ? zs[position] * scale : 0,
    });
  });
  return result;
}

export function isConnectValid(
  type: MemoryLinkType,
  source: GraphNode | undefined,
  target: GraphNode | undefined,
): boolean {
  if (!source || !target || source.id === target.id) return false;
  if (type === "about") return source.type === "memory" && target.type === "topic";
  if (type === "related") return source.type === "topic" && target.type === "topic";
  return source.type === "memory" && target.type === "memory";
}

export function truncateLabel(text: string, limit = 24): string {
  const clean = text.replace(/\s+/g, " ").trim();
  return clean.length > limit ? `${clean.slice(0, limit)}…` : clean;
}