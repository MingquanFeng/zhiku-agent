<script setup lang="ts">
import { nextTick, ref, watch } from "vue";
import { useAppStore } from "../stores/app";

const app = useAppStore();
const creating = ref(false);
const kbName = ref("");
const kbDesc = ref("");
const createErr = ref<string | null>(null);
const kbNameInput = ref<HTMLInputElement | null>(null);

watch(
  () => app.createKbTrigger,
  async () => {
    creating.value = true;
    await nextTick();
    kbNameInput.value?.focus();
  },
);

async function submitCreateKb() {
  if (!kbName.value.trim()) return;
  createErr.value = null;
  try {
    await app.createKb(kbName.value, kbDesc.value);
    kbName.value = "";
    kbDesc.value = "";
    creating.value = false;
  } catch (err) {
    createErr.value = err instanceof Error ? err.message : "创建失败";
  }
}
</script>

<template>
  <aside class="sidebar" aria-label="主导航">
    <div class="sidebar-brand">
      <div class="brand-title-row">
        <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
          <path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20" />
        </svg>
        <span class="brand-name">zhiku-agent</span>
      </div>
      <span class="status-pill" :class="app.backendOnline ? 'online' : 'offline'">
        {{ app.backendOnline ? "本地在线" : "未连接" }}
      </span>
    </div>

    <div class="nav-group">
      <button type="button" class="primary-action" @click="app.resetChat(); app.activeTab = 'chat'">
        <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
          <path d="M12 5v14M5 12h14" />
        </svg>
        <span>新建问答</span>
      </button>

      <div class="nav-links" role="tablist" aria-label="工作区切换">
        <button
          type="button"
          role="tab"
          :aria-selected="app.activeTab === 'chat'"
          class="nav-item"
          :class="{ active: app.activeTab === 'chat' }"
          @click="app.activeTab = 'chat'"
        >
          <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
            <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
          </svg>
          <span>智能问答</span>
        </button>

        <button
          type="button"
          role="tab"
          :aria-selected="app.activeTab === 'knowledge'"
          class="nav-item"
          :class="{ active: app.activeTab === 'knowledge' }"
          @click="app.activeTab = 'knowledge'"
        >
          <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
            <path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z" />
          </svg>
          <span>知识库管理</span>
        </button>

        <button
          type="button"
          role="tab"
          :aria-selected="app.activeTab === 'notes'"
          class="nav-item"
          :class="{ active: app.activeTab === 'notes' }"
          @click="app.activeTab = 'notes'; app.fetchNotes()"
        >
          <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
            <path d="M14 2v6h6M16 13H8M16 17H8M10 9H8" />
          </svg>
          <span>知识笔记</span>
        </button>

        <button
          type="button"
          role="tab"
          :aria-selected="app.activeTab === 'learning'"
          class="nav-item"
          :class="{ active: app.activeTab === 'learning' }"
          @click="app.activeTab = 'learning'; app.fetchLearningPlans()"
        >
          <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
            <path d="M22 10v6M2 10l10-5 10 5-10 5z" />
            <path d="M6 12v5c3 3 9 3 12 0v-5" />
          </svg>
          <span>学习中心</span>
        </button>

        <button
          type="button"
          role="tab"
          :aria-selected="app.activeTab === 'settings'"
          class="nav-item"
          :class="{ active: app.activeTab === 'settings' }"
          @click="app.activeTab = 'settings'"
        >
          <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
            <circle cx="12" cy="12" r="3" />
            <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.79 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
          </svg>
          <span>系统设置</span>
        </button>
      </div>
    </div>

    <div class="kb-section">
      <div class="section-header">
        <span class="section-title">知识库</span>
        <button
          type="button"
          class="icon-btn"
          :aria-label="creating ? '取消新建知识库' : '新建知识库'"
          @click="creating = !creating"
        >
          <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
            <path v-if="!creating" d="M12 5v14M5 12h14" />
            <path v-else d="M18 6L6 18M6 6l12 12" />
          </svg>
        </button>
      </div>

      <form v-if="creating" class="create-kb-form" @submit.prevent="submitCreateKb">
        <div class="field">
          <label for="new-kb-name">名称</label>
          <input id="new-kb-name" ref="kbNameInput" v-model="kbName" type="text" required placeholder="例如：LangChain 资料" />
        </div>
        <div class="field">
          <label for="new-kb-desc">说明（可选）</label>
          <input id="new-kb-desc" v-model="kbDesc" type="text" placeholder="知识库用途简述" />
        </div>
        <p v-if="createErr" class="form-error">{{ createErr }}</p>
        <button type="submit" class="submit-btn">创建并选中</button>
      </form>

      <ul class="kb-list">
        <li v-for="kb in app.knowledgeBases" :key="kb.id">
          <button
            type="button"
            class="kb-item"
            :class="{ active: kb.id === app.selectedKbId }"
            @click="app.selectKb(kb.id)"
          >
            <span class="kb-name">{{ kb.name }}</span>
            <span class="kb-count tabular-nums">{{ kb.document_count }}</span>
          </button>
        </li>
        <li v-if="!app.loadingKbs && app.knowledgeBases.length === 0" class="empty-hint">
          暂无知识库，点击右上角 + 创建
        </li>
      </ul>
    </div>

    <div class="sidebar-footer">
      <button type="button" class="nav-item" @click="app.toggleTheme()">
        <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
          <circle cx="12" cy="12" r="4" />
          <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
        </svg>
        <span>{{ app.theme === "light" ? "切换深色" : "切换浅色" }}</span>
      </button>
    </div>
  </aside>
</template>

<style scoped>
.sidebar {
  display: flex;
  flex-direction: column;
  gap: var(--sp-6);
  padding: var(--sp-5) var(--sp-4);
  background: var(--bg-surface);
  border-right: 1px solid var(--border-subtle);
  height: 100%;
  min-height: 0;
  overflow-y: auto;
}

.sidebar-brand {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-2);
}

.brand-title-row {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  font-weight: 600;
  font-size: 15px;
}

.status-pill {
  font-size: 12px;
  padding: 2px var(--sp-2);
  border-radius: 999px;
}

.status-pill.online {
  background: var(--status-ok-bg);
  color: var(--status-ok-fg);
}

.status-pill.offline {
  background: var(--status-err-bg);
  color: var(--status-err-fg);
}

.nav-group {
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
}

.primary-action {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--sp-2);
  height: 36px;
  border: none;
  border-radius: var(--radius-sm);
  background: var(--accent);
  color: var(--accent-text);
  font-weight: 500;
  cursor: pointer;
  transition: background var(--transition-fast);
}

.primary-action:hover {
  background: var(--accent-hover);
}

.nav-links {
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
}

.nav-item {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  width: 100%;
  height: 34px;
  padding: 0 var(--sp-3);
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  text-align: left;
  transition: background var(--transition-fast), color var(--transition-fast);
}

.nav-item:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.nav-item.active {
  background: var(--bg-active);
  color: var(--accent);
  font-weight: 500;
}

.kb-section {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  flex: 1;
  min-height: 0;
}

.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 var(--sp-1);
}

.section-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-muted);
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

.create-kb-form {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  padding: var(--sp-3);
  border-radius: var(--radius-md);
  background: var(--bg-surface-muted);
  border: 1px solid var(--border-subtle);
}

.field {
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
}

.field label {
  font-size: 12px;
  color: var(--text-secondary);
}

.field input {
  height: 32px;
  padding: 0 var(--sp-2);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
}

.submit-btn {
  height: 32px;
  border: none;
  border-radius: var(--radius-sm);
  background: var(--accent);
  color: var(--accent-text);
  font-weight: 500;
  cursor: pointer;
}

.form-error {
  margin: 0;
  font-size: 12px;
  color: var(--status-err-fg);
}

.kb-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
  overflow-y: auto;
}

.kb-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-2);
  width: 100%;
  height: 34px;
  padding: 0 var(--sp-3);
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  text-align: left;
}

.kb-item:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.kb-item.active {
  background: var(--bg-active);
  color: var(--accent);
  font-weight: 500;
}

.kb-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.kb-count {
  font-size: 12px;
  color: var(--text-muted);
}

.empty-hint {
  padding: var(--sp-2) var(--sp-3);
  font-size: 12px;
  color: var(--text-muted);
}

.sidebar-footer {
  padding-top: var(--sp-3);
  border-top: 1px solid var(--border-subtle);
}

.icon {
  width: 16px;
  height: 16px;
  flex-shrink: 0;
}
</style>
