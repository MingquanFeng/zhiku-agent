<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { useAppStore } from "../stores/app";

const app = useAppStore();
const goal = ref("");
const level = ref<"beginner" | "intermediate" | "advanced">("intermediate");
const creating = ref(false);
const revealedCards = reactive<Record<number, boolean>>({});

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
    </header>

    <div class="ws-body">
      <form v-if="app.selectedKb" class="card plan-form" @submit.prevent="submitPlan">
        <h2 class="card-title">生成学习计划</h2>
        <div class="fields-row">
          <div class="field field-grow">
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
        </div>
        <div>
          <button type="submit" class="primary-btn" :disabled="creating">
            {{ creating ? "生成中..." : "生成计划与复习卡片" }}
          </button>
        </div>
      </form>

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
          <h3 class="sub-title">知识复习卡片</h3>
          <div v-for="card in plan.cards" :key="card.id" class="quiz-card">
            <p class="quiz-q">{{ card.question }}</p>
            <p v-if="revealedCards[card.id]" class="quiz-a">{{ card.answer }}</p>
            <div class="quiz-actions">
              <button
                v-if="!revealedCards[card.id]"
                type="button"
                class="secondary-btn"
                @click="revealedCards[card.id] = true"
              >
                查看参考答案
              </button>
              <template v-else>
                <button type="button" class="primary-btn" @click="app.submitCardReview(card.id, true)">
                  已掌握（+40%）
                </button>
                <button type="button" class="secondary-btn" @click="app.submitCardReview(card.id, false)">
                  需再复习
                </button>
              </template>
              <span class="meta-text tabular-nums">
                已复习 {{ card.review_count }} 次（答对 {{ card.correct_count }} 次）
              </span>
            </div>
          </div>
        </div>
      </article>

      <p v-if="app.learningPlans.length === 0" class="empty-state">
        暂无学习计划，可在上方输入学习目标自动提取知识点与复习卡片。
      </p>
    </div>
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
  padding: var(--sp-5) var(--sp-6);
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border-subtle);
}

.ws-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}

.ws-subtitle {
  margin: var(--sp-1) 0 0;
  font-size: 12px;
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
}

.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
}

.card-title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}

.sub-title {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-secondary);
}

.fields-row {
  display: flex;
  gap: var(--sp-3);
  flex-wrap: wrap;
}

.field {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.field-grow {
  flex: 1;
  min-width: 220px;
}

.field label {
  font-size: 12px;
  color: var(--text-secondary);
}

.field input,
.field select {
  height: 36px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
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
  height: 32px;
  padding: 0 var(--sp-3);
  border-radius: var(--radius-sm);
  font-size: 13px;
  cursor: pointer;
}

.primary-btn {
  border: none;
  background: var(--accent);
  color: var(--accent-text);
}

.secondary-btn {
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
}

.meta-text {
  font-size: 12px;
  color: var(--text-muted);
}

.empty-state {
  margin: 0;
  padding: var(--sp-8) 0;
  text-align: center;
  color: var(--text-muted);
}
</style>
