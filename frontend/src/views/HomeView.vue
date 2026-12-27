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
      <ChatWorkspace v-if="app.activeTab === 'chat'" />
      <KnowledgeWorkspace v-else-if="app.activeTab === 'knowledge'" />
      <NotesWorkspace v-else-if="app.activeTab === 'notes'" />
      <LearningWorkspace v-else-if="app.activeTab === 'learning'" />
      <SettingsWorkspace v-else />
    </main>
    <CitationDrawer class="shell-drawer" />
  </div>
</template>

<style scoped>
.app-shell {
  display: grid;
  grid-template-columns: 248px minmax(0, 1fr);
  height: 100vh;
  width: 100%;
  overflow: hidden;
  background: var(--bg-canvas);
}

.app-shell.with-drawer {
  grid-template-columns: 248px minmax(0, 1fr) 340px;
}

.shell-main {
  min-width: 0;
  height: 100%;
  overflow: hidden;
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
