<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useAppStore, type WorkspaceTab } from "../stores/app";
import type { KnowledgeBase } from "../types/api";
import BaseModal from "./BaseModal.vue";

interface SubNavItem {
  id: string;
  label: string;
  action: () => void;
}

const app = useAppStore();

/* 02 平滑折叠 & 05 可调宽（持久化到 localStorage，并与全局状态同步） */
const collapsed = computed({
  get: () => app.sidebarCollapsed,
  set: (v: boolean) => {
    app.sidebarCollapsed = v;
    localStorage.setItem("zhiku-sb-collapsed", v ? "1" : "0");
  },
});
const sidebarWidth = ref<number>(
  Math.max(216, Math.min(360, Number(localStorage.getItem("zhiku-sb-width")) || 256)),
);
const resizing = ref(false);

/* 03 手风琴展开状态 */
const openGroup = ref<"knowledge" | "notes" | null>(null);

/* 01 滑动式选中指示器 */
const navWrapRef = ref<HTMLElement | null>(null);
const navBtnRefs = new Map<WorkspaceTab, HTMLButtonElement>();
const indicatorTop = ref(0);
const indicatorHeight = ref(36);
const indicatorReady = ref(false);

function setNavBtnRef(tab: WorkspaceTab, el: unknown) {
  if (el instanceof HTMLButtonElement) {
    navBtnRefs.set(tab, el);
  } else {
    navBtnRefs.delete(tab);
  }
}

function updateIndicator() {
  const wrap = navWrapRef.value;
  const btn = navBtnRefs.get(app.activeTab);
  if (!wrap || !btn) return;
  const wrapRect = wrap.getBoundingClientRect();
  const btnRect = btn.getBoundingClientRect();
  indicatorTop.value = Math.round(btnRect.top - wrapRect.top);
  indicatorHeight.value = Math.round(btnRect.height);
  indicatorReady.value = true;
}

/* 04 折叠态悬浮二级导航 (Flyout) */
const flyoutVisible = ref(false);
const flyoutTitle = ref("");
const flyoutTab = ref<WorkspaceTab>("chat");
const flyoutItems = ref<SubNavItem[]>([]);
const flyoutPos = ref({ top: 64, left: 78 });
let flyoutTimer: number | null = null;

const subMenuMap = computed<Partial<Record<WorkspaceTab, SubNavItem[]>>>(() => ({
  knowledge: [
    {
      id: "docs",
      label: "文档与分块列表",
      action: () => {
        app.activeTab = "knowledge";
      },
    },
    {
      id: "import",
      label: "导入资料 / PDF OCR",
      action: () => {
        app.triggerImportModal();
      },
    },
    {
      id: "health",
      label: "索引健康检查",
      action: () => {
        app.triggerHealthCheckModal();
      },
    },
  ],
  notes: [
    {
      id: "all",
      label: "全部知识笔记",
      action: () => {
        app.openNotesWithOrigin("");
      },
    },
    {
      id: "summary",
      label: "AI 问答与文档摘要",
      action: () => {
        app.openNotesWithOrigin("agent_summary");
      },
    },
    {
      id: "research",
      label: "深度研究报告",
      action: () => {
        app.openNotesWithOrigin("agent_research");
      },
    },
  ],
}));

function showFlyout(tab: WorkspaceTab, title: string, e: MouseEvent) {
  if (!collapsed.value) return;
  if (flyoutTimer) {
    window.clearTimeout(flyoutTimer);
    flyoutTimer = null;
  }
  const target = e.currentTarget as HTMLElement | null;
  if (!target) return;
  const rect = target.getBoundingClientRect();
  flyoutTab.value = tab;
  flyoutTitle.value = title;
  flyoutItems.value = subMenuMap.value[tab] ?? [];
  flyoutPos.value = {
    top: Math.max(12, Math.min(window.innerHeight - 160, Math.round(rect.top - 4))),
    left: Math.round(rect.right + 10),
  };
  flyoutVisible.value = true;
}

function scheduleHideFlyout() {
  if (flyoutTimer) window.clearTimeout(flyoutTimer);
  flyoutTimer = window.setTimeout(() => {
    flyoutVisible.value = false;
  }, 140);
}

function keepFlyoutOpen() {
  if (flyoutTimer) {
    window.clearTimeout(flyoutTimer);
    flyoutTimer = null;
  }
}

function handleNavClick(tab: WorkspaceTab) {
  if (tab === "settings") {
    app.settingsModalOpen = true;
    return;
  }
  if (tab === "chat") {
    app.resetChat();
  }
  openGroup.value = null;

  app.activeTab = tab;
  if (tab === "notes") {
    void app.fetchNotes(app.notesOriginFilter || null, null);
  } else if (tab === "learning") {
    void app.fetchLearningPlans();
  }
}

function toggleCollapse() {
  collapsed.value = !collapsed.value;
  localStorage.setItem("zhiku-sb-collapsed", collapsed.value ? "1" : "0");
  if (collapsed.value) {
    openGroup.value = null;
  } else {
    flyoutVisible.value = false;
  }
  window.setTimeout(updateIndicator, 250);
}

/* 05 边缘拖拽调宽 */
function startResize(e: MouseEvent) {
  if (collapsed.value) return;
  e.preventDefault();
  resizing.value = true;
}

function onWindowMouseMove(e: MouseEvent) {
  if (!resizing.value) return;
  const clamped = Math.max(216, Math.min(360, e.clientX));
  sidebarWidth.value = clamped;
}

function onWindowMouseUp() {
  if (!resizing.value) return;
  resizing.value = false;
  localStorage.setItem("zhiku-sb-width", String(sidebarWidth.value));
  updateIndicator();
}

/* 06 知识库拖拽排序（本地持久化顺序） + 对话记录展开/收起 */
const kbOrder = ref<number[]>(loadKbOrder());
const draggingKbId = ref<number | null>(null);
const dragOverKbId = ref<number | null>(null);
const expandedSessionKbId = ref<number | null>(null);

watch(
  () => app.selectedKbId,
  (id) => {
    if (id !== null && expandedSessionKbId.value === null) {
      expandedSessionKbId.value = id;
    }
  },
  { immediate: true },
);

function handleKbCardClick(kbId: number) {
  if (app.selectedKbId === kbId) {
    expandedSessionKbId.value = expandedSessionKbId.value === kbId ? null : kbId;
  } else {
    expandedSessionKbId.value = kbId;
    void app.selectKb(kbId);
  }
}

function toggleKbSessions(kbId: number) {
  if (expandedSessionKbId.value === kbId) {
    expandedSessionKbId.value = null;
  } else {
    expandedSessionKbId.value = kbId;
    if (app.selectedKbId !== kbId) {
      void app.selectKb(kbId);
    }
  }
}

function loadKbOrder(): number[] {
  try {
    const raw = localStorage.getItem("zhiku-kb-order");
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.filter((x) => typeof x === "number") : [];
  } catch {
    return [];
  }
}

const orderedKbs = computed<KnowledgeBase[]>(() => {
  const rank = new Map<number, number>();
  kbOrder.value.forEach((id, i) => rank.set(id, i));
  return [...app.knowledgeBases].sort((a, b) => {
    const ra = rank.has(a.id) ? (rank.get(a.id) as number) : Number.MAX_SAFE_INTEGER;
    const rb = rank.has(b.id) ? (rank.get(b.id) as number) : Number.MAX_SAFE_INTEGER;
    return ra - rb || a.id - b.id;
  });
});

function onKbDragStart(kbId: number, e: DragEvent) {
  draggingKbId.value = kbId;
  if (e.dataTransfer) {
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", String(kbId));
  }
}

function onKbDragOver(kbId: number, e: DragEvent) {
  e.preventDefault();
  if (draggingKbId.value !== null && draggingKbId.value !== kbId) {
    dragOverKbId.value = kbId;
  }
}

function onKbDrop(targetId: number, e: DragEvent) {
  e.preventDefault();
  const sourceId = draggingKbId.value;
  dragOverKbId.value = null;
  draggingKbId.value = null;
  if (sourceId === null || sourceId === targetId) return;

  const ids = orderedKbs.value.map((k) => k.id);
  const fromIdx = ids.indexOf(sourceId);
  const toIdx = ids.indexOf(targetId);
  if (fromIdx < 0 || toIdx < 0) return;

  const [moved] = ids.splice(fromIdx, 1);
  ids.splice(toIdx, 0, moved);
  kbOrder.value = ids;
  localStorage.setItem("zhiku-kb-order", JSON.stringify(ids));
}

function onKbDragEnd() {
  draggingKbId.value = null;
  dragOverKbId.value = null;
}

/* 新建知识库弹窗（替代旧侧栏内联撑开表单） */
const createModalOpen = ref(false);
const kbName = ref("");
const kbDesc = ref("");
const creatingKb = ref(false);
const createErr = ref<string | null>(null);

watch(
  () => app.createKbTrigger,
  () => {
    createErr.value = null;
    createModalOpen.value = true;
  },
);

async function submitCreateKb() {
  if (!kbName.value.trim()) return;
  createErr.value = null;
  creatingKb.value = true;
  try {
    await app.createKb(kbName.value, kbDesc.value);
    kbName.value = "";
    kbDesc.value = "";
    createModalOpen.value = false;
  } catch (err) {
    createErr.value = err instanceof Error ? err.message : "创建失败";
  } finally {
    creatingKb.value = false;
  }
}

watch(
  () => [app.activeTab, openGroup.value],
  async () => {
    await nextTick();
    updateIndicator();
    window.setTimeout(updateIndicator, 250);
  },
);

onMounted(() => {
  window.addEventListener("mousemove", onWindowMouseMove);
  window.addEventListener("mouseup", onWindowMouseUp);
  window.addEventListener("resize", updateIndicator);
  void nextTick(updateIndicator);
});

onBeforeUnmount(() => {
  window.removeEventListener("mousemove", onWindowMouseMove);
  window.removeEventListener("mouseup", onWindowMouseUp);
  window.removeEventListener("resize", updateIndicator);
});
</script>

<template>
  <aside
    class="sidebar"
    :class="{ 'is-collapsed': collapsed, 'is-resizing': resizing }"
    :style="{ '--sb-width': `${sidebarWidth}px` }"
    aria-label="主导航"
  >
    <div class="sb-header">
      <button
        type="button"
        class="sb-brand-card"
        :title="collapsed ? '回到知库首页' : '回到知库首页'"
        @click="app.activeTab = 'chat'; app.resetChat(true)"
      >
        <div class="sb-brand-title">知库</div>
        <span v-if="!app.backendOnline && !collapsed" class="status-dot offline" title="未连接后端" aria-label="未连接后端" />
      </button>

      <div class="sb-collapse-row">
        <span class="sb-section-label">工作区</span>
        <button
          type="button"
          class="sb-icon-btn"
          :aria-label="collapsed ? '展开侧边栏' : '折叠侧边栏'"
          :title="collapsed ? '展开侧边栏' : '折叠侧边栏'"
          @click="toggleCollapse"
        >
          <svg class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
            <rect x="3" y="3" width="18" height="18" rx="2.5" />
            <path d="M9 3v18" />
          </svg>
        </button>
      </div>
    </div>

    <div class="sb-scroll">
      <!-- 01 滑动式选中指示器 + 03 手风琴子菜单 -->
      <nav ref="navWrapRef" class="sb-nav-wrap" role="tablist" aria-label="工作区切换">
        <div
          v-show="indicatorReady"
          class="sb-sliding-indicator"
          :style="{ transform: `translateY(${indicatorTop}px)`, height: `${indicatorHeight}px` }"
          aria-hidden="true"
        />

        <!-- 智能问答 -->
        <div class="sb-nav-group">
          <button
            :ref="(el) => setNavBtnRef('chat', el)"
            type="button"
            role="tab"
            :aria-selected="app.activeTab === 'chat'"
            class="sb-nav-btn"
            :class="{ active: app.activeTab === 'chat' }"
            @click="handleNavClick('chat')"
            @mouseenter="showFlyout('chat', '智能问答', $event)"
            @mouseleave="scheduleHideFlyout"
          >
            <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
              <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
            </svg>
            <span class="nav-label">智能问答</span>
            <span v-if="app.activeTab === 'chat'" class="nav-current-pill">当前</span>
            <span v-else-if="app.chatTurns.length > 0" class="nav-badge tabular-nums">{{ app.chatTurns.length }}</span>
          </button>
        </div>

        <!-- 知识库管理 -->
        <div class="sb-nav-group">
          <button
            :ref="(el) => setNavBtnRef('knowledge', el)"
            type="button"
            role="tab"
            :aria-selected="app.activeTab === 'knowledge'"
            class="sb-nav-btn"
            :class="{ active: app.activeTab === 'knowledge' }"
            @click="handleNavClick('knowledge')"
            @mouseenter="showFlyout('knowledge', '知识库管理', $event)"
            @mouseleave="scheduleHideFlyout"
          >
            <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
              <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
            </svg>
            <span class="nav-label">知识库管理</span>
            <span v-if="app.activeTab === 'knowledge'" class="nav-current-pill">当前</span>
          </button>
        </div>

        <!-- 知识笔记 -->
        <div class="sb-nav-group">
          <button
            :ref="(el) => setNavBtnRef('notes', el)"
            type="button"
            role="tab"
            :aria-selected="app.activeTab === 'notes'"
            class="sb-nav-btn"
            :class="{ active: app.activeTab === 'notes' }"
            @click="handleNavClick('notes')"
            @mouseenter="showFlyout('notes', '知识笔记', $event)"
            @mouseleave="scheduleHideFlyout"
          >
            <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
              <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
              <path d="M14 2v6h6M16 13H8M16 17H8M10 9H8" />
            </svg>
            <span class="nav-label">知识笔记</span>
            <span v-if="app.activeTab === 'notes'" class="nav-current-pill">当前</span>
          </button>
        </div>

        <!-- 学习中心 -->
        <div class="sb-nav-group">
          <button
            :ref="(el) => setNavBtnRef('learning', el)"
            type="button"
            role="tab"
            :aria-selected="app.activeTab === 'learning'"
            class="sb-nav-btn"
            :class="{ active: app.activeTab === 'learning' }"
            @click="handleNavClick('learning')"
            @mouseenter="showFlyout('learning', '学习中心', $event)"
            @mouseleave="scheduleHideFlyout"
          >
            <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
              <path d="M22 10v6M2 10l10-5 10 5-10 5z" />
              <path d="M6 12v5c3 3 9 3 12 0v-5" />
            </svg>
            <span class="nav-label">学习中心</span>
            <span v-if="app.activeTab === 'learning'" class="nav-current-pill">当前</span>
            <span v-else-if="app.learningPlans.length > 0" class="nav-badge tabular-nums">{{ app.learningPlans.length }}</span>
          </button>
        </div>
      </nav>

      <!-- 06 我的知识库（支持拖拽排序） -->
      <div class="sb-kb-section">
        <div class="sb-kb-header">
          <span class="sb-section-label">我的知识库</span>
          <button
            type="button"
            class="sb-icon-btn"
            aria-label="新建知识库"
            title="新建知识库"
            @click="createErr = null; createModalOpen = true"
          >
            <svg class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
              <path d="M12 5v14M5 12h14" />
            </svg>
          </button>
        </div>

        <ul class="kb-list" aria-label="知识库列表">
          <li
            v-for="kb in orderedKbs"
            :key="kb.id"
            class="kb-tree-node"
          >
            <div
              class="kb-card"
              :class="{
                active: kb.id === app.selectedKbId,
                'sessions-open': expandedSessionKbId === kb.id && !collapsed,
                dragging: draggingKbId === kb.id,
                'drag-over': dragOverKbId === kb.id,
              }"
              :draggable="!collapsed"
              :title="`${kb.name}（${kb.document_count} 篇文档）`"
              @click="handleKbCardClick(kb.id)"
              @dragstart="onKbDragStart(kb.id, $event)"
              @dragover="onKbDragOver(kb.id, $event)"
              @dragleave="dragOverKbId = null"
              @drop="onKbDrop(kb.id, $event)"
              @dragend="onKbDragEnd"
            >
              <div class="kb-card-top">
                <span class="kb-avatar" aria-hidden="true">
                  <svg class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
                    <path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20" />
                  </svg>
                </span>
                <div class="kb-text-wrap">
                  <span class="kb-name">{{ kb.name }}</span>
                  <span class="kb-right-meta">
                    <span class="kb-count tabular-nums">{{ kb.document_count }} 篇</span>
                    <button
                      type="button"
                      class="kb-chevron-btn"
                      :aria-expanded="expandedSessionKbId === kb.id && !collapsed"
                      :aria-label="expandedSessionKbId === kb.id ? '收起对话记录' : '展开对话记录'"
                      :title="expandedSessionKbId === kb.id ? '收起对话记录' : '展开对话记录'"
                      @click.stop="toggleKbSessions(kb.id)"
                    >
                      <svg class="kb-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
                        <path d="M9 18l6-6-6-6" />
                      </svg>
                    </button>
                  </span>
                </div>
              </div>
              <p v-if="kb.id === app.selectedKbId && kb.description && !collapsed" class="kb-desc-snippet">
                {{ kb.description }}
              </p>
            </div>

            <!-- 当前展开知识库下的对话记录列表 -->
            <div v-if="expandedSessionKbId === kb.id && !collapsed" class="kb-sessions-tree" aria-label="该知识库对话记录">
              <ul v-if="app.sessionsForKb(kb.id).length > 0" class="kb-session-list">
                <li
                  v-for="s in app.sessionsForKb(kb.id).slice(0, 8)"
                  :key="s.id"
                  class="kb-session-row"
                  :class="{ active: app.sessionId === s.id && app.activeTab === 'chat' }"
                >
                  <button
                    type="button"
                    class="kb-session-btn"
                    :title="s.title"
                    @click.stop="app.loadSession(s.id)"
                  >
                    <svg class="icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
                      <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
                    </svg>
                    <span class="kb-session-title">{{ s.title }}</span>
                  </button>
                  <button
                    type="button"
                    class="kb-session-del"
                    aria-label="删除对话"
                    title="删除对话"
                    @click.stop="app.deleteSession(s.id)"
                  >
                    <svg class="icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
                      <path d="M18 6L6 18M6 6l12 12" />
                    </svg>
                  </button>
                </li>
              </ul>
              <p v-else class="kb-session-empty">暂无对话记录</p>
            </div>
          </li>
          <li v-if="!app.loadingKbs && orderedKbs.length === 0" class="empty-hint">
            暂无知识库，点击右上角 + 创建
          </li>
        </ul>
      </div>
    </div>

    <div class="sb-footer">
      <button
        type="button"
        class="sb-footer-btn"
        :class="{ active: app.settingsModalOpen }"
        aria-label="打开系统设置"
        title="系统设置（⌘,）"
        @click="app.settingsModalOpen = true"
      >
        <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
          <circle cx="12" cy="12" r="3" />
          <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.79 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
        </svg>
        <span class="sb-footer-text">系统设置</span>
      </button>
    </div>

    <!-- 05 边缘拖拽调宽手柄 -->
    <div
      class="sb-resize-handle"
      title="拖拽调整侧边栏宽度"
      aria-hidden="true"
      @mousedown="startResize"
    />
    <div v-if="resizing" class="sb-width-badge tabular-nums">{{ sidebarWidth }}px</div>

    <!-- 04 折叠态悬浮式二级导航 -->
    <Teleport to="body">
      <div
        v-if="flyoutVisible && collapsed"
        class="sb-flyout"
        role="menu"
        :style="{ top: `${flyoutPos.top}px`, left: `${flyoutPos.left}px` }"
        @mouseenter="keepFlyoutOpen"
        @mouseleave="scheduleHideFlyout"
      >
        <div class="flyout-title">{{ flyoutTitle }}</div>
        <template v-if="flyoutItems.length > 0">
          <button
            v-for="item in flyoutItems"
            :key="item.id"
            type="button"
            class="flyout-item"
            @click="item.action(); flyoutVisible = false"
          >
            <span>{{ item.label }}</span>
            <svg class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
              <path d="M9 18l6-6-6-6" />
            </svg>
          </button>
        </template>
        <button
          v-else
          type="button"
          class="flyout-item"
          @click="handleNavClick(flyoutTab); flyoutVisible = false"
        >
          <span>进入{{ flyoutTitle }}</span>
        </button>
      </div>
    </Teleport>

    <!-- 统一桌面级弹窗：新建知识库 -->
    <BaseModal
      :open="createModalOpen"
      title="新建知识库"
      subtitle="按主题或资料类型隔离存放，后续可随时导入本地文件、网页或纯文本"
      max-width="sm"
      :closeable="!creatingKb"
      @close="createModalOpen = false"
    >
      <form id="create-kb-modal-form" class="modal-form" @submit.prevent="submitCreateKb">
        <div class="field">
          <label for="new-kb-name">知识库名称</label>
          <input id="new-kb-name" v-model="kbName" type="text" required placeholder="例如：LangChain 资料" />
        </div>
        <div class="field">
          <label for="new-kb-desc">说明（可选）</label>
          <input id="new-kb-desc" v-model="kbDesc" type="text" placeholder="知识库用途简述" />
        </div>
        <p v-if="createErr" class="form-error">{{ createErr }}</p>
      </form>
      <template #footer>
        <button type="button" class="secondary-btn" :disabled="creatingKb" @click="createModalOpen = false">
          取消
        </button>
        <button
          type="submit"
          form="create-kb-modal-form"
          class="primary-btn"
          :disabled="creatingKb || !kbName.trim()"
        >
          {{ creatingKb ? "创建中..." : "创建并选中" }}
        </button>
      </template>
    </BaseModal>
  </aside>
</template>

<style scoped>
.sidebar {
  position: relative;
  display: flex;
  flex-direction: column;
  width: var(--sb-width, 256px);
  min-width: 68px;
  height: 100%;
  min-height: 0;
  background: var(--sb-bg);
  color: var(--sb-text);
  border-right: 1px solid var(--sb-border);
  flex-shrink: 0;
  transition: width 240ms var(--transition-fast);
  user-select: none;
  z-index: 20;
}

.sidebar.is-resizing {
  transition: none;
}

.sidebar.is-collapsed {
  width: 68px;
}

.sb-header {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  padding: var(--sp-4) var(--sp-3) var(--sp-2);
  flex-shrink: 0;
}

.sb-brand-card {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  width: 100%;
  min-height: 36px;
  padding: var(--sp-1) var(--sp-2);
  border: none;
  border-radius: var(--radius-md);
  background: transparent;
  text-align: left;
  cursor: pointer;
  overflow: hidden;
  transition: background var(--transition-fast);
}

.sb-brand-card:hover {
  background: var(--sb-hover-row);
}

.sb-brand-title {
  font-size: 18px;
  font-weight: 700;
  letter-spacing: 0.02em;
  line-height: 1.25;
  color: var(--sb-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.sb-brand-sub {
  display: flex;
  align-items: center;
  gap: var(--sp-1);
  margin-top: 2px;
  font-size: 12px;
  color: var(--sb-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex-shrink: 0;
}

.status-dot.online {
  background: #22c55e;
  box-shadow: 0 0 0 3px rgba(34, 197, 94, 0.18);
}

.status-dot.offline {
  background: #ef4444;
  box-shadow: 0 0 0 3px rgba(239, 68, 68, 0.18);
}

.sb-collapse-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--sp-1) var(--sp-1) 0;
}

.sb-row-tools {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
}

.sb-section-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--sb-text-dim);
  white-space: nowrap;
  overflow: hidden;
}

.sb-icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  padding: 0;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--sb-text-muted);
  cursor: pointer;
  flex-shrink: 0;
  transition: background var(--transition-fast), color var(--transition-fast);
}

.sb-icon-btn:hover {
  background: var(--sb-surface-hover);
  color: var(--sb-text);
}

.sb-scroll {
  flex: 1;
  min-height: 0;
  overflow: hidden;
  padding: var(--sp-2) var(--sp-3) var(--sp-3);
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
}

.primary-action {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--sp-2);
  height: 36px;
  padding: 0 var(--sp-3);
  border: none;
  border-radius: var(--radius-sm);
  background: var(--accent);
  color: var(--accent-text);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  flex-shrink: 0;
  transition: background var(--transition-fast);
}

.primary-action:hover {
  background: var(--accent-hover);
}

.sb-nav-wrap {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
}

.sb-sliding-indicator {
  position: absolute;
  left: 0;
  right: 0;
  top: 0;
  border-radius: 8px;
  background: linear-gradient(90deg, var(--sb-indicator-from) 0%, var(--sb-indicator-to) 100%);
  border: 1px solid var(--sb-indicator-border);
  box-shadow: var(--sb-indicator-shadow);
  pointer-events: none;
  transition: transform 280ms var(--ease-spring), height 200ms ease;
  z-index: 0;
}

.sb-sliding-indicator::before {
  content: "";
  position: absolute;
  left: -1px;
  top: 7px;
  bottom: 7px;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: var(--sb-accent-bar);
}

.sb-nav-group {
  position: relative;
  z-index: 1;
}

.sb-nav-btn {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  width: 100%;
  height: 36px;
  padding: 0 var(--sp-3);
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--sb-text-muted);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  text-align: left;
  transition: color var(--transition-fast), background var(--transition-fast);
}

.sb-nav-btn:hover {
  color: var(--sb-text);
  background: var(--sb-hover-row);
}

.sb-nav-btn.active {
  color: var(--sb-active-text);
  font-weight: 600;
}

.sb-nav-btn.active:hover {
  background: transparent;
}

.nav-label {
  flex: 1;
  min-width: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.nav-current-pill {
  font-size: 11px;
  font-weight: 500;
  line-height: 1.4;
  padding: 2px var(--sp-2);
  border-radius: 999px;
  background: var(--accent);
  color: var(--accent-text);
  flex-shrink: 0;
}

.nav-badge {
  font-size: 12px;
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--sb-badge-bg);
  color: var(--sb-badge-text);
}

.nav-chevron {
  width: 14px;
  height: 14px;
  color: var(--sb-text-dim);
  flex-shrink: 0;
  transition: transform 220ms ease;
}

.sb-nav-group.is-open .nav-chevron {
  transform: rotate(90deg);
}

.sb-accordion {
  display: grid;
  grid-template-rows: 0fr;
  opacity: 0;
  transition: grid-template-rows 240ms ease, opacity 180ms ease;
}

.sb-nav-group.is-open .sb-accordion {
  grid-template-rows: 1fr;
  opacity: 1;
}

.sb-accordion-inner {
  overflow: hidden;
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: var(--sp-1) 0 var(--sp-1) 28px;
}

.sb-sub-item {
  display: flex;
  align-items: center;
  height: 30px;
  padding: 0 var(--sp-2);
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--sb-text-muted);
  font-size: 12px;
  cursor: pointer;
  text-align: left;
  transition: background var(--transition-fast), color var(--transition-fast);
}

.sb-sub-item:hover {
  background: var(--sb-sub-active-bg);
  color: var(--sb-sub-active-text);
}

.sb-kb-section {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  flex: 1;
  min-height: 0;
}

.sb-kb-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 var(--sp-1);
}

.kb-list {
  list-style: none;
  margin: 0;
  padding: 0 0 var(--sp-2) 0;
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.kb-card {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  padding: var(--sp-2) var(--sp-3);
  border-radius: var(--radius-md);
  background: transparent;
  border: 1px solid transparent;
  cursor: pointer;
  transition: transform 180ms var(--ease-spring), background var(--transition-fast), border-color var(--transition-fast), opacity var(--transition-fast);
}

.kb-card-top {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  width: 100%;
  min-width: 0;
}

.kb-desc-snippet {
  margin: 0;
  padding-left: 34px;
  font-size: 12px;
  line-height: 1.45;
  color: var(--sb-text-muted);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.kb-card:hover {
  background: var(--sb-surface-hover);
}

.kb-card.active {
  background: var(--sb-kb-active-bg);
  border-color: var(--sb-indicator-border);
  box-shadow: var(--sb-kb-shadow);
}

.kb-card.dragging {
  opacity: 0.45;
  transform: scale(0.98);
}

.kb-card.drag-over {
  border-color: var(--sb-accent-bar);
  box-shadow: 0 -2px 0 0 var(--sb-accent-bar);
}

.kb-grip {
  display: inline-flex;
  color: var(--sb-text-dim);
  cursor: grab;
  flex-shrink: 0;
}

.kb-grip:active {
  cursor: grabbing;
}

.kb-avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border-radius: 7px;
  background: var(--sb-kb-icon-bg);
  color: var(--sb-kb-icon-fg);
  flex-shrink: 0;
}

.kb-card.active .kb-avatar {
  background: var(--sb-kb-icon-active-bg);
  color: var(--sb-kb-icon-active-fg);
}

.kb-text-wrap {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-2);
}

.kb-name {
  font-size: 13px;
  color: var(--sb-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.kb-count {
  font-size: 12px;
  color: var(--sb-text-muted);
  flex-shrink: 0;
}

.kb-right-meta {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
  flex-shrink: 0;
}

.kb-chevron-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  padding: 0;
  border: none;
  border-radius: 4px;
  background: transparent;
  color: var(--sb-text-dim);
  cursor: pointer;
  transition: background var(--transition-fast), color var(--transition-fast);
}

.kb-chevron-btn:hover {
  background: var(--sb-hover-row);
  color: var(--sb-text);
}

.kb-chevron {
  width: 12px;
  height: 12px;
  transition: transform 200ms ease;
}

.kb-card.sessions-open .kb-chevron {
  transform: rotate(90deg);
  color: var(--sb-active-text);
}

.kb-sessions-actions {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
}

.kb-collapse-btn {
  border: none;
  background: transparent;
  color: var(--sb-text-dim);
  font-size: 11px;
  cursor: pointer;
  padding: 2px var(--sp-1);
  border-radius: 4px;
}

.kb-collapse-btn:hover {
  background: var(--sb-hover-row);
  color: var(--sb-text);
}

.kb-tree-node {
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
}

.kb-sessions-tree {
  margin: var(--sp-1) 0 var(--sp-2);
  padding: var(--sp-1) var(--sp-1) 0;
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
}

.kb-sessions-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--sp-1) var(--sp-2);
}

.kb-sessions-title {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
  font-size: 12px;
  font-weight: 500;
  color: var(--sb-text-dim);
}

.kb-new-chat-btn {
  border: none;
  background: transparent;
  color: var(--sb-active-text);
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  padding: 2px var(--sp-1);
  border-radius: 4px;
}

.kb-new-chat-btn:hover {
  background: var(--sb-sub-active-bg);
}

.kb-session-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.kb-session-row {
  display: flex;
  align-items: center;
  gap: var(--sp-1);
  border-radius: var(--radius-sm);
  padding-right: 2px;
  transition: background var(--transition-fast);
}

.kb-session-row:hover {
  background: var(--sb-hover-row);
}

.kb-session-row.active {
  background: var(--sb-sub-active-bg);
}

.kb-session-btn {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  height: 28px;
  padding: 0 var(--sp-2);
  border: none;
  background: transparent;
  color: var(--sb-text-muted);
  font-size: 12px;
  cursor: pointer;
  text-align: left;
}

.kb-session-row.active .kb-session-btn {
  color: var(--sb-sub-active-text);
  font-weight: 500;
}

.kb-session-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.kb-session-del {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border: none;
  border-radius: 4px;
  background: transparent;
  color: var(--sb-text-dim);
  opacity: 0;
  cursor: pointer;
  flex-shrink: 0;
  transition: opacity var(--transition-fast), color var(--transition-fast), background var(--transition-fast);
}

.kb-session-row:hover .kb-session-del,
.kb-session-del:focus-visible {
  opacity: 1;
}

.kb-session-del:hover {
  background: var(--status-err-bg);
  color: var(--status-err-fg);
}

.kb-session-empty {
  margin: 0;
  padding: var(--sp-1) var(--sp-2);
  font-size: 12px;
  color: var(--sb-text-dim);
}

.icon-xs {
  width: 12px;
  height: 12px;
  flex-shrink: 0;
}

.empty-hint {
  padding: var(--sp-2) var(--sp-3);
  font-size: 12px;
  color: var(--sb-text-dim);
}

.sb-footer {
  padding: var(--sp-3);
  border-top: 1px solid var(--sb-border);
  flex-shrink: 0;
}

.sb-footer-btn {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  width: 100%;
  height: 34px;
  padding: 0 var(--sp-2);
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--sb-text-muted);
  font-size: 13px;
  cursor: pointer;
  transition: background var(--transition-fast), color var(--transition-fast);
}

.sb-footer-btn:hover {
  background: var(--sb-surface-hover);
  color: var(--sb-text);
}

/* 折叠态隐藏文字与手柄 */
.sidebar.is-collapsed .sb-brand-meta,
.sidebar.is-collapsed .sb-section-label,
.sidebar.is-collapsed .nav-label,
.sidebar.is-collapsed .nav-chevron,
.sidebar.is-collapsed .nav-badge,
.sidebar.is-collapsed .nav-current-pill,
.sidebar.is-collapsed .kb-text-wrap,
.sidebar.is-collapsed .kb-desc-snippet,
.sidebar.is-collapsed .sb-accordion,
.sidebar.is-collapsed .sb-footer-text,
.sidebar.is-collapsed .empty-hint {
  display: none;
}

.sidebar.is-collapsed .sb-brand-title {
  font-size: 15px;
}

.sidebar.is-collapsed .sb-brand-card,
.sidebar.is-collapsed .sb-collapse-row,
.sidebar.is-collapsed .sb-kb-header,
.sidebar.is-collapsed .sb-nav-btn,
.sidebar.is-collapsed .kb-card,
.sidebar.is-collapsed .kb-card-top,
.sidebar.is-collapsed .sb-footer-btn {
  justify-content: center;
  padding-left: 0;
  padding-right: 0;
}

.sidebar.is-collapsed .sb-brand-title {
  font-size: 15px;
}

.sidebar.is-collapsed .sb-brand-card,
.sidebar.is-collapsed .kb-card {
  background: transparent;
  border-color: transparent;
  box-shadow: none;
}

/* 05 边缘拖拽调宽热区 */
.sb-resize-handle {
  position: absolute;
  top: 0;
  right: -3px;
  width: 6px;
  height: 100%;
  cursor: col-resize;
  z-index: 30;
}

.sb-resize-handle::after {
  content: "";
  position: absolute;
  top: 0;
  bottom: 0;
  left: 2px;
  width: 2px;
  background: transparent;
  transition: background 150ms ease;
}

.sb-resize-handle:hover::after,
.sidebar.is-resizing .sb-resize-handle::after {
  background: var(--sb-accent-bar);
}

.sidebar.is-collapsed .sb-resize-handle {
  pointer-events: none;
}

.sb-width-badge {
  position: absolute;
  top: 50%;
  right: -54px;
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

/* 弹窗内部表单样式 */
.modal-form {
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

.field input {
  height: 36px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text-primary);
}

.field input:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.form-error {
  margin: 0;
  font-size: 12px;
  color: var(--status-err-fg);
}

.primary-btn,
.secondary-btn {
  height: 34px;
  padding: 0 var(--sp-4);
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

.icon {
  width: 16px;
  height: 16px;
  flex-shrink: 0;
}

.icon-sm {
  width: 14px;
  height: 14px;
  flex-shrink: 0;
}

@media (max-width: 960px) {
  .sidebar,
  .sidebar.is-collapsed {
    width: 100%;
    height: auto;
    border-right: none;
  }

  .sb-resize-handle {
    display: none;
  }
}
</style>

<style>
/* Teleport 到 body 的折叠态悬浮二级菜单样式 */
.sb-flyout {
  position: fixed;
  min-width: 196px;
  padding: var(--sp-2);
  border-radius: var(--radius-md);
  background: var(--flyout-bg);
  color: var(--flyout-text);
  border: 1px solid var(--flyout-border);
  box-shadow: var(--shadow-flyout);
  z-index: 90;
}

.sb-flyout .flyout-title {
  padding: var(--sp-1) var(--sp-2) var(--sp-2);
  margin-bottom: var(--sp-1);
  border-bottom: 1px solid var(--flyout-border);
  font-size: 12px;
  font-weight: 600;
  color: var(--flyout-title);
}

.sb-flyout .flyout-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  height: 32px;
  padding: 0 var(--sp-2);
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--flyout-text);
  font-size: 13px;
  cursor: pointer;
  text-align: left;
  transition: background var(--transition-fast), color var(--transition-fast);
}

.sb-flyout .flyout-item:hover {
  background: var(--flyout-hover-bg);
  color: var(--flyout-hover-text);
}

.sb-flyout .icon-sm {
  width: 14px;
  height: 14px;
  opacity: 0.6;
}
</style>
