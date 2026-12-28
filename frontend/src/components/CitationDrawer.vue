<script setup lang="ts">
import { useAppStore } from "../stores/app";

const app = useAppStore();
</script>

<template>
  <aside v-if="app.rightPanelOpen" class="drawer" aria-label="引用原文溯源">
    <header class="drawer-header">
      <h2 class="drawer-title">引用原文溯源</h2>
      <button
        type="button"
        class="icon-btn"
        aria-label="关闭引用面板"
        @click="app.rightPanelOpen = false"
      >
        <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
          <path d="M18 6L6 18M6 6l12 12" />
        </svg>
      </button>
    </header>

    <div class="drawer-body">
      <p v-if="app.citationLoading" class="muted">正在加载引用原文...</p>
      <div v-else-if="app.selectedCitation" class="citation-detail">
        <div class="meta-card">
          <div class="meta-row">
            <span class="meta-label">引用编号</span>
            <span class="tabular-nums">[{{ app.selectedCitation.citation_index }}]</span>
          </div>
          <div class="meta-row">
            <span class="meta-label">所属知识库</span>
            <span>{{ app.selectedCitation.knowledge_base_name || "-" }}</span>
          </div>
          <div class="meta-row">
            <span class="meta-label">来源文档</span>
            <span>{{ app.selectedCitation.document_name || "-" }}</span>
          </div>
          <div v-if="app.selectedCitation.title_path?.length" class="meta-row">
            <span class="meta-label">章节路径</span>
            <span>{{ app.selectedCitation.title_path.join(" / ") }}</span>
          </div>
        </div>

        <div class="quote-block">
          <h3 class="block-title">命中摘录</h3>
          <p class="block-text">{{ app.selectedCitation.quote }}</p>
        </div>

        <div v-if="app.selectedCitation.full_content" class="full-block">
          <h3 class="block-title">片段完整原文</h3>
          <p class="block-text">{{ app.selectedCitation.full_content }}</p>
        </div>
        <p v-else-if="!app.selectedCitation.available" class="warn-text">
          原文不可用：{{ app.selectedCitation.unavailable_reason || "原版本已变更或被移除" }}
        </p>
      </div>
      <p v-else class="empty-hint">点击问答中的引用编号 `[n]`，在此查看对应的原始文档片段与定位信息。</p>
    </div>
  </aside>
</template>

<style scoped>
.drawer {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  overflow: hidden;
  background: var(--bg-surface);
  border-left: 1px solid var(--border-subtle);
}

.drawer-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  padding: var(--sp-5) var(--sp-4);
  border-bottom: 1px solid var(--border-subtle);
}

.drawer-title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}

.icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
}

.icon-btn:hover {
  background: var(--bg-hover);
}

.icon {
  width: 16px;
  height: 16px;
}

.drawer-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: var(--sp-4);
}

.citation-detail {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
}

.meta-card {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  padding: var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
}

.meta-row {
  display: flex;
  justify-content: space-between;
  gap: var(--sp-3);
  font-size: 12px;
}

.meta-label {
  color: var(--text-muted);
  flex-shrink: 0;
}

.quote-block,
.full-block {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  padding: var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
}

.quote-block {
  border-left: 3px solid var(--accent);
}

.block-title {
  margin: 0;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-secondary);
}

.block-text {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
}

.muted,
.empty-hint {
  margin: 0;
  color: var(--text-muted);
}

.warn-text {
  margin: 0;
  color: var(--status-warn-fg);
}
</style>
