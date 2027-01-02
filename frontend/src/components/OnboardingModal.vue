<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useAppStore } from "../stores/app";
import BaseModal from "./BaseModal.vue";

const props = defineProps<{
  open: boolean;
}>();

const emit = defineEmits<{
  close: [];
}>();

const app = useAppStore();
const step = ref(0);

interface OnboardingStep {
  badge: string;
  title: string;
  desc: string;
  chips: string[];
}

const steps: OnboardingStep[] = [
  {
    badge: "第 1 步 / 共 3 步",
    title: "你的本地优先个人知识库",
    desc: "支持导入 PDF、Word、Markdown、网页与图片 OCR，也可绑定本地文件夹自动增量同步。所有检索默认在本地完成，并可为敏感库开启「纯本地隐私锁」。",
    chips: ["PDF / Word / MD / OCR", "本地混合检索", "纯本地隐私锁"],
  },
  {
    badge: "第 2 步 / 共 3 步",
    title: "有理有据，每句话直达原文",
    desc: "在底部输入框自由切换「快速回答 / 深度研究」，点击「定向文档」锁定核心信源；回答附带 [1] 引用编号，右侧一键高亮原文段落或预览 PDF 原页。",
    chips: ["快速回答 / 深度研究", "@定向文档", "原文高亮与 PDF 原页"],
  },
  {
    badge: "第 3 步 / 共 3 步",
    title: "从阅读到沉淀：笔记、图谱与复习",
    desc: "满意的回答可一键「存为知识笔记」，用 [[双链]] 与知识图谱串联概念，支持 AI 简报 / 导图 / 双人播客生成，以及学习中心 FSRS 科学间隔复习。",
    chips: ["[[双链]] 知识笔记", "AI 播客 / 导图", "FSRS 间隔复习"],
  },
];

const current = computed(() => steps[step.value]);
const isLast = computed(() => step.value === steps.length - 1);

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) step.value = 0;
  },
);

function finish() {
  localStorage.setItem("zhiku-onboarding-done", "1");
  emit("close");
  if (app.knowledgeBases.length === 0) {
    app.triggerCreateKb();
  }
}

function skip() {
  localStorage.setItem("zhiku-onboarding-done", "1");
  emit("close");
}

function next() {
  if (!isLast.value) {
    step.value += 1;
  } else {
    finish();
  }
}
</script>

<template>
  <BaseModal
    :open="open"
    title="欢迎使用知库"
    subtitle="3 步快速了解本地知识库的核心工作流"
    max-width="md"
    @close="skip"
  >
    <div class="ob-body">
      <div class="ob-visual">
        <div class="ob-step-badge tabular-nums">{{ current.badge }}</div>

        <div class="ob-diagram" aria-hidden="true">
          <!-- 第 1 步图示：文档 -> 本地引擎 -> 知识库 -->
          <template v-if="step === 0">
            <div class="ob-node">
              <svg class="icon-md" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75">
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                <path d="M14 2v6h6M16 13H8M16 17H8" />
              </svg>
              <span>本地资料</span>
            </div>
            <svg class="ob-arrow" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75">
              <path d="M5 12h14M13 6l6 6-6 6" />
            </svg>
            <div class="ob-node accent">
              <svg class="icon-md" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75">
                <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
                <path d="M9 12l2 2 4-4" />
              </svg>
              <span>本地检索与隐私锁</span>
            </div>
          </template>

          <!-- 第 2 步图示：提问引用 [1] <-> 原文高亮 -->
          <template v-else-if="step === 1">
            <div class="ob-node">
              <svg class="icon-md" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75">
                <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
              </svg>
              <span>回答结论 [1]</span>
            </div>
            <svg class="ob-arrow" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75">
              <path d="M5 12h14M13 6l6 6-6 6" />
            </svg>
            <div class="ob-node accent">
              <svg class="icon-md" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75">
                <path d="M2 5.5A2.5 2.5 0 0 1 4.5 3H10a2 2 0 0 1 2 2v14a2 2 0 0 0-2-2H4.5A2.5 2.5 0 0 1 2 14.5z" />
                <path d="M22 5.5A2.5 2.5 0 0 0 19.5 3H14a2 2 0 0 0-2 2v14a2 2 0 0 1 2-2h5.5a2.5 2.5 0 0 0 2.5-2.5z" />
              </svg>
              <span>原文高亮 / PDF 原页</span>
            </div>
          </template>

          <!-- 第 3 步图示：笔记 + 图谱 + 复习 -->
          <template v-else>
            <div class="ob-node">
              <svg class="icon-md" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75">
                <circle cx="12" cy="12" r="2.5" />
                <circle cx="5" cy="7" r="2" />
                <circle cx="19" cy="7" r="2" />
                <circle cx="12" cy="19" r="2" />
                <path d="M9.8 10.6L6.7 8.2M14.2 10.6l3.1-2.4M12 14.5V17" />
              </svg>
              <span>双链笔记与图谱</span>
            </div>
            <svg class="ob-arrow" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75">
              <path d="M5 12h14M13 6l6 6-6 6" />
            </svg>
            <div class="ob-node accent">
              <svg class="icon-md" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75">
                <path d="M22 10v6M2 10l10-5 10 5-10 5z" />
                <path d="M6 12v5c3 3 9 3 12 0v-5" />
              </svg>
              <span>AI 播客与科学复习</span>
            </div>
          </template>
        </div>

        <div class="ob-chips">
          <span v-for="chip in current.chips" :key="chip" class="ob-chip">{{ chip }}</span>
        </div>
      </div>

      <div class="ob-copy">
        <h3 class="ob-step-title">{{ current.title }}</h3>
        <p class="ob-step-desc">{{ current.desc }}</p>
      </div>
    </div>

    <template #footer>
      <div class="ob-footer">
        <div class="ob-dots" role="tablist" aria-label="引导步骤">
          <button
            v-for="(item, idx) in steps"
            :key="item.title"
            type="button"
            role="tab"
            :aria-selected="idx === step"
            :aria-label="`切换到第 ${idx + 1} 步`"
            class="ob-dot"
            :class="{ active: idx === step }"
            @click="step = idx"
          />
        </div>

        <div class="ob-actions">
          <button type="button" class="ob-ghost-btn" @click="skip">跳过</button>
          <button v-if="step > 0" type="button" class="ob-secondary-btn" @click="step -= 1">
            上一步
          </button>
          <button type="button" class="ob-primary-btn" @click="next">
            {{ isLast ? (app.knowledgeBases.length === 0 ? "创建第一个知识库" : "立即开始") : "下一步" }}
          </button>
        </div>
      </div>
    </template>
  </BaseModal>
</template>

<style scoped>
.ob-body {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
}

.ob-visual {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--sp-4);
  padding: var(--sp-5) var(--sp-4);
  border-radius: var(--radius-md);
  background: var(--hero-bg);
  border: 1px solid var(--hero-border);
}

.ob-step-badge {
  padding: 2px var(--sp-3);
  border-radius: 999px;
  background: var(--hero-pill-bg);
  border: 1px solid var(--border-subtle);
  color: var(--accent);
  font-size: 12px;
  font-weight: 600;
}

.ob-diagram {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--sp-3);
  flex-wrap: wrap;
}

.ob-node {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-2);
  padding: var(--sp-2) var(--sp-3);
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  color: var(--text-primary);
  font-size: 13px;
  font-weight: 500;
  box-shadow: var(--shadow-card);
}

.ob-node.accent {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--accent-text);
}

.ob-arrow {
  width: 18px;
  height: 18px;
  color: var(--accent);
  flex-shrink: 0;
}

.ob-chips {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: var(--sp-2);
}

.ob-chip {
  padding: 2px var(--sp-2);
  border-radius: 999px;
  background: var(--hero-pill-bg);
  border: 1px solid var(--border-subtle);
  color: var(--text-secondary);
  font-size: 12px;
}

.ob-copy {
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
}

.ob-step-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--text-primary);
}

.ob-step-desc {
  margin: 0;
  font-size: 13px;
  line-height: 1.65;
  color: var(--text-secondary);
}

.ob-footer {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
}

.ob-dots {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
}

.ob-dot {
  width: 8px;
  height: 8px;
  padding: 0;
  border: none;
  border-radius: 999px;
  background: var(--border-strong);
  cursor: pointer;
  transition: width var(--transition-fast), background var(--transition-fast);
}

.ob-dot.active {
  width: 20px;
  background: var(--accent);
}

.ob-actions {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
}

.ob-ghost-btn,
.ob-secondary-btn,
.ob-primary-btn {
  height: 34px;
  padding: 0 var(--sp-3);
  border-radius: 999px;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: background var(--transition-fast), border-color var(--transition-fast), color var(--transition-fast);
}

.ob-ghost-btn {
  border: none;
  background: transparent;
  color: var(--text-muted);
}

.ob-ghost-btn:hover {
  color: var(--text-primary);
}

.ob-secondary-btn {
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  color: var(--text-secondary);
}

.ob-secondary-btn:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.ob-primary-btn {
  padding: 0 var(--sp-4);
  border: none;
  background: var(--accent);
  color: var(--accent-text);
}

.ob-primary-btn:hover {
  background: var(--accent-hover);
}

.icon-md {
  width: 16px;
  height: 16px;
  flex-shrink: 0;
}
</style>
