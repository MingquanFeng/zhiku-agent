<script setup lang="ts">
import { ref } from "vue";
import { useAppStore } from "../stores/app";

const app = useAppStore();
const inputQuery = ref("");

async function send() {
  const q = inputQuery.value.trim();
  if (!q) return;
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
        <h2 class="empty-title">基于个人知识库提问</h2>
        <p class="empty-desc">
          系统将检索当前选中知识库的片段并生成带真实来源引用的回答，点击引用编号可在右侧查看原文。
        </p>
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
            <div class="answer-body">{{ turn.run.answer || turn.run.error || "（无回答内容）" }}</div>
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
  overflow-y: auto;
  padding: var(--sp-5) var(--sp-6) var(--sp-6);
  display: flex;
  flex-direction: column;
  gap: var(--sp-6);
}

.empty-chat {
  margin: auto 0;
  padding: var(--sp-8) var(--sp-4);
  text-align: center;
}

.empty-title {
  margin: 0 0 var(--sp-2);
  font-size: 16px;
  font-weight: 600;
}

.empty-desc {
  margin: 0 auto;
  max-width: 440px;
  color: var(--text-muted);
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
  white-space: pre-wrap;
  word-break: break-word;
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
  padding: var(--sp-4) var(--sp-6) var(--sp-6);
  background: var(--bg-surface);
  border-top: 1px solid var(--border-subtle);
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
