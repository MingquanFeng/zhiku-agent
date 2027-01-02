<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useAppStore } from "../stores/app";

interface PaletteItem {
  id: string;
  group: string;
  label: string;
  hint?: string;
  run: () => void;
}

const app = useAppStore();
const query = ref("");
const activeIdx = ref(0);
const inputRef = ref<HTMLInputElement | null>(null);

const allItems = computed<PaletteItem[]>(() => {
  const items: PaletteItem[] = [
    {
      id: "act-new-chat",
      group: "快捷操作",
      label: "新建智能问答",
      hint: "清空当前对话",
      run: () => {
        app.resetChat();
        app.activeTab = "chat";
      },
    },
    {
      id: "act-new-kb",
      group: "快捷操作",
      label: "新建知识库",
      hint: "打开创建弹窗",
      run: () => app.triggerCreateKb(),
    },
    {
      id: "act-import",
      group: "快捷操作",
      label: "导入知识资料 / PDF OCR",
      hint: "打开导入弹窗",
      run: () => app.triggerImportModal(),
    },
    {
      id: "act-theme",
      group: "快捷操作",
      label: app.theme === "light" ? "切换为深色模式" : "切换为浅色模式",
      run: () => app.toggleTheme(),
    },
    {
      id: "nav-chat",
      group: "工作区",
      label: "前往 · 智能问答",
      run: () => {
        app.activeTab = "chat";
      },
    },
    {
      id: "nav-kb",
      group: "工作区",
      label: "前往 · 知识库管理",
      run: () => {
        app.activeTab = "knowledge";
      },
    },
    {
      id: "nav-notes",
      group: "工作区",
      label: "前往 · 知识笔记",
      run: () => {
        app.activeTab = "notes";
        void app.fetchNotes();
      },
    },
    {
      id: "nav-learning",
      group: "工作区",
      label: "前往 · 学习中心",
      run: () => {
        app.activeTab = "learning";
        void app.fetchLearningPlans();
      },
    },
    {
      id: "nav-settings",
      group: "工作区",
      label: "打开 · 系统设置",
      hint: "⌘,",
      run: () => {
        app.settingsModalOpen = true;
      },
    },
  ];

  for (const kb of app.knowledgeBases) {
    items.push({
      id: `kb-${kb.id}`,
      group: "知识库",
      label: kb.name,
      hint: `${kb.document_count} 篇文档`,
      run: () => {
        void app.selectKb(kb.id);
      },
    });
  }

  for (const doc of app.documents.slice(0, 40)) {
    items.push({
      id: `doc-${doc.id}`,
      group: "当前知识库文档",
      label: doc.title,
      hint: doc.file_type || "text",
      run: () => {
        app.activeTab = "knowledge";
        void app.openDocument(doc.id);
      },
    });
  }

  for (const note of app.notes.slice(0, 20)) {
    items.push({
      id: `note-${note.id}`,
      group: "知识笔记",
      label: note.title,
      run: () => {
        app.activeTab = "notes";
      },
    });
  }

  return items;
});

const filtered = computed(() => {
  const q = query.value.trim().toLowerCase();
  if (!q) return allItems.value.slice(0, 12);
  return allItems.value
    .filter((it) => it.label.toLowerCase().includes(q) || it.group.toLowerCase().includes(q))
    .slice(0, 16);
});

watch(filtered, () => {
  activeIdx.value = 0;
});

watch(
  () => app.commandPaletteOpen,
  async (open) => {
    if (open) {
      query.value = "";
      activeIdx.value = 0;
      await nextTick();
      inputRef.value?.focus();
    }
  },
);

function execute(item: PaletteItem) {
  app.commandPaletteOpen = false;
  item.run();
}

function handleGlobalKeydown(e: KeyboardEvent) {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    app.commandPaletteOpen = !app.commandPaletteOpen;
    return;
  }
  if (!app.commandPaletteOpen) return;
  if (e.key === "Escape") {
    app.commandPaletteOpen = false;
  } else if (e.key === "ArrowDown") {
    e.preventDefault();
    if (filtered.value.length > 0) {
      activeIdx.value = (activeIdx.value + 1) % filtered.value.length;
    }
  } else if (e.key === "ArrowUp") {
    e.preventDefault();
    if (filtered.value.length > 0) {
      activeIdx.value = (activeIdx.value - 1 + filtered.value.length) % filtered.value.length;
    }
  } else if (e.key === "Enter" && !e.isComposing && e.keyCode !== 229) {
    const item = filtered.value[activeIdx.value];
    if (item) {
      e.preventDefault();
      execute(item);
    }
  }
}

onMounted(() => {
  window.addEventListener("keydown", handleGlobalKeydown);
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleGlobalKeydown);
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="app.commandPaletteOpen"
      class="cp-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="全局命令面板"
      @click.self="app.commandPaletteOpen = false"
    >
      <div class="cp-panel">
        <div class="cp-search-row">
          <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
            <circle cx="11" cy="11" r="7" />
            <path d="M21 21l-4.35-4.35" />
          </svg>
          <input
            ref="inputRef"
            v-model="query"
            type="text"
            class="cp-input"
            placeholder="搜索知识库、文档、笔记或输入快捷命令..."
          />
          <kbd class="cp-kbd">ESC</kbd>
        </div>

        <ul v-if="filtered.length > 0" class="cp-list" role="listbox">
          <li
            v-for="(item, idx) in filtered"
            :key="item.id"
            role="option"
            :aria-selected="idx === activeIdx"
            class="cp-item"
            :class="{ active: idx === activeIdx }"
            @mouseenter="activeIdx = idx"
            @click="execute(item)"
          >
            <div class="cp-item-main">
              <span class="cp-group">{{ item.group }}</span>
              <span class="cp-label">{{ item.label }}</span>
            </div>
            <span v-if="item.hint" class="cp-hint tabular-nums">{{ item.hint }}</span>
          </li>
        </ul>
        <p v-else class="cp-empty">没有找到匹配的命令或资料</p>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.cp-backdrop {
  position: fixed;
  inset: 0;
  z-index: 120;
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding: 12vh var(--sp-6) var(--sp-6);
  background: var(--modal-scrim);
  backdrop-filter: blur(4px);
}

.cp-panel {
  width: 100%;
  max-width: 560px;
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  box-shadow: var(--modal-shadow);
  overflow: hidden;
}

.cp-search-row {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
  padding: var(--sp-3) var(--sp-4);
  border-bottom: 1px solid var(--border-subtle);
}

.icon {
  width: 16px;
  height: 16px;
  color: var(--text-muted);
  flex-shrink: 0;
}

.cp-input {
  flex: 1;
  min-width: 0;
  border: none;
  background: transparent;
  font-size: 14px;
  color: var(--text-primary);
  outline: none;
}

.cp-kbd {
  font-family: var(--font-mono);
  font-size: 11px;
  padding: 2px 6px;
  border-radius: 4px;
  border: 1px solid var(--border-subtle);
  color: var(--text-muted);
}

.cp-list {
  list-style: none;
  margin: 0;
  padding: var(--sp-2);
  max-height: 360px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.cp-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  padding: var(--sp-2) var(--sp-3);
  border-radius: var(--radius-sm);
  cursor: pointer;
}

.cp-item.active {
  background: var(--accent-soft);
  color: var(--accent);
}

.cp-item-main {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  min-width: 0;
}

.cp-group {
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--bg-surface-muted);
  color: var(--text-muted);
  flex-shrink: 0;
}

.cp-label {
  font-size: 13px;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cp-hint {
  font-size: 12px;
  color: var(--text-muted);
  flex-shrink: 0;
}

.cp-empty {
  margin: 0;
  padding: var(--sp-6);
  text-align: center;
  font-size: 13px;
  color: var(--text-muted);
}
</style>
