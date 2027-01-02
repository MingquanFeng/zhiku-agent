<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import ChatWorkspace from "../components/ChatWorkspace.vue";
import CitationDrawer from "../components/CitationDrawer.vue";
import CommandPalette from "../components/CommandPalette.vue";
import KnowledgeWorkspace from "../components/KnowledgeWorkspace.vue";
import LearningWorkspace from "../components/LearningWorkspace.vue";
import NotesWorkspace from "../components/NotesWorkspace.vue";
import OnboardingModal from "../components/OnboardingModal.vue";
import SettingsWorkspace from "../components/SettingsWorkspace.vue";
import SidebarNav from "../components/SidebarNav.vue";
import { api } from "../services/api";
import { useAppStore, type WorkspaceTab } from "../stores/app";

const app = useAppStore();

const TAB_TITLES: Record<WorkspaceTab, string> = {
  chat: "智能问答",
  knowledge: "知识库管理",
  notes: "知识笔记",
  learning: "学习中心",
  settings: "系统设置",
};

const currentTitle = computed(() => TAB_TITLES[app.activeTab]);
const onboardingOpen = ref(false);
let autoSyncTimer: number | null = null;

function handleGlobalShortcuts(e: KeyboardEvent) {
  const mod = e.metaKey || e.ctrlKey;
  if (!mod) return;
  if (e.key === "\\") {
    e.preventDefault();
    app.rightPanelOpen = !app.rightPanelOpen;
  } else if (e.key.toLowerCase() === "n" && !e.shiftKey) {
    e.preventDefault();
    app.activeTab = "chat";
    app.resetChat();
  } else if (e.key.toLowerCase() === "n" && e.shiftKey) {
    e.preventDefault();
    app.activeTab = "notes";
  } else if (e.key === ",") {
    e.preventDefault();
    app.settingsModalOpen = !app.settingsModalOpen;
  }
}

function handleWindowFocus() {
  if (!app.backendOnline) {
    void app.tryConnectOnce();
  }
}

onMounted(() => {
  window.addEventListener("keydown", handleGlobalShortcuts);
  window.addEventListener("focus", handleWindowFocus);
  if (localStorage.getItem("zhiku-onboarding-done") !== "1") {
    onboardingOpen.value = true;
  }
  // 后台静默自动监听同步目录文件变更（每 45 秒静默增量巡检，不抢焦点）
  autoSyncTimer = window.setInterval(async () => {
    if (!app.backendOnline || app.selectedKbId === null || app.reindexing) return;
    try {
      const cfg = await api.getSyncFolders(app.selectedKbId);
      if (cfg.folders.length > 0) {
        const res = await api.syncKbFolders(app.selectedKbId);
        if (res.new_or_changed > 0) {
          await app.fetchKnowledgeBases();
        }
      }
    } catch {
      // 静默忽略后台巡检异常
    }
  }, 45_000);
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleGlobalShortcuts);
  window.removeEventListener("focus", handleWindowFocus);
  if (autoSyncTimer) window.clearInterval(autoSyncTimer);
});
</script>

<template>
  <div class="app-shell">
    <SidebarNav class="shell-sidebar" />
    <main class="shell-main">
      <header class="shell-topbar" aria-label="工作区状态栏">
        <nav class="breadcrumb" aria-label="当前位置">
          <svg class="icon-sm breadcrumb-home" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
            <path d="M3 10.5L12 3l9 7.5" />
            <path d="M5 9.5V20a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V9.5" />
          </svg>
          <span>知识库工作台</span>
          <svg class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
            <path d="M9 18l6-6-6-6" />
          </svg>
          <span class="breadcrumb-current">{{ currentTitle }}</span>
        </nav>

        <div class="topbar-actions">
          <button
            type="button"
            class="topbar-btn"
            aria-label="打开全局搜索面板"
            title="全局搜索（⌘K）"
            @click="app.commandPaletteOpen = true"
          >
            <svg class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
              <circle cx="11" cy="11" r="7" />
              <path d="M21 21l-4.35-4.35" />
            </svg>
            <span>搜索</span>
          </button>
          <button
            type="button"
            class="topbar-btn"
            :class="{ active: app.rightPanelOpen }"
            aria-label="切换引用原文溯源抽屉"
            @click="app.rightPanelOpen = !app.rightPanelOpen"
          >
            <svg class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
              <path d="M4 6h16M4 12h10M4 18h14" />
            </svg>
            <span>引用溯源</span>
          </button>
        </div>
      </header>

      <div v-if="app.errorBanner" class="global-error-banner" role="alert">
        <span class="banner-text">{{ app.errorBanner }}</span>
        <div class="banner-actions">
          <button
            v-if="!app.backendOnline"
            type="button"
            class="banner-retry"
            @click="app.bootstrap()"
          >
            重新连接
          </button>
          <button
            type="button"
            class="banner-close"
            aria-label="关闭提示"
            @click="app.dismissError()"
          >
            <svg class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
              <path d="M18 6L6 18M6 6l12 12" />
            </svg>
          </button>
        </div>
      </div>

      <div class="shell-workspace">
        <ChatWorkspace v-if="app.activeTab === 'chat'" />
        <KnowledgeWorkspace v-else-if="app.activeTab === 'knowledge'" />
        <NotesWorkspace v-else-if="app.activeTab === 'notes'" />
        <LearningWorkspace v-else />
      </div>
    </main>
    <CitationDrawer v-if="app.rightPanelOpen" class="shell-drawer" />
    <CommandPalette />
    <SettingsWorkspace
      :open="app.settingsModalOpen"
      @close="app.settingsModalOpen = false"
      @open-onboarding="app.settingsModalOpen = false; onboardingOpen = true"
    />
    <OnboardingModal :open="onboardingOpen" @close="onboardingOpen = false" />
  </div>
</template>

<style scoped>
.app-shell {
  display: flex;
  height: 100vh;
  width: 100%;
  overflow: hidden;
  background: var(--bg-canvas);
}

.shell-sidebar {
  min-height: 0;
}

.shell-drawer {
  flex-shrink: 0;
  min-height: 0;
  overflow: visible;
}

.shell-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  height: 100%;
  overflow: hidden;
}

.shell-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-4);
  padding: var(--sp-3) var(--sp-6);
  background: var(--bg-topbar);
  border-bottom: 1px solid var(--border-subtle);
  flex-shrink: 0;
}

.breadcrumb {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  font-size: 13px;
  color: var(--text-muted);
  min-width: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.breadcrumb-home {
  color: var(--text-secondary);
}

.breadcrumb-current {
  color: var(--text-primary);
  font-weight: 600;
}

.topbar-actions {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  flex-shrink: 0;
}

.kb-context-chip {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-2);
  height: 30px;
  max-width: 220px;
  padding: 0 var(--sp-3);
  border-radius: 999px;
  background: var(--bg-surface-muted);
  border: 1px solid var(--border-subtle);
  font-size: 12px;
  color: var(--text-secondary);
}

.context-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--accent);
  flex-shrink: 0;
}

.context-name {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.topbar-btn {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-2);
  height: 32px;
  padding: 0 var(--sp-3);
  border-radius: 999px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: background var(--transition-fast), border-color var(--transition-fast), color var(--transition-fast), transform var(--transition-fast);
}

.topbar-btn:hover {
  background: var(--bg-hover);
  border-color: var(--border-strong);
  color: var(--text-primary);
}

.topbar-btn:active {
  transform: scale(0.97);
}

.topbar-btn.active {
  border-color: var(--border-accent);
  background: var(--accent-soft);
  color: var(--accent);
}

.shell-workspace {
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

.global-error-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  padding: var(--sp-2) var(--sp-6);
  background: var(--status-err-bg);
  color: var(--status-err-fg);
  border-bottom: 1px solid var(--border-subtle);
  font-size: 13px;
}

.banner-text {
  min-width: 0;
}

.banner-actions {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-2);
  flex-shrink: 0;
}

.banner-retry {
  height: 24px;
  padding: 0 var(--sp-2);
  border-radius: var(--radius-sm);
  border: 1px solid currentColor;
  background: transparent;
  color: inherit;
  font-size: 12px;
  cursor: pointer;
}

.banner-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  padding: 0;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: inherit;
  cursor: pointer;
  flex-shrink: 0;
}

.icon-sm {
  width: 14px;
  height: 14px;
  flex-shrink: 0;
}

@media (max-width: 960px) {
  .app-shell {
    flex-direction: column;
    height: auto;
    min-height: 100vh;
    overflow-y: auto;
  }

  .shell-drawer {
    width: 100%;
    height: auto;
    border-left: none;
    border-top: 1px solid var(--border-subtle);
  }

  .kb-context-chip {
    display: none;
  }
}
</style>
