<script setup lang="ts">
import { computed } from "vue";

const props = withDefaults(
  defineProps<{
    name: string;
    ai?: boolean;
    member?: boolean;
    size?: "sm" | "md" | "lg";
  }>(),
  { ai: false, member: false, size: "md" },
);

const palette = [
  "#a63a2b",
  "#5c6b45",
  "#8a5a22",
  "#4f5b6b",
  "#7a4a5e",
  "#3f5f5a",
];

const initial = computed(() => {
  if (props.ai) return "编";
  const trimmed = props.name.trim();
  return trimmed ? Array.from(trimmed)[0] : "学";
});

const tone = computed(() => {
  if (props.ai) return "var(--ink)";
  let hash = 0;
  for (const char of props.name) {
    hash = (hash * 31 + (char.codePointAt(0) ?? 0)) % 9973;
  }
  return palette[Math.abs(hash) % palette.length];
});
</script>

<template>
  <span
    class="stars-avatar"
    :class="[size, { ai, member }]"
    :style="{ '--avatar-tone': tone }"
    aria-hidden="true"
  >
    <span class="avatar-initial">{{ initial }}</span>
    <span v-if="ai" class="avatar-tag">AI</span>
    <span v-else-if="member" class="avatar-tag member">★</span>
  </span>
</template>

<style scoped>
.stars-avatar {
  position: relative;
  display: inline-grid;
  flex: 0 0 auto;
  place-items: center;
  width: 34px;
  height: 34px;
  background: var(--avatar-tone);
  color: #fbf8f1;
  font-family: var(--font-serif);
  box-shadow: inset 0 0 0 1px rgba(251, 248, 241, 0.25);
  transform: rotate(-2deg);
}

.stars-avatar.sm {
  width: 24px;
  height: 24px;
  font-size: 12px;
}

.stars-avatar.md {
  font-size: 16px;
}

.stars-avatar.lg {
  width: 46px;
  height: 46px;
  font-size: 22px;
}

.avatar-initial {
  line-height: 1;
}

.avatar-tag {
  position: absolute;
  right: -4px;
  bottom: -4px;
  padding: 0 2px;
  border: 1px solid var(--line-strong);
  background: var(--surface);
  color: var(--accent);
  font-family: var(--font-mono);
  font-size: 6.5px;
  line-height: 1.4;
  letter-spacing: 0.02em;
  transform: rotate(3deg);
}

.avatar-tag.member {
  color: #b4842b;
  font-size: 7px;
}

.stars-avatar.ai {
  transform: rotate(2deg);
}
</style>