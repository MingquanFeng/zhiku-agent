<script setup lang="ts">
import ChatWorkspace from "../components/ChatWorkspace.vue";
import CitationDrawer from "../components/CitationDrawer.vue";
import KnowledgeWorkspace from "../components/KnowledgeWorkspace.vue";
import LearningWorkspace from "../components/LearningWorkspace.vue";
import NotesWorkspace from "../components/NotesWorkspace.vue";
import SettingsWorkspace from "../components/SettingsWorkspace.vue";
import SidebarNav from "../components/SidebarNav.vue";
import { useAppStore } from "../stores/app";

const app = useAppStore();
</script>

<template>
  <div class="app-shell" :class="{ 'with-drawer': app.rightPanelOpen }">
    <SidebarNav class="shell-sidebar" />
    <main class="shell-main">
      <div v-if="app.errorBanner" class="global-error-banner" role="alert">
        <span class="banner-text">{{ app.errorBanner }}</span>
        <button
          type="button"
          class="banner-close"
          aria-label="关闭提示"
          @click="app.dismissError()"
        >
          <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
            <path d="M18 6L6 18M6 6l12 12" />
          </svg>
        </button>
      </div>
      <div class="shell-workspace">
        <ChatWorkspace v-if="app.activeTab === 'chat'" />
        <KnowledgeWorkspace v-else-if="app.activeTab === 'knowledge'" />
        <NotesWorkspace v-else-if="app.activeTab === 'notes'" />
        <LearningWorkspace v-else-if="app.activeTab === 'learning'" />
        <SettingsWorkspace v-else />
      </div>
    </main>
    <CitationDrawer class="shell-drawer" />
  </div>
</template>

<style scoped>
.app-shell {
  display: grid;
  grid-template-columns: 248px minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  height: 100vh;
  width: 100%;
  overflow: hidden;
  background: var(--bg-canvas);
}

.app-shell.with-drawer {
  grid-template-columns: 248px minmax(0, 1fr) 340px;
}

.shell-sidebar,
.shell-drawer {
  min-height: 0;
  overflow: hidden;
}

.shell-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  height: 100%;
  overflow: hidden;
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

.banner-close .icon {
  width: 14px;
  height: 14px;
}

@media (max-width: 960px) {
  .app-shell,
  .app-shell.with-drawer {
    grid-template-columns: 1fr;
    grid-template-rows: auto 1fr;
    height: auto;
    min-height: 100vh;
    overflow-y: auto;
  }

  .shell-sidebar {
    height: auto;
    border-right: none;
    border-bottom: 1px solid var(--border-subtle);
  }

  .shell-drawer {
    height: auto;
    border-left: none;
    border-top: 1px solid var(--border-subtle);
  }
}
</style>
