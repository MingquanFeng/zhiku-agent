<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { api } from "../services/api";
import { useAppStore } from "../stores/app";
import type { CardEvaluationOut, ReviewCard } from "../types/api";
import BaseModal from "./BaseModal.vue";

const app = useAppStore();
const planModalOpen = ref(false);
const goal = ref("");
const level = ref<"beginner" | "intermediate" | "advanced">("intermediate");
const creating = ref(false);
const onlyDueToday = ref(false);
const revealedCards = reactive<Record<number, boolean>>({});
const userAnswers = reactive<Record<number, string>>({});
const evaluatingCards = reactive<Record<number, boolean>>({});
const evalResults = reactive<Record<number, CardEvaluationOut>>({});

function isCardDue(card: ReviewCard): boolean {
  if (!card.next_review_at) return true;
  return new Date(card.next_review_at).getTime() <= Date.now() + 60_000;
}

const totalDueCount = computed(() => {
  let cnt = 0;
  for (const p of app.learningPlans) {
    for (const c of p.cards) {
      if (isCardDue(c)) cnt += 1;
    }
  }
  return cnt;
});

function visibleCards(cards: ReviewCard[]): ReviewCard[] {
  return onlyDueToday.value ? cards.filter(isCardDue) : cards;
}

async function runAiEvaluate(cardId: number) {
  const ans = (userAnswers[cardId] || "").trim();
  if (!ans) return;
  evaluatingCards[cardId] = true;
  try {
    evalResults[cardId] = await api.evaluateCardAnswer(cardId, ans);
    revealedCards[cardId] = true;
  } finally {
    evaluatingCards[cardId] = false;
  }
}

onMounted(() => {
  if (app.backendOnline) {
    void app.fetchLearningPlans();
  }
});

async function submitPlan() {
  if (!goal.value.trim() || app.selectedKbId === null) return;
  creating.value = true;
  try {
    await app.createLearningPlan(goal.value.trim(), level.value);
    goal.value = "";
    planModalOpen.value = false;
  } finally {
    creating.value = false;
  }
}
</script>

<template>
  <section class="workspace" aria-label="学习中心">
    <header class="ws-header">
      <div>
        <h1 class="ws-title">学习中心</h1>
        <p class="ws-subtitle">
          基于当前知识库（{{ app.selectedKb ? app.selectedKb.name : "未选择" }}）生成学习路线与间隔重复复习卡片
        </p>
      </div>
      <div class="quiz-actions">
        <button
          type="button"
          class="secondary-btn"
          :class="{ 'due-active': onlyDueToday }"
          @click="onlyDueToday = !onlyDueToday"
        >
          {{ onlyDueToday ? `仅看今日待复习 (${totalDueCount})` : `今日待复习 ${totalDueCount} 张（点击筛选）` }}
        </button>
        <button
          v-if="app.selectedKb"
          type="button"
          class="primary-btn"
          @click="planModalOpen = true"
        >
          <svg class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
            <path d="M12 5v14M5 12h14" />
          </svg>
          <span>生成学习计划</span>
        </button>
      </div>
    </header>

    <div class="ws-body">
      <article v-for="plan in app.learningPlans" :key="plan.id" class="card">
        <div class="card-head">
          <h2 class="card-title">{{ plan.goal }}</h2>
          <span class="meta-text">{{ plan.level }} · <span class="tabular-nums">{{ plan.items.length }}</span> 个知识点</span>
        </div>

        <ul class="items-list">
          <li v-for="item in plan.items" :key="item.id" class="item-row">
            <div>
              <div class="item-title">{{ item.title }}</div>
              <div class="item-summary">{{ item.summary }}</div>
            </div>
            <span class="mastery-pill tabular-nums" :class="item.status">
              {{ item.mastery_score }}% · {{ item.status }}
            </span>
          </li>
        </ul>

        <div v-if="plan.cards.length > 0" class="cards-section">
          <h3 class="sub-title">FSRS 间隔重复与主观题 AI 判卷</h3>
          <div v-for="card in visibleCards(plan.cards)" :key="card.id" class="quiz-card">
            <div class="card-head">
              <p class="quiz-q">{{ card.question }}</p>
              <span class="mastery-pill tabular-nums" :class="{ mastered: !isCardDue(card) }">
                {{ isCardDue(card) ? "今日待复习" : "已排期" }}
              </span>
            </div>

            <div class="answer-input-row">
              <input
                v-model="userAnswers[card.id]"
                type="text"
                class="free-answer-input"
                placeholder="先用自己的话输入作答，点击右侧 AI 判卷点评..."
                @keyup.enter="runAiEvaluate(card.id)"
              />
              <button
                type="button"
                class="secondary-btn"
                :disabled="evaluatingCards[card.id] || !(userAnswers[card.id] || '').trim()"
                @click="runAiEvaluate(card.id)"
              >
                {{ evaluatingCards[card.id] ? "判卷中..." : "AI 判卷" }}
              </button>
            </div>

            <div v-if="evalResults[card.id]" class="eval-feedback-box">
              <strong>AI 评分：{{ evalResults[card.id].score }} 分</strong>
              <span> · {{ evalResults[card.id].feedback }}</span>
            </div>

            <p v-if="revealedCards[card.id]" class="quiz-a">参考答案：{{ card.answer }}</p>
            <div class="quiz-actions">
              <button
                v-if="!revealedCards[card.id]"
                type="button"
                class="secondary-btn"
                @click="revealedCards[card.id] = true"
              >
                显示参考答案
              </button>
              <template v-else>
                <button
                  type="button"
                  class="secondary-btn"
                  @click="app.submitCardReview(card.id, false, 'again')"
                >
                  遗忘重来
                </button>
                <button
                  type="button"
                  class="secondary-btn"
                  @click="app.submitCardReview(card.id, true, 'hard')"
                >
                  吃力 (Hard)
                </button>
                <button
                  type="button"
                  class="primary-btn"
                  @click="app.submitCardReview(card.id, true, 'good')"
                >
                  良好掌握 (Good)
                </button>
                <button
                  type="button"
                  class="secondary-btn"
                  @click="app.submitCardReview(card.id, true, 'easy')"
                >
                  轻松秒答 (Easy)
                </button>
              </template>
              <span class="meta-text tabular-nums">
                已复习 {{ card.review_count }} 次（通过 {{ card.correct_count }} 次）
              </span>
            </div>
          </div>
          <p v-if="visibleCards(plan.cards).length === 0" class="meta-text">
            该计划今日到期卡片已全部复习完毕！
          </p>
        </div>
      </article>

      <div v-if="app.learningPlans.length === 0" class="empty-box">
        <p class="empty-state">暂无学习计划，点击右上角按钮输入学习目标自动提取知识点与复习卡片。</p>
        <button v-if="app.selectedKb" type="button" class="primary-btn" @click="planModalOpen = true">
          生成学习计划
        </button>
      </div>
    </div>

    <!-- 统一桌面级弹窗：生成学习计划 -->
    <BaseModal
      :open="planModalOpen"
      title="生成学习计划"
      :subtitle="app.selectedKb ? `基于「${app.selectedKb.name}」自动提取知识点与间隔重复复习卡` : ''"
      max-width="sm"
      :closeable="!creating"
      @close="planModalOpen = false"
    >
      <form id="new-plan-modal-form" class="plan-form" @submit.prevent="submitPlan">
        <div class="field">
          <label for="learn-goal">学习目标</label>
          <input id="learn-goal" v-model="goal" type="text" required placeholder="例如：掌握 LangGraph 状态持久化" />
        </div>
        <div class="field">
          <label for="learn-level">当前基础</label>
          <select id="learn-level" v-model="level">
            <option value="beginner">入门</option>
            <option value="intermediate">进阶</option>
            <option value="advanced">深入</option>
          </select>
        </div>
      </form>
      <template #footer>
        <button type="button" class="secondary-btn" :disabled="creating" @click="planModalOpen = false">
          取消
        </button>
        <button type="submit" form="new-plan-modal-form" class="primary-btn" :disabled="creating || !goal.trim()">
          {{ creating ? "生成中..." : "生成计划与复习卡片" }}
        </button>
      </template>
    </BaseModal>
  </section>
</template>

<style scoped>
.workspace {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-width: 0;
}

.ws-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-4);
  padding: var(--sp-5) var(--sp-6);
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border-subtle);
}

.ws-title {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
}

.ws-subtitle {
  margin: var(--sp-1) 0 0;
  font-size: 13px;
  color: var(--text-muted);
}

.ws-body {
  display: flex;
  flex-direction: column;
  gap: var(--sp-6);
  padding: var(--sp-5) var(--sp-6) var(--sp-6);
  overflow-y: auto;
  flex: 1;
}

.card {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
  padding: var(--sp-4);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-card);
}

.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
}

.card-title {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
}

.sub-title {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-secondary);
}

.plan-form {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
}

.field {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.field label {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
}

.field input,
.field select {
  height: 36px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
}

.field input:focus,
.field select:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.items-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.item-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--sp-3);
  padding: var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
}

.item-title {
  font-weight: 500;
  margin-bottom: var(--sp-1);
}

.item-summary {
  font-size: 12px;
  color: var(--text-secondary);
}

.mastery-pill {
  font-size: 12px;
  padding: 2px var(--sp-2);
  border-radius: 999px;
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  flex-shrink: 0;
}

.mastery-pill.mastered {
  background: var(--status-ok-bg);
  color: var(--status-ok-fg);
}

.cards-section {
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
}

.quiz-card {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  padding: var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
}

.quiz-q,
.quiz-a {
  margin: 0;
}

.quiz-a {
  padding-top: var(--sp-2);
  border-top: 1px dashed var(--border-subtle);
  color: var(--text-secondary);
}

.quiz-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--sp-2);
}

.primary-btn,
.secondary-btn {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
  height: 34px;
  padding: 0 var(--sp-3);
  border-radius: var(--radius-sm);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
}

.primary-btn {
  border: none;
  background: var(--accent);
  color: var(--accent-text);
}

.primary-btn:hover:not(:disabled) {
  background: var(--accent-hover);
}

.primary-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.secondary-btn {
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  color: var(--text-secondary);
}

.secondary-btn:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.meta-text {
  font-size: 12px;
  color: var(--text-muted);
}

.empty-box {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--sp-3);
  padding: var(--sp-8) 0;
}

.empty-state {
  margin: 0;
  text-align: center;
  color: var(--text-muted);
}

.icon-sm {
  width: 14px;
  height: 14px;
}

.due-active {
  border-color: var(--accent);
  color: var(--accent);
  background: var(--accent-soft);
}

.answer-input-row {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
}

.free-answer-input {
  flex: 1;
  height: 34px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  font-size: 13px;
}

.eval-feedback-box {
  padding: var(--sp-2) var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--accent-soft);
  color: var(--text-primary);
  font-size: 12px;
}
</style>
