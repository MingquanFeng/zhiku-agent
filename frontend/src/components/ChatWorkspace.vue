<script setup lang="ts">
import { ref } from "vue";
import { useAppStore } from "../stores/app";
import { renderMarkdown } from "../utils/markdown";

const app = useAppStore();
const inputQuery = ref("");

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
  <section class="chat-workspace" aria-label="智能问答">
    <header class="ws-header">
      <div class="header-main">
        <h1 class="ws-title">智能问答</h1>
        <p class="ws-subtitle">
          当前范围：{{ app.selectedKb ? app.selectedKb.name : "未选择知识库" }}
        </p>
      </div>
      <div class="header-actions">
        <div class="mode-switch" role="tablist" aria-label="问答模式">
          <button
            type="button"
            role="tab"
            :aria-selected="app.qaMode === 'qa'"
            class="pill-btn"
            :class="{ active: app.qaMode === 'qa' }"
            @click="app.qaMode = 'qa'"
          >
            快速问答
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="app.qaMode === 'research'"
            class="pill-btn"
            :class="{ active: app.qaMode === 'research' }"
            @click="app.qaMode = 'research'"
          >
            深度研究
          </button>
        </div>
        <button
          type="button"
          class="secondary-btn"
          @click="app.rightPanelOpen = !app.rightPanelOpen"
        >
          {{ app.rightPanelOpen ? "收起引用面板" : "展开引用面板" }}
        </button>
      </div>
    </header>

    <div class="messages-scroll">
      <div v-if="app.chatTurns.length === 0" class="empty-chat">
        <div class="onboarding-card">
          <div class="onboarding-head">
            <h2 class="empty-title">新手三步上手指南</h2>
            <p class="empty-desc">
              先建立一个知识库存放书籍或资料，再开始带真实来源引用的智能问答。
            </p>
          </div>

          <ol class="onboarding-steps">
            <li class="step-item" :class="{ done: !!app.selectedKb }">
              <div class="step-badge tabular-nums">1</div>
              <div class="step-body">
                <div class="step-title-row">
                  <h3 class="step-title">创建并选中知识库</h3>
                  <span class="step-status" :class="{ ok: !!app.selectedKb }">
                    {{ app.selectedKb ? `已选中：${app.selectedKb.name}` : "待完成" }}
                  </span>
                </div>
                <p class="step-desc">
                  知识库是资料容器。点击左侧边栏「知识库」右上角 + 号即可新建，创建时无需立即上传文件。
                </p>
                <button
                  v-if="!app.selectedKb"
                  type="button"
                  class="step-action-btn"
                  @click="app.triggerCreateKb()"
                >
                  立即创建知识库
                </button>
              </div>
            </li>

            <li
              class="step-item"
              :class="{ done: !!app.selectedKb && app.selectedKb.document_count > 0 }"
            >
              <div class="step-badge tabular-nums">2</div>
              <div class="step-body">
                <div class="step-title-row">
                  <h3 class="step-title">导入书籍或资料</h3>
                  <span
                    class="step-status"
                    :class="{ ok: !!app.selectedKb && app.selectedKb.document_count > 0 }"
                  >
                    {{
                      app.selectedKb && app.selectedKb.document_count > 0
                        ? `已导入 ${app.selectedKb.document_count} 篇`
                        : "可选 / 推荐"
                    }}
                  </span>
                </div>
                <p class="step-desc">
                  支持输入本地 .pdf / .docx / .md / .txt 绝对路径（引用模式不改动原文件），或直接粘贴章节文本、网页链接；导入后会自动构建索引。
                </p>
                <button
                  type="button"
                  class="step-action-btn"
                  @click="app.activeTab = 'knowledge'"
                >
                  前往知识库管理导入
                </button>
              </div>
            </li>

            <li class="step-item">
              <div class="step-badge tabular-nums">3</div>
              <div class="step-body">
                <div class="step-title-row">
                  <h3 class="step-title">开始智能问答与溯源</h3>
                  <span class="step-status">就绪后可用</span>
                </div>
                <p class="step-desc">
                  选中知识库后，在下方输入问题（如“总结本书核心框架”）；可切换「快速问答 / 深度研究」，点击回答中的引用编号可在右侧查看原文。
                </p>
              </div>
            </li>
          </ol>
        </div>
      </div>

      <div v-for="turn in app.chatTurns" :key="turn.id" class="turn-group">
        <div class="msg-user">
          <p class="msg-text">{{ turn.query }}</p>
        </div>

        <div class="msg-assistant">
          <div v-if="turn.pending" class="pending-row">
            <p class="pending-text">正在检索资料并生成回答...</p>
            <button type="button" class="stop-btn" @click="app.cancelPendingQuestion()">
              停止生成
            </button>
          </div>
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
      <div v-if="!app.selectedKb" class="composer-hint">
        <span>发送前需先在左侧创建或选择一个知识库</span>
        <button type="button" class="hint-link-btn" @click="app.triggerCreateKb()">
          立即创建
        </button>
      </div>
      <form class="composer-box" @submit.prevent="send">
        <label for="qa-input" class="sr-only">输入问题</label>
        <textarea
          id="qa-input"
          v-model="inputQuery"
          rows="2"
          placeholder="输入问题，Enter 发送 / Shift+Enter 换行..."
          @keydown="handleKeydown"
        />
        <button type="submit" class="send-btn" :disabled="!inputQuery.trim() || !app.selectedKb">
          发送
        </button>
      </form>
    </footer>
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
  display: flex;
  gap: var(--sp-1);
}

.pill-btn {
  height: 28px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-subtle);
  border-radius: 999px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
}

.pill-btn.active {
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent);
  font-weight: 500;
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
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
  font-family: var(--font-mono);
  font-size: 12px;
}

.md-body :deep(.md-pre) {
  margin: 0 0 var(--sp-3);
  padding: var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
  font-family: var(--font-mono);
  font-size: 12px;
  overflow-x: auto;
  white-space: pre;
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
  height: 24px;
  padding: 0 var(--sp-2);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  font-size: 12px;
  cursor: pointer;
}

.citation-chip.active,
.citation-chip:hover {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent);
}

.save-note-btn {
  margin-left: auto;
  height: 24px;
  padding: 0 var(--sp-2);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  font-size: 12px;
  cursor: pointer;
}

.save-note-btn:hover {
  border-color: var(--accent);
  color: var(--accent);
}

.composer-wrap {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  padding: var(--sp-4) var(--sp-6) var(--sp-6);
  background: var(--bg-surface);
  border-top: 1px solid var(--border-subtle);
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
  height: 36px;
  padding: 0 var(--sp-4);
  border: none;
  border-radius: var(--radius-sm);
  background: var(--accent);
  color: var(--accent-text);
  font-weight: 500;
  cursor: pointer;
}

.send-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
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
