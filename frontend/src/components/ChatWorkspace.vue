<script setup lang="ts">
import { computed, ref } from "vue";
import { useAppStore } from "../stores/app";
import { downloadMarkdown } from "../utils/exportMd";
import { renderMarkdown } from "../utils/markdown";
import BaseModal from "./BaseModal.vue";

const app = useAppStore();
const inputQuery = ref("");
const historyModalOpen = ref(false);
const scopePopoverOpen = ref(false);
const docPinOpen = ref(false);

interface QuickStartCard {
  id: string;
  title: string;
  desc: string;
  prompt: string;
  tone: "blue" | "purple" | "teal" | "amber";
}

const quickStartCards: QuickStartCard[] = [
  {
    id: "overview",
    title: "梳理知识脉络",
    desc: "总结当前知识库的核心内容",
    prompt: "总结当前知识库的核心脉络",
    tone: "blue",
  },
  {
    id: "concepts",
    title: "提取关键概念",
    desc: "整理重要知识点和思想",
    prompt: "整理其中最关键的概念与要点",
    tone: "purple",
  },
  {
    id: "compare",
    title: "对比不同观点",
    desc: "发现不同文档中的联系",
    prompt: "查找并对比不同文档中的相关观点",
    tone: "teal",
  },
  {
    id: "locate",
    title: "精准查找资料",
    desc: "根据问题查找原文依据",
    prompt: "列出本知识库中最值得精读的原文片段与依据",
    tone: "amber",
  },
];

const quickNewChatPrompts = [
  "总结当前知识库的核心脉络",
  "对比不同文档中的相关观点",
  "查找最值得精读的原文依据",
];

const isCenteredNewChat = computed(() => app.chatTurns.length === 0 && !app.isHomeView);

function usePrompt(text: string) {
  inputQuery.value = text;
  void send();
}

function exportTurnMarkdown(turn: (typeof app.chatTurns)[number]) {
  const answer = turn.run?.answer || "";
  if (!answer) return;
  const lines: string[] = [`# ${turn.query}`, "", answer];
  if (turn.run?.citations?.length) {
    lines.push("", "## 引用来源", "");
    for (const c of turn.run.citations) {
      const docTitle = String(c.locator?.document_title || `文档 #${c.document_id ?? "-"}`);
      lines.push(`- **[${c.citation_index}] ${docTitle}**：${c.quote}`);
    }
  }
  downloadMarkdown(turn.query, lines.join("\n"));
}

const activeScopeLabel = computed(() => {
  const ids = app.qaKbIds.length > 0 ? app.qaKbIds : app.selectedKbId ? [app.selectedKbId] : [];
  if (ids.length === 0) return "未选择知识库";
  const names = ids
    .map((id) => app.knowledgeBases.find((k) => k.id === id)?.name)
    .filter((n): n is string => Boolean(n));
  return names.length > 0 ? names.join(" + ") : "未选择知识库";
});

function openHistoryModal() {
  void app.fetchSessions();
  historyModalOpen.value = true;
}

async function selectHistorySession(sessionId: number) {
  await app.loadSession(sessionId);
  historyModalOpen.value = false;
}

async function send() {
  const q = inputQuery.value.trim();
  if (!q) return;
  if (!app.selectedKb) {
    app.errorBanner = "请先在左侧选择或创建一个知识库，再发送问题";
    return;
  }
  app.dismissError();
  inputQuery.value = "";
  await app.askQuestion(q);
}

function handleKeydown(e: KeyboardEvent) {
  // 拦截中文输入法拼字回车（docs/PITFALLS.md）
  if (e.isComposing || e.keyCode === 229) return;
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    void send();
  }
}
</script>

<template>
  <section class="chat-workspace" :class="{ 'is-centered-new': isCenteredNewChat }" aria-label="智能问答">
    <div v-if="!isCenteredNewChat" class="messages-scroll">
      <div v-if="app.chatTurns.length === 0" class="empty-chat">
        <div class="welcome-stage">
          <!-- 纯 CSS 轻渐变 + 克制抽象山峦曲线 Hero 横幅 -->
          <div class="hero-banner">
            <svg class="hero-decor" viewBox="0 0 640 220" fill="none" preserveAspectRatio="none" aria-hidden="true">
              <path
                d="M190 220 C275 152, 345 128, 430 156 C500 178, 565 110, 640 78 L640 220 Z"
                fill="currentColor"
                opacity="0.06"
              />
              <path
                d="M270 220 C355 170, 425 148, 505 168 C565 182, 602 142, 640 120 L640 220 Z"
                fill="currentColor"
                opacity="0.09"
              />
              <path
                d="M190 220 C275 152, 345 128, 430 156 C500 178, 565 110, 640 78"
                stroke="currentColor"
                stroke-width="1.2"
                opacity="0.22"
              />
            </svg>
            <div class="hero-content">
              <h1 class="hero-title">
                欢迎使用 <span class="hero-accent">知库</span>
              </h1>
              <p class="hero-sub">
                {{
                  app.selectedKb
                    ? "让知识更有价值，探索更深的思考"
                    : "创建本地知识库并导入资料，开启带真实原文引用的深度问答"
                }}
              </p>

              <div v-if="app.selectedKb" class="hero-pills">
                <span class="hero-pill tabular-nums">
                  <svg class="icon-sm pill-icon-blue" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
                    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                    <path d="M14 2v6h6M16 13H8M16 17H8" />
                  </svg>
                  <span>{{ app.selectedKb.document_count }} 篇文档</span>
                </span>
                <span class="hero-pill">
                  <svg class="icon-sm pill-icon-indigo" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
                    <path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z" />
                  </svg>
                  <span>本地检索</span>
                </span>
                <span class="hero-pill">
                  <svg class="icon-sm pill-icon-ok" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
                    <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
                    <path d="M9 12l2 2 4-4" />
                  </svg>
                  <span>{{ app.selectedKb.document_count > 0 ? "知识库就绪" : "待导入资料" }}</span>
                </span>
              </div>

              <div v-if="!app.selectedKb" class="hero-cta-row">
                <button type="button" class="welcome-primary-btn" @click="app.triggerCreateKb()">
                  创建知识库
                </button>
              </div>
              <div v-else-if="app.selectedKb.document_count === 0" class="hero-cta-row">
                <button type="button" class="welcome-primary-btn" @click="app.triggerImportModal()">
                  导入本地资料 / OCR
                </button>
              </div>
            </div>
          </div>

          <!-- 你可以这样开始：4 格快捷引导卡片 -->
          <div v-if="app.selectedKb && app.selectedKb.document_count > 0" class="quick-start-section">
            <h2 class="quick-start-heading">
              <span class="heading-bar" aria-hidden="true" />
              <span>你可以这样开始</span>
            </h2>
            <div class="quick-start-grid">
              <button
                v-for="card in quickStartCards"
                :key="card.id"
                type="button"
                class="quick-card"
                @click="usePrompt(card.prompt)"
              >
                <div class="quick-card-icon" :class="`tone-${card.tone}`" aria-hidden="true">
                  <svg v-if="card.id === 'overview'" class="icon-md" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75">
                    <circle cx="12" cy="12" r="2.5" />
                    <circle cx="5" cy="7" r="2" />
                    <circle cx="19" cy="7" r="2" />
                    <circle cx="6" cy="18" r="2" />
                    <circle cx="18" cy="18" r="2" />
                    <path d="M9.8 10.6L6.7 8.2M14.2 10.6l3.1-2.4M10.3 13.8l-3 2.7M13.7 13.8l3 2.7" />
                  </svg>
                  <svg v-else-if="card.id === 'concepts'" class="icon-md" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75">
                    <path d="M9 18h6M10 22h4M12 2a7 7 0 0 0-4 12.7V17h8v-2.3A7 7 0 0 0 12 2z" />
                  </svg>
                  <svg v-else-if="card.id === 'compare'" class="icon-md" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75">
                    <path d="M12 3v18M5 7h14M6 7l-3 6h6l-3-6zM18 7l-3 6h6l-3-6zM8 21h8" />
                  </svg>
                  <svg v-else class="icon-md" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75">
                    <circle cx="11" cy="11" r="7" />
                    <path d="M21 21l-4.35-4.35" />
                  </svg>
                </div>
                <div class="quick-card-body">
                  <div class="quick-card-title-row">
                    <span class="quick-card-title">{{ card.title }}</span>
                    <span class="quick-card-arrow" aria-hidden="true">
                      <svg class="icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <path d="M9 18l6-6-6-6" />
                      </svg>
                    </span>
                  </div>
                  <p class="quick-card-desc">{{ card.desc }}</p>
                </div>
              </button>
            </div>
          </div>
        </div>
      </div>

      <div v-for="turn in app.chatTurns" :key="turn.id" class="turn-group">
        <div class="msg-user">
          <p class="msg-text">{{ turn.query }}</p>
        </div>

        <div class="msg-assistant">
          <template v-if="turn.pending">
            <div class="pending-row">
              <p class="pending-text">{{ turn.streamStage || "正在检索资料并生成回答..." }}</p>
              <button type="button" class="stop-btn" @click="app.cancelPendingQuestion()">
                停止生成
              </button>
            </div>
            <div
              v-if="turn.streamingAnswer"
              class="answer-body md-body streaming-body"
              v-html="renderMarkdown(turn.streamingAnswer)"
            />
          </template>
          <p v-else-if="turn.error" class="error-text">{{ turn.error }}</p>
          <template v-else-if="turn.run">
            <div
              v-if="turn.run.answer"
              class="answer-body md-body"
              v-html="renderMarkdown(turn.run.answer)"
            />
            <div v-else class="answer-body">{{ turn.run.error || "（无回答内容）" }}</div>
            <details v-if="turn.events.length > 0" class="trace-details">
              <summary class="trace-summary tabular-nums">
                执行轨迹（{{ turn.events.length }} 步事件 · 用时 {{ turn.run.steps_used }}/{{ turn.run.max_steps }} 步）
              </summary>
              <ul class="trace-list">
                <li v-for="ev in turn.events" :key="ev.event_id" class="trace-item tabular-nums">
                  <span class="trace-seq">#{{ ev.sequence }}</span>
                  <span class="trace-type">{{ ev.event_type }}</span>
                  <span class="trace-payload">{{ JSON.stringify(ev.payload) }}</span>
                </li>
              </ul>
            </details>
            <div v-if="turn.run.citations.length > 0 || turn.run.answer" class="citation-bar">
              <template v-if="turn.run.citations.length > 0">
                <span class="citation-label">引用来源：</span>
                <button
                  v-for="cit in turn.run.citations"
                  :key="cit.id"
                  type="button"
                  class="citation-chip tabular-nums"
                  :class="{ active: app.selectedCitation?.id === cit.id }"
                  @click="app.inspectCitation(cit)"
                >
                  [{{ cit.citation_index }}]
                </button>
              </template>
              <button
                v-if="turn.run.answer"
                type="button"
                class="save-note-btn save-note-push"
                @click="exportTurnMarkdown(turn)"
              >
                导出 MD
              </button>
              <button
                v-if="turn.run.answer"
                type="button"
                class="save-note-btn"
                @click="app.saveTurnAsNote(turn).then(() => { app.activeTab = 'notes'; })"
              >
                存为知识笔记
              </button>
            </div>
          </template>
        </div>
      </div>
    </div>

    <footer class="composer-wrap">
      <div v-if="isCenteredNewChat" class="new-chat-head">
        <h1 class="new-chat-title">
          {{ app.selectedKb ? `向「${activeScopeLabel}」提问` : "开始新对话" }}
        </h1>
        <p class="new-chat-sub">
          {{
            app.selectedKb && app.selectedKb.document_count > 0
              ? `基于本地 ${app.selectedKb.document_count} 篇资料检索回答，所有结论附真实原文引用`
              : "先在左侧选择或创建知识库并导入资料，即可开始带原文溯源的问答"
          }}
        </p>
      </div>

      <div v-if="scopePopoverOpen && app.knowledgeBases.length > 1" class="composer-scope-bar">
        <span class="scope-label">多库联合检索：</span>
        <div class="scope-chips">
          <button
            v-for="kb in app.knowledgeBases"
            :key="kb.id"
            type="button"
            class="scope-chip"
            :class="{ active: app.qaKbIds.includes(kb.id) }"
            @click="app.toggleQaKb(kb.id)"
          >
            {{ kb.name }}
          </button>
        </div>
      </div>

      <div v-if="docPinOpen && app.documents.length > 0" class="composer-scope-bar">
        <span class="scope-label">定向精读文档（勾选锁定信源）：</span>
        <div class="scope-chips">
          <button
            v-if="app.pinnedDocIds.length > 0"
            type="button"
            class="scope-chip"
            @click="app.pinnedDocIds = []"
          >
            全部文档
          </button>
          <button
            v-for="doc in app.documents.slice(0, 24)"
            :key="doc.id"
            type="button"
            class="scope-chip"
            :class="{ active: app.pinnedDocIds.includes(doc.id) }"
            @click="app.togglePinnedDoc(doc.id)"
          >
            @{{ doc.title.slice(0, 18) }}
          </button>
        </div>
      </div>

      <form class="composer-card" @submit.prevent="send">
        <div class="composer-input-row">
          <button
            v-if="app.selectedKb"
            type="button"
            class="composer-kb-pill"
            :class="{ active: scopePopoverOpen || app.qaKbIds.length > 1 }"
            :title="app.knowledgeBases.length > 1 ? `当前检索范围：${activeScopeLabel}（点击切换多库联合检索）` : app.selectedKb.name"
            @click="app.knowledgeBases.length > 1 && (scopePopoverOpen = !scopePopoverOpen)"
          >
            <svg class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
              <path d="M2 5.5A2.5 2.5 0 0 1 4.5 3H10a2 2 0 0 1 2 2v14a2 2 0 0 0-2-2H4.5A2.5 2.5 0 0 1 2 14.5z" />
              <path d="M22 5.5A2.5 2.5 0 0 0 19.5 3H14a2 2 0 0 0-2 2v14a2 2 0 0 1 2-2h5.5a2.5 2.5 0 0 0 2.5-2.5z" />
            </svg>
            <span class="composer-kb-name">
              {{ app.qaKbIds.length > 1 ? `${app.selectedKb.name} +${app.qaKbIds.length - 1}` : app.selectedKb.name }}
            </span>
            <svg v-if="app.knowledgeBases.length > 1" class="icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
              <path d="M6 9l6 6 6-6" />
            </svg>
          </button>
          <label for="qa-input" class="sr-only">输入问题</label>
          <textarea
            id="qa-input"
            v-model="inputQuery"
            rows="2"
            :placeholder="app.selectedKb ? `向我提问关于「${activeScopeLabel}」的问题，或输入想要探索的主题…` : '请先在左侧创建或选择一个知识库...'"
            @keydown="handleKeydown"
          />
        </div>
        <div class="composer-toolbar">
          <div class="composer-tools-left">
            <div class="mode-switch" role="tablist" aria-label="问答模式">
              <button
                type="button"
                role="tab"
                :aria-selected="app.qaMode === 'qa'"
                class="pill-btn"
                :class="{ active: app.qaMode === 'qa' }"
                @click="app.qaMode = 'qa'"
              >
                <svg class="icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
                  <path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z" />
                </svg>
                <span>快速回答</span>
              </button>
              <button
                type="button"
                role="tab"
                :aria-selected="app.qaMode === 'research'"
                class="pill-btn"
                :class="{ active: app.qaMode === 'research' }"
                @click="app.qaMode = 'research'"
              >
                <svg class="icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
                  <path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.7 3h10.6a2 2 0 0 0 1.7-3l-5-9V3" />
                </svg>
                <span>深度研究</span>
              </button>
            </div>
            <button
              v-if="app.documents.length > 0"
              type="button"
              class="tool-chip"
              :class="{ active: docPinOpen || app.pinnedDocIds.length > 0 }"
              @click="docPinOpen = !docPinOpen"
            >
              <svg class="icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
                <path d="M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48" />
              </svg>
              <span>{{ app.pinnedDocIds.length > 0 ? `已锁 ${app.pinnedDocIds.length} 篇` : "定向文档" }}</span>
            </button>
            <button type="button" class="tool-chip" @click="openHistoryModal">
              <svg class="icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
                <circle cx="12" cy="12" r="9" />
                <path d="M12 7v5l3 2" />
              </svg>
              <span class="tabular-nums">历史{{ app.sessions.length > 0 ? ` ${app.sessions.length}` : "" }}</span>
            </button>
          </div>
          <button type="submit" class="send-btn" :disabled="!inputQuery.trim() || !app.selectedKb">
            <svg class="icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
              <path d="M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z" />
            </svg>
            <span>发送</span>
          </button>
        </div>
      </form>

      <div v-if="isCenteredNewChat && app.selectedKb && app.selectedKb.document_count > 0" class="new-chat-prompts">
        <button
          v-for="p in quickNewChatPrompts"
          :key="p"
          type="button"
          class="new-chat-chip"
          @click="usePrompt(p)"
        >
          {{ p }}
        </button>
      </div>
    </footer>

    <!-- 历史问答会话弹窗 -->
    <BaseModal
      :open="historyModalOpen"
      title="历史问答会话"
      subtitle="选择任意历史会话恢复上下文并继续追问"
      max-width="md"
      @close="historyModalOpen = false"
    >
      <ul v-if="app.sessions.length > 0" class="session-list">
        <li
          v-for="s in app.sessions"
          :key="s.id"
          class="session-row"
          :class="{ active: app.sessionId === s.id }"
        >
          <button type="button" class="session-main" @click="selectHistorySession(s.id)">
            <span class="session-title">{{ s.title }}</span>
            <span class="session-meta tabular-nums">{{ s.turn_count }} 轮问答</span>
          </button>
          <button
            type="button"
            class="session-del-btn"
            aria-label="删除会话"
            @click="app.deleteSession(s.id)"
          >
            删除
          </button>
        </li>
      </ul>
      <p v-else class="empty-sessions">暂无历史问答记录，发送第一条问题后将自动保存。</p>
      <template #footer>
        <button type="button" class="history-btn" @click="app.resetChat(); historyModalOpen = false">
          开启新会话
        </button>
      </template>
    </BaseModal>
  </section>
</template>

<style scoped>
.chat-workspace {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}

.chat-workspace.is-centered-new {
  justify-content: center;
}

.chat-workspace.is-centered-new .composer-wrap {
  padding-top: var(--sp-8);
  padding-bottom: var(--sp-8);
}

.new-chat-head {
  max-width: 840px;
  width: 100%;
  margin: 0 auto var(--sp-3);
  text-align: center;
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
}

.new-chat-title {
  margin: 0;
  font-size: 24px;
  font-weight: 600;
  letter-spacing: -0.02em;
  color: var(--text-primary);
}

.new-chat-sub {
  margin: 0;
  font-size: 13px;
  color: var(--text-muted);
}

.new-chat-prompts {
  max-width: 840px;
  width: 100%;
  margin: var(--sp-2) auto 0;
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: var(--sp-2);
}

.new-chat-chip {
  height: 30px;
  padding: 0 var(--sp-3);
  border-radius: 999px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
  transition: border-color var(--transition-fast), background var(--transition-fast), color var(--transition-fast);
}

.new-chat-chip:hover {
  border-color: var(--border-accent);
  background: var(--accent-soft);
  color: var(--accent);
}

.history-btn {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
  height: 30px;
  padding: 0 var(--sp-3);
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}

.history-btn:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.count-tag {
  padding: 0 5px;
  border-radius: 999px;
  background: var(--bg-surface-muted);
  font-size: 11px;
}

.icon-sm {
  width: 14px;
  height: 14px;
}

.kb-scope-bar {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  padding: var(--sp-2) var(--sp-6);
  background: var(--bg-surface-muted);
  border-bottom: 1px solid var(--border-subtle);
  flex-wrap: wrap;
}

.scope-label {
  font-size: 12px;
  color: var(--text-muted);
  flex-shrink: 0;
}

.scope-chips {
  display: flex;
  align-items: center;
  gap: var(--sp-1);
  flex-wrap: wrap;
}

.scope-chip {
  height: 24px;
  padding: 0 var(--sp-2);
  border-radius: 999px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
  transition: background var(--transition-fast), border-color var(--transition-fast), color var(--transition-fast);
}

.scope-chip.active {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 500;
}

.streaming-body {
  margin-top: var(--sp-2);
}

.session-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.session-row {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  padding: var(--sp-2);
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
}

.session-row.active {
  border-color: var(--accent);
  background: var(--accent-soft);
}

.session-main {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  border: none;
  background: transparent;
  cursor: pointer;
  text-align: left;
  padding: var(--sp-1);
}

.session-title {
  font-size: 13px;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.session-meta {
  font-size: 12px;
  color: var(--text-muted);
  flex-shrink: 0;
}

.session-del-btn {
  height: 26px;
  padding: 0 var(--sp-2);
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  color: var(--status-err-fg);
  font-size: 12px;
  cursor: pointer;
}

.empty-sessions {
  margin: 0;
  padding: var(--sp-6) 0;
  text-align: center;
  color: var(--text-muted);
}

/* 欢迎页 Hero（纯 CSS 轻渐变）+ 4 格快捷卡片 + 悬浮圆角输入框 */
.welcome-stage {
  width: 100%;
  max-width: 840px;
  margin: auto;
  display: flex;
  flex-direction: column;
  gap: var(--sp-6);
}

.hero-banner {
  position: relative;
  padding: var(--sp-8) var(--sp-6);
  border-radius: var(--radius-lg);
  background: var(--hero-bg);
  border: 1px solid var(--hero-border);
  overflow: hidden;
}

.hero-content {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
  max-width: 560px;
}

.hero-title {
  margin: 0;
  font-size: 32px;
  font-weight: 700;
  letter-spacing: -0.02em;
  line-height: 1.25;
  color: var(--text-primary);
}

.hero-decor {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  color: var(--accent-blue);
  pointer-events: none;
  z-index: 0;
}

.hero-accent {
  background: var(--hero-title-gradient);
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}

.hero-sub {
  margin: 0;
  font-size: 15px;
  color: var(--text-secondary);
}

.hero-pills {
  display: flex;
  flex-wrap: wrap;
  gap: var(--sp-2);
  margin-top: var(--sp-2);
}

.hero-pill {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-2);
  height: 32px;
  padding: 0 var(--sp-3);
  border-radius: 999px;
  background: var(--hero-pill-bg);
  border: 1px solid var(--border-subtle);
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 500;
}

.pill-icon-blue {
  color: var(--card-icon-blue-fg);
}

.pill-icon-indigo {
  color: var(--accent);
}

.pill-icon-ok {
  color: var(--status-ok-fg);
}

.hero-cta-row {
  margin-top: var(--sp-2);
}

.welcome-primary-btn {
  height: 36px;
  padding: 0 var(--sp-5);
  border: none;
  border-radius: 999px;
  background: var(--accent);
  color: var(--accent-text);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
}

.welcome-primary-btn:hover {
  background: var(--accent-hover);
}

.quick-start-section {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
}

.quick-start-heading {
  margin: 0;
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  font-size: 15px;
  font-weight: 600;
  color: var(--text-primary);
}

.heading-bar {
  width: 3px;
  height: 16px;
  border-radius: 999px;
  background: var(--accent);
  flex-shrink: 0;
}

.quick-start-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--sp-4);
}

.quick-card {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--sp-4);
  padding: var(--sp-5) var(--sp-4);
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  box-shadow: var(--shadow-card);
  text-align: left;
  cursor: pointer;
  transition: transform var(--transition-fast), background var(--transition-fast), border-color var(--transition-fast), box-shadow var(--transition-fast);
}

.quick-card:hover {
  transform: translateY(-2px);
  background: var(--bg-hover);
  border-color: var(--border-accent);
}

.quick-card:active {
  transform: translateY(0) scale(0.99);
}

.quick-card-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  border-radius: 999px;
  flex-shrink: 0;
}

.quick-card-icon.tone-blue {
  background: var(--card-icon-blue-bg);
  color: var(--card-icon-blue-fg);
}

.quick-card-icon.tone-purple {
  background: var(--card-icon-purple-bg);
  color: var(--card-icon-purple-fg);
}

.quick-card-icon.tone-teal {
  background: var(--card-icon-teal-bg);
  color: var(--card-icon-teal-fg);
}

.quick-card-icon.tone-amber {
  background: var(--card-icon-amber-bg);
  color: var(--card-icon-amber-fg);
}

.quick-card-body {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
}

.quick-card-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-2);
}

.quick-card-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.quick-card-arrow {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 999px;
  background: var(--bg-surface-muted);
  color: var(--text-muted);
  flex-shrink: 0;
  transition: background var(--transition-fast), color var(--transition-fast);
}

.quick-card:hover .quick-card-arrow {
  background: var(--accent-soft);
  color: var(--accent);
}

.quick-card-desc {
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--text-muted);
}

.icon-md {
  width: 20px;
  height: 20px;
  flex-shrink: 0;
}

.icon-xs {
  width: 13px;
  height: 13px;
  flex-shrink: 0;
}

.composer-scope-bar {
  max-width: 840px;
  width: 100%;
  margin: 0 auto var(--sp-2);
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  flex-wrap: wrap;
}

.composer-card {
  max-width: 840px;
  width: 100%;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
  padding: var(--sp-4);
  border-radius: var(--radius-lg);
  background: var(--bg-input);
  border: 1px solid var(--border-subtle);
  box-shadow: var(--shadow-card);
  transition: border-color var(--transition-fast), box-shadow var(--transition-fast);
}

.composer-card:focus-within {
  border-color: var(--border-accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.composer-input-row {
  display: flex;
  align-items: flex-start;
  gap: var(--sp-3);
}

.composer-kb-pill {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
  height: 28px;
  padding: 0 var(--sp-2);
  border: none;
  border-radius: var(--radius-sm);
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  flex-shrink: 0;
}

.composer-kb-name {
  max-width: 112px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.composer-card textarea {
  flex: 1;
  min-width: 0;
  border: none;
  background: transparent;
  resize: none;
  outline: none;
  font-size: 14px;
  line-height: 1.55;
  color: var(--text-primary);
}

.composer-card textarea::placeholder {
  color: var(--text-muted);
}

.composer-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-2);
  flex-wrap: nowrap;
}

.composer-tools-left {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  flex-wrap: nowrap;
  min-width: 0;
  overflow-x: auto;
}

.tool-chip {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
  height: 28px;
  padding: 0 var(--sp-3);
  border-radius: 999px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  flex-shrink: 0;
  cursor: pointer;
  transition: background var(--transition-fast), border-color var(--transition-fast), color var(--transition-fast);
}

.tool-chip:hover,
.tool-chip.active {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent);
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
  font-size: 16px;
  font-weight: 600;
}

.ws-subtitle {
  margin: var(--sp-1) 0 0;
  font-size: 12px;
  color: var(--text-muted);
}

.secondary-btn {
  height: 32px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  cursor: pointer;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
}

.mode-switch {
  display: inline-flex;
  gap: var(--sp-1);
  flex-shrink: 0;
}

.pill-btn {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
  height: 28px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-subtle);
  border-radius: 999px;
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  flex-shrink: 0;
  cursor: pointer;
  transition: background var(--transition-fast), border-color var(--transition-fast), color var(--transition-fast);
}

.pill-btn.active {
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent);
  font-weight: 600;
}

.messages-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: var(--sp-5) var(--sp-6) var(--sp-6);
  display: flex;
  flex-direction: column;
  gap: var(--sp-6);
}

.empty-chat {
  margin: auto 0;
  padding: var(--sp-6) 0;
}

.onboarding-card {
  max-width: 680px;
  margin: 0 auto;
  padding: var(--sp-6);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  display: flex;
  flex-direction: column;
  gap: var(--sp-5);
}

.onboarding-head {
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
}

.empty-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}

.empty-desc {
  margin: 0;
  color: var(--text-muted);
}

.onboarding-steps {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
}

.step-item {
  display: flex;
  align-items: flex-start;
  gap: var(--sp-3);
  padding: var(--sp-4);
  border-radius: var(--radius-md);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
}

.step-item.done {
  border-color: var(--status-ok-fg);
}

.step-badge {
  width: 24px;
  height: 24px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 12px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.step-item.done .step-badge {
  background: var(--status-ok-bg);
  color: var(--status-ok-fg);
}

.step-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.step-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-2);
  flex-wrap: wrap;
}

.step-title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}

.step-status {
  font-size: 12px;
  padding: 2px var(--sp-2);
  border-radius: 999px;
  background: var(--bg-surface-muted);
  color: var(--text-muted);
}

.step-status.ok {
  background: var(--status-ok-bg);
  color: var(--status-ok-fg);
}

.step-desc {
  margin: 0;
  font-size: 13px;
  color: var(--text-secondary);
}

.step-action-btn {
  align-self: flex-start;
  height: 32px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
}

.step-action-btn:hover {
  border-color: var(--accent);
  color: var(--accent);
}

.turn-group {
  width: 100%;
  max-width: 840px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
}

.msg-user {
  align-self: flex-end;
  max-width: 80%;
  padding: var(--sp-3) var(--sp-4);
  border-radius: var(--radius-md);
  background: var(--accent);
  color: var(--accent-text);
}

.msg-text {
  margin: 0;
  white-space: pre-wrap;
}

.msg-assistant {
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
  padding: var(--sp-4);
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
}

.answer-body {
  word-break: break-word;
  line-height: 1.65;
}

.md-body :deep(p) {
  margin: 0 0 var(--sp-3);
}

.md-body :deep(p:last-child) {
  margin-bottom: 0;
}

.md-body :deep(.md-h) {
  margin: var(--sp-4) 0 var(--sp-2);
  font-weight: 600;
  line-height: 1.4;
}

.md-body :deep(.md-h:first-child) {
  margin-top: 0;
}

.md-body :deep(.md-h1) {
  font-size: 16px;
}

.md-body :deep(.md-h2) {
  font-size: 15px;
}

.md-body :deep(.md-h3),
.md-body :deep(.md-h4) {
  font-size: 14px;
}

.md-body :deep(.md-list) {
  margin: 0 0 var(--sp-3);
  padding-left: var(--sp-5);
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
}

.md-body :deep(.md-list:last-child) {
  margin-bottom: 0;
}

.md-body :deep(.md-inline-code) {
  padding: 1px var(--sp-1);
  border-radius: 4px;
  background: var(--bg-code);
  border: 1px solid var(--border-subtle);
  font-family: var(--font-mono);
  font-size: 12px;
}

.md-body :deep(.md-pre) {
  margin: 0 0 var(--sp-3);
  padding: var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--bg-code);
  border: 1px solid var(--border-subtle);
  font-family: var(--font-mono);
  font-size: 12px;
  overflow-x: auto;
  white-space: pre;
}

.md-body :deep(blockquote) {
  margin: 0 0 var(--sp-3);
  padding: var(--sp-2) var(--sp-3);
  border-left: 3px solid var(--accent);
  border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
}

.md-body :deep(hr) {
  margin: var(--sp-4) 0;
  border: none;
  border-top: 1px solid var(--border-subtle);
}

.md-body :deep(table) {
  width: 100%;
  margin: 0 0 var(--sp-3);
  border-collapse: collapse;
  font-size: 13px;
}

.md-body :deep(th),
.md-body :deep(td) {
  padding: var(--sp-2) var(--sp-3);
  border: 1px solid var(--border-subtle);
  text-align: left;
}

.md-body :deep(th) {
  background: var(--bg-surface-muted);
  color: var(--text-primary);
  font-weight: 600;
}

.md-body :deep(.md-pre:last-child) {
  margin-bottom: 0;
}

.md-body :deep(.md-cite) {
  display: inline-block;
  margin: 0 2px;
  padding: 0 var(--sp-1);
  border-radius: 4px;
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 12px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}

.pending-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
}

.pending-text {
  margin: 0;
  color: var(--text-muted);
}

.stop-btn {
  height: 28px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  font-size: 12px;
  cursor: pointer;
}

.trace-details {
  padding: var(--sp-2) var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
}

.trace-summary {
  font-size: 12px;
  color: var(--text-secondary);
  cursor: pointer;
}

.trace-list {
  list-style: none;
  margin: var(--sp-2) 0 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
}

.trace-item {
  display: flex;
  gap: var(--sp-2);
  font-size: 12px;
  font-family: var(--font-mono);
  color: var(--text-muted);
}

.trace-type {
  color: var(--text-primary);
  flex-shrink: 0;
}

.trace-payload {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.error-text {
  margin: 0;
  color: var(--status-err-fg);
}

.citation-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--sp-2);
  padding-top: var(--sp-2);
  border-top: 1px solid var(--border-subtle);
}

.citation-label {
  font-size: 12px;
  color: var(--text-muted);
}

.citation-chip {
  height: 26px;
  padding: 0 var(--sp-2);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm);
  background: var(--bg-surface-muted);
  color: var(--accent-blue);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background var(--transition-fast), border-color var(--transition-fast), color var(--transition-fast), transform var(--transition-fast);
}

.citation-chip.active,
.citation-chip:hover {
  border-color: var(--border-accent);
  background: var(--accent-soft);
  color: var(--accent);
}

.citation-chip:active {
  transform: scale(0.96);
}

.save-note-btn {
  height: 24px;
  padding: 0 var(--sp-2);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  font-size: 12px;
  cursor: pointer;
}

.save-note-push {
  margin-left: auto;
}

.save-note-btn:hover {
  border-color: var(--accent);
  color: var(--accent);
}

.composer-wrap {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  padding: var(--sp-3) var(--sp-6) var(--sp-6);
  background: transparent;
}

.composer-hint {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  padding: var(--sp-2) var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--status-warn-bg);
  color: var(--status-warn-fg);
  font-size: 12px;
}

.hint-link-btn {
  height: 24px;
  padding: 0 var(--sp-2);
  border: 1px solid currentColor;
  border-radius: var(--radius-sm);
  background: transparent;
  color: inherit;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  flex-shrink: 0;
}

.composer-box {
  display: flex;
  align-items: flex-end;
  gap: var(--sp-3);
}

.composer-box textarea {
  flex: 1;
  padding: var(--sp-2) var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  resize: vertical;
  min-height: 44px;
}

.send-btn {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
  height: 32px;
  padding: 0 var(--sp-4);
  border: none;
  border-radius: 999px;
  background: var(--send-btn-bg);
  color: var(--accent-text);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  flex-shrink: 0;
  cursor: pointer;
  transition: background var(--transition-fast), transform var(--transition-fast), opacity var(--transition-fast);
}

.send-btn:hover:not(:disabled) {
  background: var(--send-btn-hover);
}

.send-btn:active:not(:disabled) {
  transform: scale(0.97);
}

.send-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

@media (max-width: 960px) {
  .quick-start-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 640px) {
  .quick-start-grid {
    grid-template-columns: 1fr;
  }

  .hero-title {
    font-size: 24px;
  }
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  border: 0;
}
</style>
