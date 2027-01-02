<script setup lang="ts">
import { openPath } from "@tauri-apps/plugin-opener";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useAppStore } from "../stores/app";
import { renderMarkdown } from "../utils/markdown";

const app = useAppStore();
const viewTab = ref<"snippet" | "reader" | "pdf">("snippet");
const drawerBodyRef = ref<HTMLElement | null>(null);

/* 左边缘拖拽放大/缩小（保护中间至少 420px + 超 540px 自动折叠左侧栏）+ 沉浸全宽阅读 */
const MIN_MAIN_WIDTH = 420;
const AUTO_COLLAPSE_THRESHOLD = 540;

function calcMaxDrawerWidth(): number {
  const sbW = app.sidebarCollapsed
    ? 68
    : Math.round(document.querySelector(".shell-sidebar")?.getBoundingClientRect().width || 256);
  return Math.max(340, Math.floor(window.innerWidth - sbW - MIN_MAIN_WIDTH));
}

const drawerWidth = ref<number>(
  Math.max(320, Math.min(calcMaxDrawerWidth(), Number(localStorage.getItem("zhiku-drawer-width")) || 400)),
);
const resizing = ref(false);
const fullscreen = ref(false);

function startResize(e: MouseEvent) {
  if (fullscreen.value) return;
  e.preventDefault();
  resizing.value = true;
}

function onWindowMouseMove(e: MouseEvent) {
  if (!resizing.value) return;
  const desiredW = Math.round(window.innerWidth - e.clientX);
  // 方案 2：拉宽超过阈值时自动折叠左侧边栏，为双栏并行阅读腾出空间
  if (desiredW >= AUTO_COLLAPSE_THRESHOLD && !app.sidebarCollapsed) {
    app.sidebarCollapsed = true;
    localStorage.setItem("zhiku-sb-collapsed", "1");
  }
  const maxW = calcMaxDrawerWidth();
  drawerWidth.value = Math.max(320, Math.min(maxW, desiredW));
}

function onWindowMouseUp() {
  if (!resizing.value) return;
  resizing.value = false;
  localStorage.setItem("zhiku-drawer-width", String(drawerWidth.value));
}

function onWindowResize() {
  if (fullscreen.value) return;
  const maxW = calcMaxDrawerWidth();
  if (drawerWidth.value > maxW) {
    drawerWidth.value = maxW;
  }
}

function onWindowKeydown(e: KeyboardEvent) {
  if (e.key === "Escape" && fullscreen.value) {
    fullscreen.value = false;
  }
}

function toggleFullscreen() {
  fullscreen.value = !fullscreen.value;
}

onMounted(() => {
  window.addEventListener("mousemove", onWindowMouseMove);
  window.addEventListener("mouseup", onWindowMouseUp);
  window.addEventListener("resize", onWindowResize);
  window.addEventListener("keydown", onWindowKeydown);
});

onBeforeUnmount(() => {
  window.removeEventListener("mousemove", onWindowMouseMove);
  window.removeEventListener("mouseup", onWindowMouseUp);
  window.removeEventListener("resize", onWindowResize);
  window.removeEventListener("keydown", onWindowKeydown);
});

const pageBadge = computed(() => {
  const loc = app.selectedCitation?.locator;
  if (!loc) return null;
  const ps = loc.page_start;
  const pe = loc.page_end;
  if (ps) return pe && pe !== ps ? `第 ${ps}-${pe} 页` : `第 ${ps} 页`;
  const off = loc.source_offset as Record<string, unknown> | undefined;
  if (off?.line_start) return `第 ${off.line_start}-${off.line_end ?? off.line_start} 行`;
  return null;
});

const faithfulnessInfo = computed(() => {
  const loc = app.selectedCitation?.locator;
  if (!loc || loc.faithfulness_score === undefined) return null;
  const score = Number(loc.faithfulness_score);
  return {
    verified: Boolean(loc.verified),
    pct: Math.round(score * 100),
  };
});

const pdfIframeUrl = computed(() => {
  if (!app.readerData?.has_raw_pdf) return null;
  const base = `${app.backendBase}/api/v1/documents/${app.readerData.document_id}/raw`;
  return app.readerTargetPage ? `${base}#page=${app.readerTargetPage}` : base;
});

async function switchToFullReader() {
  viewTab.value = "reader";
  await nextTick();
  scrollToHighlightedChunk();
}

function scrollToHighlightedChunk() {
  if (!drawerBodyRef.value || !app.readerHighlightChunkId) return;
  const el = drawerBodyRef.value.querySelector<HTMLElement>(
    `[data-chunk-id="${app.readerHighlightChunkId}"]`,
  );
  el?.scrollIntoView({ behavior: "smooth", block: "center" });
}

watch(
  () => app.readerHighlightChunkId,
  async () => {
    if (viewTab.value === "reader") {
      await nextTick();
      scrollToHighlightedChunk();
    }
  },
);

watch(
  () => app.selectedCitation?.id,
  () => {
    if (viewTab.value === "pdf" && !app.readerData?.has_raw_pdf) {
      viewTab.value = "snippet";
    }
  },
);

async function openInSystemApp() {
  const localPath = app.readerData?.local_path;
  if (!localPath) return;
  try {
    await openPath(localPath);
  } catch {
    // 非桌面环境忽略
  }
}
</script>

<template>
  <aside
    v-if="app.rightPanelOpen"
    class="drawer"
    :class="{ 'is-resizing': resizing, 'is-fullscreen': fullscreen }"
    :style="{ '--drawer-width': `${drawerWidth}px` }"
    aria-label="引用原文溯源与阅读器"
  >
    <div
      v-if="!fullscreen"
      class="drawer-resize-handle"
      title="向左拖拽调整宽度（超过 540px 自动折叠左侧栏）"
      aria-hidden="true"
      @mousedown="startResize"
    />
    <div v-if="resizing" class="drawer-width-badge tabular-nums">{{ drawerWidth }}px</div>
    <header class="drawer-header">
      <div class="drawer-head-main">
        <h2 class="drawer-title">原文溯源与阅读器</h2>
        <div v-if="app.selectedCitation || app.readerData" class="drawer-tabs">
          <button
            type="button"
            class="tab-pill"
            :class="{ active: viewTab === 'snippet' }"
            @click="viewTab = 'snippet'"
          >
            命中摘录
          </button>
          <button
            v-if="app.readerData"
            type="button"
            class="tab-pill"
            :class="{ active: viewTab === 'reader' }"
            @click="switchToFullReader"
          >
            全文高亮定位
          </button>
          <button
            v-if="app.readerData?.has_raw_pdf"
            type="button"
            class="tab-pill"
            :class="{ active: viewTab === 'pdf' }"
            @click="viewTab = 'pdf'"
          >
            PDF 原页
          </button>
        </div>
      </div>
      <div class="drawer-head-actions">
        <button
          type="button"
          class="icon-btn"
          :aria-label="fullscreen ? '退出沉浸全宽阅读' : '沉浸全宽阅读'"
          :title="fullscreen ? '退出全宽（Esc）' : '沉浸全宽阅读'"
          @click="toggleFullscreen"
        >
          <svg v-if="!fullscreen" class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
            <path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7" />
          </svg>
          <svg v-else class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
            <path d="M4 14h6v6M20 10h-6V4M14 10l7-7M10 14l-7 7" />
          </svg>
        </button>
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
      </div>
    </header>

    <div ref="drawerBodyRef" class="drawer-body">
      <p v-if="app.citationLoading" class="muted">正在加载引用原文与定位坐标...</p>

      <template v-else-if="viewTab === 'pdf' && pdfIframeUrl">
        <div class="pdf-toolbar">
          <span class="meta-label">{{ app.readerData?.title }} {{ app.readerTargetPage ? `· 第 ${app.readerTargetPage} 页` : "" }}</span>
          <button v-if="app.readerData?.local_path" type="button" class="open-native-btn" @click="openInSystemApp">
            系统应用打开
          </button>
        </div>
        <iframe :src="pdfIframeUrl" class="pdf-frame" title="PDF 原页预览" />
      </template>

      <template v-else-if="viewTab === 'reader' && app.readerData">
        <div class="reader-head-card">
          <div>
            <strong class="reader-doc-title">{{ app.readerData.title }}</strong>
            <span class="meta-label"> · 共 {{ app.readerData.chunks.length }} 个结构段</span>
          </div>
          <button v-if="app.readerData.local_path" type="button" class="open-native-btn" @click="openInSystemApp">
            打开原文件
          </button>
        </div>
        <div class="reader-stream">
          <article
            v-for="ch in app.readerData.chunks"
            :key="ch.id"
            :data-chunk-id="ch.id"
            class="reader-chunk"
            :class="{ highlighted: app.readerHighlightChunkId === ch.id }"
          >
            <div class="reader-chunk-meta">
              <span>#{{ ch.chunk_index + 1 }} {{ ch.title_path.join(" / ") }}</span>
              <span v-if="ch.page_start" class="tabular-nums">P.{{ ch.page_start }}</span>
            </div>
            <div class="block-text md-body" v-html="renderMarkdown(ch.content)" />
          </article>
        </div>
      </template>

      <div v-else-if="app.selectedCitation" class="citation-detail">
        <div class="meta-card">
          <div class="meta-row">
            <span class="meta-label">引用编号</span>
            <div class="meta-badges">
              <span class="tabular-nums">[{{ app.selectedCitation.citation_index }}]</span>
              <span v-if="pageBadge" class="loc-pill">{{ pageBadge }}</span>
              <span
                v-if="faithfulnessInfo"
                class="loc-pill"
                :class="faithfulnessInfo.verified ? 'ok' : 'warn'"
              >
                {{ faithfulnessInfo.verified ? "语义已核验" : "建议核对原文" }}
              </span>
            </div>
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
          <div v-if="app.readerData" class="drawer-jump-row">
            <button type="button" class="open-native-btn" @click="switchToFullReader">
              在全文中定位高亮
            </button>
            <button
              v-if="app.readerData.has_raw_pdf"
              type="button"
              class="open-native-btn"
              @click="viewTab = 'pdf'"
            >
              打开 PDF 原页
            </button>
            <button
              v-if="app.readerData.local_path"
              type="button"
              class="open-native-btn"
              @click="openInSystemApp"
            >
              系统应用打开
            </button>
          </div>
        </div>

        <div class="quote-block">
          <h3 class="block-title">命中摘录</h3>
          <div class="block-text md-body" v-html="renderMarkdown(app.selectedCitation.quote)" />
        </div>

        <div v-if="app.selectedCitation.full_content" class="full-block">
          <h3 class="block-title">片段完整原文</h3>
          <div class="block-text md-body" v-html="renderMarkdown(app.selectedCitation.full_content)" />
        </div>
        <p v-else-if="!app.selectedCitation.available" class="warn-text">
          原文不可用：{{ app.selectedCitation.unavailable_reason || "原版本已变更或被移除" }}
        </p>
      </div>
      <p v-else class="empty-hint">点击问答中的引用编号 `[n]`，在此查看原始片段、全文高亮定位或 PDF 原页。</p>
    </div>
  </aside>
</template>

<style scoped>
.drawer {
  position: relative;
  display: flex;
  flex-direction: column;
  width: var(--drawer-width, 400px);
  height: 100%;
  min-height: 0;
  background: var(--bg-topbar);
  border-left: 1px solid var(--border-subtle);
  transition: width 180ms var(--transition-fast);
}

.drawer.is-resizing {
  transition: none;
  user-select: none;
}

.drawer.is-fullscreen {
  position: fixed;
  top: 0;
  right: 0;
  bottom: 0;
  left: 68px;
  width: auto;
  z-index: 60;
  box-shadow: var(--modal-shadow);
}

.drawer.is-resizing .pdf-frame {
  pointer-events: none;
}

.drawer-resize-handle {
  position: absolute;
  top: 0;
  left: -4px;
  width: 8px;
  height: 100%;
  cursor: col-resize;
  z-index: 30;
}

.drawer-resize-handle::after {
  content: "";
  position: absolute;
  top: 0;
  bottom: 0;
  left: 3px;
  width: 2px;
  background: transparent;
  transition: background var(--transition-fast);
}

.drawer-resize-handle:hover::after,
.drawer.is-resizing .drawer-resize-handle::after {
  background: var(--accent);
}

.drawer-width-badge {
  position: absolute;
  top: 50%;
  left: -58px;
  transform: translateY(-50%);
  padding: 2px var(--sp-2);
  border-radius: var(--radius-sm);
  background: var(--text-primary);
  color: var(--bg-surface);
  font-size: 12px;
  font-family: var(--font-mono);
  pointer-events: none;
  z-index: 40;
}

.drawer-head-actions {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
  flex-shrink: 0;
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
  border-radius: var(--radius-md);
  background: var(--bg-surface);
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
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  transition: border-color var(--transition-fast);
}

.quote-block:hover,
.full-block:hover {
  border-color: var(--border-strong);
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
  word-break: break-word;
  line-height: 1.65;
  font-size: 13px;
}

.block-text :deep(p) {
  margin: 0 0 var(--sp-2);
}

.block-text :deep(p:last-child) {
  margin-bottom: 0;
}

.block-text :deep(ul),
.block-text :deep(ol) {
  margin: 0 0 var(--sp-2);
  padding-left: var(--sp-4);
}

.block-text :deep(strong) {
  color: var(--text-primary);
}

.block-text :deep(.md-inline-code),
.block-text :deep(.md-pre) {
  background: var(--bg-code);
  border: 1px solid var(--border-subtle);
  border-radius: 4px;
  font-family: var(--font-mono);
  font-size: 12px;
}

.block-text :deep(.md-pre) {
  padding: var(--sp-2) var(--sp-3);
  overflow-x: auto;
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

.drawer-head-main {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  min-width: 0;
}

.drawer-tabs {
  display: flex;
  align-items: center;
  gap: var(--sp-1);
  flex-wrap: wrap;
}

.tab-pill {
  height: 24px;
  padding: 0 var(--sp-2);
  border-radius: 999px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-canvas);
  color: var(--text-secondary);
  font-size: 11px;
  cursor: pointer;
}

.tab-pill.active {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
}

.meta-badges {
  display: flex;
  align-items: center;
  gap: var(--sp-1);
  flex-wrap: wrap;
}

.loc-pill {
  padding: 1px var(--sp-2);
  border-radius: 999px;
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 11px;
}

.loc-pill.ok {
  background: var(--status-ok-bg);
  color: var(--status-ok-fg);
}

.loc-pill.warn {
  background: var(--status-warn-bg);
  color: var(--status-warn-fg);
}

.drawer-jump-row {
  display: flex;
  flex-wrap: wrap;
  gap: var(--sp-2);
  padding-top: var(--sp-2);
  border-top: 1px dashed var(--border-subtle);
}

.open-native-btn {
  height: 24px;
  padding: 0 var(--sp-2);
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 11px;
  cursor: pointer;
}

.open-native-btn:hover {
  border-color: var(--accent);
  color: var(--accent);
}

.reader-head-card,
.pdf-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-2);
  padding: var(--sp-2) var(--sp-3);
  margin-bottom: var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
  font-size: 12px;
}

.reader-doc-title {
  font-size: 13px;
}

.reader-stream {
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
}

.reader-chunk {
  padding: var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
  transition: border-color var(--transition-fast), box-shadow var(--transition-fast);
}

.reader-chunk.highlighted {
  border-color: var(--accent);
  background: var(--accent-soft);
  box-shadow: 0 0 0 2px var(--accent-soft);
}

.reader-chunk-meta {
  display: flex;
  justify-content: space-between;
  gap: var(--sp-2);
  margin-bottom: var(--sp-2);
  font-size: 11px;
  color: var(--text-muted);
}

.pdf-frame {
  width: 100%;
  height: calc(100vh - 170px);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
}
</style>
