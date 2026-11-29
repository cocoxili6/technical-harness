<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { rechargeStars } from "../lib/starsApi";
import type { StarsUser, StarsUserStats } from "../types";
import StarsAvatar from "./StarsAvatar.vue";

const props = defineProps<{
  user: StarsUser;
  stats: StarsUserStats;
  priceCents: number;
  tiers: number[];
}>();

const emit = defineEmits<{
  (e: "close"): void;
  (e: "updated", stats: StarsUserStats): void;
}>();

const current = ref<StarsUserStats>({ ...props.stats });
const busy = ref(0);
const error = ref("");
const notice = ref("");

const repliesLeft = computed(() => {
  if (!props.priceCents) return 0;
  return Math.floor(current.value.balance_cents / props.priceCents);
});

function money(cents: number): string {
  return (cents / 100).toFixed(2);
}

async function recharge(amount: number): Promise<void> {
  if (busy.value) return;
  busy.value = amount;
  error.value = "";
  notice.value = "";
  try {
    const payload = await rechargeStars(amount);
    current.value = payload.stats;
    notice.value = `充值成功，当前余额 ¥${money(payload.stats.balance_cents)}。`;
    emit("updated", payload.stats);
  } catch (err) {
    error.value = err instanceof Error ? err.message : "充值失败，请重试。";
  } finally {
    busy.value = 0;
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
    <div class="stars-modal" role="dialog" aria-modal="true" aria-label="会员中心">
      <header class="modal-head">
        <div>
          <div class="modal-kicker">MEMBER CENTER</div>
          <h2>会员中心</h2>
        </div>
        <button class="icon-btn" type="button" aria-label="关闭" @click="emit('close')">
          ×
        </button>
      </header>

      <div class="member-card">
        <StarsAvatar :name="user.nickname" :member="current.is_member" size="lg" />
        <div class="member-id">
          <strong>{{ user.nickname }}</strong>
          <span>{{ user.affiliation || "未填写单位" }}</span>
          <span class="member-no">
            {{ current.is_member ? `会员 M-${String(user.id).padStart(4, "0")}` : "尚未入会" }}
          </span>
        </div>
        <div class="balance-box">
          <span class="balance-label">账户余额</span>
          <strong>¥{{ money(current.balance_cents) }}</strong>
          <span class="balance-sub">
            {{
              current.is_member
                ? `每次发言 ¥${money(priceCents)} · 可发言 ${repliesLeft} 次`
                : `入会后按次计费，每次发言 ¥${money(priceCents)}`
            }}
          </span>
        </div>
      </div>

      <div class="tiers">
        <button
          v-for="tier in tiers"
          :key="tier"
          type="button"
          class="tier"
          :disabled="busy > 0"
          @click="recharge(tier)"
        >
          <span class="tier-amount">¥{{ money(tier) }}</span>
          <span class="tier-sub">
            {{
              Math.floor((current.balance_cents + tier) / priceCents)
            }} 次发言
          </span>
          <span v-if="busy === tier" class="tier-busy">处理中…</span>
        </button>
      </div>

      <p v-if="notice" class="modal-ok">{{ notice }}</p>
      <p v-if="error" class="modal-error">{{ error }}</p>

      <p class="modal-note">
        站内模拟充值，不产生真实扣款。余额仅用于本刊学术沙龙按次计费；每次向值班编辑发言扣费一次，
        调用失败会自动退回。
      </p>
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
  width: min(480px, 100%);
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
  letter-spacing: 0.04em;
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

.member-card {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 14px;
  margin-top: 16px;
  padding: 16px;
  border: 1px solid var(--line);
  background: rgba(251, 248, 241, 0.55);
}

.member-id {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 3px;
  min-width: 140px;
}

.member-id strong {
  font-family: var(--font-serif);
  font-size: 16px;
  font-weight: 600;
}

.member-id span {
  font-size: 10.5px;
  color: var(--muted);
}

.member-id .member-no {
  font-family: var(--font-mono);
  font-size: 8.5px;
  letter-spacing: 0.1em;
  color: #b4842b;
}

.balance-box {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 130px;
  padding-left: 14px;
  border-left: 1px solid var(--line);
}

.balance-label {
  font-family: var(--font-mono);
  font-size: 8.5px;
  letter-spacing: 0.1em;
  color: var(--muted);
}

.balance-box strong {
  font-family: var(--font-serif);
  font-size: 24px;
  font-weight: 600;
}

.balance-sub {
  font-size: 9.5px;
  color: var(--muted);
}

.tiers {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
  margin-top: 16px;
}

.tier {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 12px 8px;
  border: 1px solid var(--line-strong);
  background: transparent;
  text-align: center;
  transition:
    border-color 150ms ease,
    background-color 150ms ease;
}

.tier:hover:not(:disabled) {
  border-color: var(--accent);
  background: rgba(166, 58, 43, 0.05);
}

.tier:disabled {
  cursor: default;
  opacity: 0.6;
}

.tier-amount {
  font-family: var(--font-serif);
  font-size: 18px;
  font-weight: 600;
  color: var(--ink);
}

.tier-sub {
  font-family: var(--font-mono);
  font-size: 8.5px;
  letter-spacing: 0.06em;
  color: var(--muted);
}

.tier-busy {
  font-size: 9px;
  color: var(--accent);
}

.modal-ok {
  margin: 12px 0 0;
  padding: 8px 10px;
  border-left: 2px solid var(--ok);
  background: rgba(92, 107, 69, 0.08);
  font-size: 11.5px;
  color: #4a5737;
}

.modal-error {
  margin: 12px 0 0;
  padding: 8px 10px;
  border-left: 2px solid var(--danger);
  background: rgba(158, 47, 36, 0.06);
  font-size: 11.5px;
  color: var(--danger);
}

.modal-note {
  margin: 14px 0 0;
  font-size: 10.5px;
  line-height: 1.75;
  color: var(--muted);
}

@media (max-width: 520px) {
  .stars-mask {
    padding: 12px;
  }

  .stars-modal {
    padding: 20px 18px 18px;
  }

  .member-card {
    align-items: flex-start;
  }

  .balance-box {
    width: 100%;
    padding: 10px 0 0;
    border-left: 0;
    border-top: 1px solid var(--line);
  }
}
</style>