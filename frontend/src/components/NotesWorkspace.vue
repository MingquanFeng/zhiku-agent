<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { api } from "../services/api";
import { useAppStore } from "../stores/app";
import type {
  AiAssistOut,
  NoteBacklinksOut,
  NoteItem,
  NoteOriginType,
  NoteVersionItem,
} from "../types/api";
import { downloadMarkdown } from "../utils/exportMd";
import { renderMarkdown } from "../utils/markdown";
import BaseModal from "./BaseModal.vue";
import KnowledgeGraphCanvas from "./KnowledgeGraphCanvas.vue";

const app = useAppStore();
const activeSubTab = ref<"notes" | "graph">("notes");

const createModalOpen = ref(false);
const editingNoteId = ref<number | null>(null);
const saving = ref(false);
const title = ref("");
const content = ref("");
const tagsInput = ref("");
const filterOrigin = ref(app.notesOriginFilter || "");
const filterTag = ref("");
const notesPage = ref(1);
const notesPageSize = ref(10);

const graphQuery = ref("");
const graphViewMode = ref<"canvas" | "list">("canvas");
const graphNodeTypeFilter = ref<"all" | "document" | "concept" | "note">("all");
const graphNodePage = ref(1);
const graphNodePageSize = 36;
const graphEdgePage = ref(1);
const graphEdgePageSize = 15;

const saveErr = ref<string | null>(null);
const aiWritingBusy = ref(false);
const aiInstruction = ref("");

const studioModalOpen = ref(false);
const studioMode = ref<"briefing" | "faq" | "mindmap" | "podcast">("briefing");
const studioTopic = ref("");
const studioBusy = ref(false);
const studioResult = ref<AiAssistOut | null>(null);
const speakingPodcast = ref(false);

const noteHistoryTarget = ref<NoteItem | null>(null);
const noteVersions = ref<NoteVersionItem[]>([]);
const backlinksMap = reactive<Record<number, NoteBacklinksOut>>({});

const ORIGIN_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "", label: "全部来源" },
  { value: "user_note", label: "用户笔记" },
  { value: "agent_summary", label: "问答沉淀" },
  { value: "agent_research", label: "研究报告" },
];

const ORIGIN_LABELS: Record<NoteOriginType, string> = {
  user_note: "用户笔记",
  agent_summary: "问答沉淀",
  agent_research: "研究报告",
};

const NODE_TYPE_LABELS: Record<string, string> = {
  knowledge_base: "知识库",
  document: "文档",
  note: "笔记",
  concept: "概念",
};

const NODE_TYPE_FILTERS: Array<{ value: "all" | "document" | "concept" | "note"; label: string }> = [
  { value: "all", label: "全部" },
  { value: "document", label: "文档" },
  { value: "concept", label: "概念" },
  { value: "note", label: "笔记" },
];

const notesTotalPages = computed(() => Math.max(1, Math.ceil(app.notes.length / notesPageSize.value)));
const pagedNotes = computed(() => {
  const start = (notesPage.value - 1) * notesPageSize.value;
  return app.notes.slice(start, start + notesPageSize.value);
});
const notesRangeText = computed(() => {
  const total = app.notes.length;
  if (total === 0) return "共 0 篇";
  const start = (notesPage.value - 1) * notesPageSize.value + 1;
  const end = Math.min(total, notesPage.value * notesPageSize.value);
  return `${start}–${end} / 共 ${total} 篇`;
});

const filteredGraphNodes = computed(() => {
  const nodes = app.knowledgeGraph?.nodes ?? [];
  if (graphNodeTypeFilter.value === "all") return nodes;
  return nodes.filter((n) => n.node_type === graphNodeTypeFilter.value);
});

const graphNodeTotalPages = computed(() =>
  Math.max(1, Math.ceil(filteredGraphNodes.value.length / graphNodePageSize)),
);

const pagedGraphNodes = computed(() => {
  const start = (graphNodePage.value - 1) * graphNodePageSize;
  return filteredGraphNodes.value.slice(start, start + graphNodePageSize);
});

const graphEdges = computed(() => app.knowledgeGraph?.edges ?? []);
const graphEdgeTotalPages = computed(() =>
  Math.max(1, Math.ceil(graphEdges.value.length / graphEdgePageSize)),
);
const pagedGraphEdges = computed(() => {
  const start = (graphEdgePage.value - 1) * graphEdgePageSize;
  return graphEdges.value.slice(start, start + graphEdgePageSize);
});

const filteredCanvasGraph = computed(() => {
  const g = app.knowledgeGraph;
  if (!g) return null;
  if (graphNodeTypeFilter.value === "all") return g;
  const allowedIds = new Set(filteredGraphNodes.value.map((n) => n.id));
  return {
    ...g,
    nodes: filteredGraphNodes.value,
    edges: g.edges.filter((e) => allowedIds.has(e.source_node_id) && allowedIds.has(e.target_node_id)),
  };
});

async function toggleNoteBacklinks(noteId: number) {
  if (backlinksMap[noteId]) {
    delete backlinksMap[noteId];
    return;
  }
  backlinksMap[noteId] = await api.getNoteBacklinks(noteId);
}

function insertWikilinkTarget(targetTitle: string) {
  content.value = `${content.value}${content.value.endsWith(" ") || !content.value ? "" : " "}[[${targetTitle}]]`;
}

async function runEditorAiAssist(mode: "continue" | "outline" | "polish") {
  if (!app.selectedKbId) return;
  aiWritingBusy.value = true;
  saveErr.value = null;
  try {
    const res = await api.aiWritingAssist({
      knowledge_base_id: app.selectedKbId,
      mode,
      instruction: aiInstruction.value.trim() || title.value.trim(),
      draft_content: content.value,
    });
    if (mode === "polish") {
      content.value = res.content;
    } else {
      content.value = content.value.trim() ? `${content.value.trim()}\n\n${res.content}` : res.content;
    }
  } catch (err) {
    saveErr.value = err instanceof Error ? err.message : "AI 辅助写作失败";
  } finally {
    aiWritingBusy.value = false;
  }
}

async function openNoteHistory(note: NoteItem) {
  noteHistoryTarget.value = note;
  noteVersions.value = await api.listNoteVersions(note.id);
}

async function handleRollbackNote(verNum: number) {
  if (!noteHistoryTarget.value) return;
  await api.rollbackNoteVersion(noteHistoryTarget.value.id, verNum);
  await app.fetchNotes(filterOrigin.value || null, filterTag.value.trim() || null);
  noteHistoryTarget.value = null;
}

async function generateStudioArtifact(saveAsNote = false) {
  if (!app.selectedKbId) return;
  stopPodcastSpeech();
  studioBusy.value = true;
  try {
    studioResult.value = await api.aiWritingAssist({
      knowledge_base_id: app.selectedKbId,
      mode: studioMode.value,
      instruction: studioTopic.value.trim(),
      save_as_note: saveAsNote,
    });
    if (saveAsNote) {
      await app.fetchNotes(filterOrigin.value || null, filterTag.value.trim() || null);
    }
  } finally {
    studioBusy.value = false;
  }
}

function playPodcastSpeech() {
  if (!("speechSynthesis" in window) || !studioResult.value) return;
  window.speechSynthesis.cancel();
  const turns = studioResult.value.dialogue.length
    ? studioResult.value.dialogue
    : [{ speaker: "A" as const, name: "知微", text: studioResult.value.content }];
  speakingPodcast.value = true;
  turns.forEach((turn, idx) => {
    const utter = new SpeechSynthesisUtterance(`${turn.name}说：${turn.text}`);
    utter.lang = "zh-CN";
    utter.pitch = turn.speaker === "A" ? 1.12 : 0.88;
    utter.rate = 1.05;
    if (idx === turns.length - 1) {
      utter.onend = () => {
        speakingPodcast.value = false;
      };
      utter.onerror = () => {
        speakingPodcast.value = false;
      };
    }
    window.speechSynthesis.speak(utter);
  });
}

function stopPodcastSpeech() {
  if ("speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
  speakingPodcast.value = false;
}

onBeforeUnmount(() => {
  stopPodcastSpeech();
});

function exportNoteMarkdown(note: NoteItem) {
  const tagsLine = note.tags?.length ? `标签：${note.tags.map((t) => `#${t}`).join(" ")}\n\n` : "";
  downloadMarkdown(note.title, `# ${note.title}\n\n${tagsLine}${note.content}\n`);
}

function nodeName(nodeId: number): string {
  const n = app.knowledgeGraph?.nodes.find((x) => x.id === nodeId);
  return n ? n.name : `#${nodeId}`;
}

function handleTagFilterEnter(e: KeyboardEvent) {
  if (e.isComposing || e.keyCode === 229) return;
  void applyFilters();
}

function handleGraphSearchEnter(e: KeyboardEvent) {
  if (e.isComposing || e.keyCode === 229) return;
  graphNodePage.value = 1;
  graphEdgePage.value = 1;
  void app.fetchKnowledgeGraph(graphQuery.value);
}

watch(
  () => app.notesOriginFilter,
  (val) => {
    filterOrigin.value = val;
  },
);

watch(
  () => app.selectedKbId,
  () => {
    notesPage.value = 1;
    graphNodePage.value = 1;
    graphEdgePage.value = 1;
    graphNodeTypeFilter.value = "all";
    if (!app.selectedKbId) {
      activeSubTab.value = "notes";
    }
  },
);

watch(notesTotalPages, (next) => {
  if (notesPage.value > next) notesPage.value = next;
});

watch(graphNodeTypeFilter, () => {
  graphNodePage.value = 1;
});

watch(graphNodeTotalPages, (next) => {
  if (graphNodePage.value > next) graphNodePage.value = next;
});

watch(graphEdgeTotalPages, (next) => {
  if (graphEdgePage.value > next) graphEdgePage.value = next;
});

onMounted(() => {
  if (app.backendOnline) {
    void app.fetchNotes(filterOrigin.value || null, filterTag.value.trim() || null);
  }
});

async function selectOriginFilter(val: string) {
  filterOrigin.value = val;
  await applyFilters();
}

async function applyFilters() {
  notesPage.value = 1;
  app.notesOriginFilter = filterOrigin.value;
  await app.fetchNotes(filterOrigin.value || null, filterTag.value.trim() || null);
}

function openCreateNoteModal() {
  editingNoteId.value = null;
  title.value = "";
  content.value = "";
  tagsInput.value = "";
  saveErr.value = null;
  createModalOpen.value = true;
}

function openEditNoteModal(note: NoteItem) {
  editingNoteId.value = note.id;
  title.value = note.title;
  content.value = note.content;
  tagsInput.value = (note.tags || []).join(", ");
  saveErr.value = null;
  createModalOpen.value = true;
}

async function submitNewNote() {
  if (!title.value.trim() || !content.value.trim()) return;
  saveErr.value = null;
  saving.value = true;
  const tags = tagsInput.value
    .split(/[,，]/)
    .map((s) => s.trim())
    .filter(Boolean);
  try {
    if (editingNoteId.value !== null) {
      await app.updateNote(editingNoteId.value, {
        title: title.value.trim(),
        content: content.value.trim(),
        tags,
      });
    } else {
      await app.createNote({
        title: title.value.trim(),
        content: content.value.trim(),
        origin_type: "user_note",
        tags,
      });
    }
    editingNoteId.value = null;
    title.value = "";
    content.value = "";
    tagsInput.value = "";
    createModalOpen.value = false;
  } catch (err) {
    saveErr.value = err instanceof Error ? err.message : "保存笔记失败";
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <section class="workspace" aria-label="知识笔记与图谱">
    <header class="ws-header">
      <div class="ws-header-main">
        <div class="ws-title-row">
          <h1 class="ws-title">知识笔记</h1>
          <div class="sub-tabs" role="tablist" aria-label="笔记与图谱视图切换">
            <button
              type="button"
              role="tab"
              :aria-selected="activeSubTab === 'notes'"
              class="sub-tab-btn"
              :class="{ active: activeSubTab === 'notes' }"
              @click="activeSubTab = 'notes'"
            >
              <span>笔记库</span>
              <span class="sub-tab-count tabular-nums">{{ app.notes.length }}</span>
            </button>
            <button
              v-if="app.selectedKb"
              type="button"
              role="tab"
              :aria-selected="activeSubTab === 'graph'"
              class="sub-tab-btn"
              :class="{ active: activeSubTab === 'graph' }"
              @click="activeSubTab = 'graph'"
            >
              <span>知识图谱</span>
              <span v-if="app.knowledgeGraph" class="sub-tab-count tabular-nums">
                {{ app.knowledgeGraph.nodes.length }}
              </span>
            </button>
          </div>
        </div>
        <p class="ws-subtitle">
          当前知识库：{{ app.selectedKb ? app.selectedKb.name : "全部" }} · 区分原始资料与生成笔记，支持双链与概念关联
        </p>
      </div>

      <div class="header-actions">
        <button
          v-if="app.selectedKb"
          type="button"
          class="secondary-btn"
          @click="studioModalOpen = true"
        >
          AI 简报 / 导图 / 播客
        </button>
        <button type="button" class="primary-btn" @click="openCreateNoteModal">
          <svg class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
            <path d="M12 5v14M5 12h14" />
          </svg>
          <span>新建双链笔记</span>
        </button>
      </div>
    </header>

    <!-- Tab 1：知识笔记库 -->
    <div v-if="activeSubTab === 'notes'" class="ws-panel" role="tabpanel" aria-label="笔记库">
      <div class="toolbar-card">
        <div class="segmented-group" role="group" aria-label="按来源类型筛选">
          <button
            v-for="opt in ORIGIN_OPTIONS"
            :key="opt.value || 'all'"
            type="button"
            class="seg-btn"
            :class="{ active: filterOrigin === opt.value }"
            @click="selectOriginFilter(opt.value)"
          >
            {{ opt.label }}
          </button>
        </div>
        <div class="toolbar-right">
          <label for="filter-tag" class="sr-only">按标签筛选</label>
          <input
            id="filter-tag"
            v-model="filterTag"
            type="search"
            class="toolbar-input"
            placeholder="输入标签后回车筛选..."
            @keydown.enter="handleTagFilterEnter"
          />
          <span class="meta-label tabular-nums">{{ notesRangeText }}</span>
        </div>
      </div>

      <div class="panel-scroll">
        <div v-if="pagedNotes.length > 0" class="notes-list">
          <article v-for="note in pagedNotes" :key="note.id" class="card note-card">
            <div class="note-head">
              <div class="note-title-row">
                <h2 class="card-title">{{ note.title }}</h2>
                <span class="origin-badge" :class="note.origin_type">
                  {{ ORIGIN_LABELS[note.origin_type] || note.origin_type }}
                </span>
              </div>
              <div class="note-card-actions">
                <button
                  type="button"
                  class="edit-btn"
                  :class="{ 'active-studio': !!backlinksMap[note.id] }"
                  @click="toggleNoteBacklinks(note.id)"
                >
                  双链关系
                </button>
                <button type="button" class="edit-btn" @click="openNoteHistory(note)">
                  历史版本
                </button>
                <button type="button" class="edit-btn" @click="exportNoteMarkdown(note)">
                  导出 MD
                </button>
                <button type="button" class="edit-btn" @click="openEditNoteModal(note)">
                  分屏编辑
                </button>
                <button type="button" class="danger-btn" @click="app.deleteNote(note.id)">
                  删除
                </button>
              </div>
            </div>

            <div v-if="note.tags?.length" class="tag-row">
              <span v-for="t in note.tags" :key="t" class="tag-chip">#{{ t }}</span>
            </div>

            <div v-if="backlinksMap[note.id]" class="backlinks-panel">
              <div class="tag-row">
                <span class="meta-label">反向链接（被引用）：</span>
                <template v-if="backlinksMap[note.id].backlinks.length > 0">
                  <button
                    v-for="bl in backlinksMap[note.id].backlinks"
                    :key="`bl-${bl.id}`"
                    type="button"
                    class="edit-btn"
                    @click="openEditNoteModal(app.notes.find((n) => n.id === bl.id) || note)"
                  >
                    ← [[{{ bl.title }}]]
                  </button>
                </template>
                <span v-else class="meta-label">暂无反向引用</span>
              </div>
              <div v-if="backlinksMap[note.id].outgoing_documents.length > 0" class="tag-row">
                <span class="meta-label">关联原文档：</span>
                <button
                  v-for="od in backlinksMap[note.id].outgoing_documents"
                  :key="`od-${od.id}`"
                  type="button"
                  class="edit-btn"
                  @click="app.openReaderForDocument(od.id)"
                >
                  打开《{{ od.title }}》
                </button>
              </div>
            </div>

            <div class="note-content md-body" v-html="renderMarkdown(note.content)" />
          </article>
        </div>

        <div v-else class="empty-card">
          <svg class="empty-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
            <path d="M12 20h9" />
            <path d="M16.5 3.5a2.121 2.121 0 1 1 3 3L7 19l-4 1 1-4L16.5 3.5z" />
          </svg>
          <p class="empty-title">
            {{ filterOrigin || filterTag.trim() ? "没有符合筛选条件的知识笔记" : "暂无知识笔记" }}
          </p>
          <p class="empty-desc">
            可在智能问答中点击「存为知识笔记」沉淀回答，或直接新建双链笔记、用 AI 生成知识简报。
          </p>
          <div class="empty-actions">
            <button type="button" class="primary-btn" @click="openCreateNoteModal">
              新建双链笔记
            </button>
            <button
              v-if="app.selectedKb"
              type="button"
              class="secondary-btn"
              @click="studioModalOpen = true"
            >
              AI 生成知识简报
            </button>
          </div>
        </div>
      </div>

      <footer v-if="app.notes.length > notesPageSize" class="pagination-bar" aria-label="笔记分页">
        <span class="meta-label tabular-nums">{{ notesRangeText }}</span>
        <div class="pagination-controls">
          <button
            type="button"
            class="page-btn"
            :disabled="notesPage <= 1"
            @click="notesPage -= 1"
          >
            上一页
          </button>
          <span class="meta-label tabular-nums">{{ notesPage }} / {{ notesTotalPages }}</span>
          <button
            type="button"
            class="page-btn"
            :disabled="notesPage >= notesTotalPages"
            @click="notesPage += 1"
          >
            下一页
          </button>
        </div>
      </footer>
    </div>

    <!-- Tab 2：知识图谱 -->
    <div v-else-if="app.selectedKb" class="ws-panel" role="tabpanel" aria-label="知识图谱">
      <div class="toolbar-card">
        <div class="toolbar-left">
          <label for="graph-search" class="sr-only">搜索图谱节点</label>
          <input
            id="graph-search"
            v-model="graphQuery"
            type="search"
            class="toolbar-input"
            placeholder="输入概念或文档名回车..."
            @keydown.enter="handleGraphSearchEnter"
          />
          <div class="segmented-group" role="group" aria-label="按节点类型筛选">
            <button
              v-for="ft in NODE_TYPE_FILTERS"
              :key="ft.value"
              type="button"
              class="seg-btn"
              :class="{ active: graphNodeTypeFilter === ft.value }"
              @click="graphNodeTypeFilter = ft.value"
            >
              {{ ft.label }}
            </button>
          </div>
        </div>

        <div class="toolbar-right">
          <div class="segmented-group" role="group" aria-label="图谱展示模式">
            <button
              type="button"
              class="seg-btn"
              :class="{ active: graphViewMode === 'canvas' }"
              @click="graphViewMode = 'canvas'"
            >
              画布视图
            </button>
            <button
              type="button"
              class="seg-btn"
              :class="{ active: graphViewMode === 'list' }"
              @click="graphViewMode = 'list'"
            >
              列表视图
            </button>
          </div>
          <button type="button" class="secondary-btn" @click="app.buildKnowledgeGraph()">
            构建 / 刷新图谱
          </button>
        </div>
      </div>

      <div class="panel-scroll">
        <template v-if="app.knowledgeGraph && app.knowledgeGraph.nodes.length > 0">
          <!-- 画布模式 -->
          <div v-if="graphViewMode === 'canvas'" class="card graph-canvas-card">
            <div v-if="filteredCanvasGraph && filteredCanvasGraph.nodes.length > 0">
              <p v-if="filteredCanvasGraph.nodes.length > 120" class="graph-hint">
                当前展示 {{ filteredCanvasGraph.nodes.length }} 个节点，节点较多时建议通过上方搜索框或类型筛选聚焦特定概念。
              </p>
              <KnowledgeGraphCanvas
                :graph="filteredCanvasGraph"
                @confirm-edge="app.confirmGraphEdge($event)"
                @ask-entity="app.askEntityFromGraph($event)"
              />
            </div>
            <p v-else class="empty-state">当前筛选条件下暂无节点。</p>
          </div>

          <!-- 分页列表模式 -->
          <div v-else class="graph-list-stack">
            <article class="card">
              <div class="note-head">
                <div class="note-title-row">
                  <h2 class="card-title">图谱节点</h2>
                  <span class="meta-label tabular-nums">
                    共 {{ filteredGraphNodes.length }} 个 · 点击节点可直接发起问答
                  </span>
                </div>
                <div v-if="graphNodeTotalPages > 1" class="pagination-controls">
                  <button
                    type="button"
                    class="page-btn"
                    :disabled="graphNodePage <= 1"
                    @click="graphNodePage -= 1"
                  >
                    上一页
                  </button>
                  <span class="meta-label tabular-nums">{{ graphNodePage }} / {{ graphNodeTotalPages }}</span>
                  <button
                    type="button"
                    class="page-btn"
                    :disabled="graphNodePage >= graphNodeTotalPages"
                    @click="graphNodePage += 1"
                  >
                    下一页
                  </button>
                </div>
              </div>

              <div v-if="pagedGraphNodes.length > 0" class="node-grid">
                <button
                  v-for="n in pagedGraphNodes"
                  :key="n.id"
                  type="button"
                  class="node-pill"
                  :title="`点击围绕「${n.name}」发起问答`"
                  @click="app.askEntityFromGraph(n.name)"
                >
                  <span class="node-type-tag" :class="n.node_type">
                    {{ NODE_TYPE_LABELS[n.node_type] || n.node_type }}
                  </span>
                  <span class="node-name">{{ n.name }}</span>
                </button>
              </div>
              <p v-else class="empty-state">当前筛选条件下暂无节点。</p>
            </article>

            <article v-if="graphEdges.length > 0" class="card">
              <div class="note-head">
                <div class="note-title-row">
                  <h2 class="card-title">概念关联</h2>
                  <span class="meta-label tabular-nums">共 {{ graphEdges.length }} 条</span>
                </div>
                <div v-if="graphEdgeTotalPages > 1" class="pagination-controls">
                  <button
                    type="button"
                    class="page-btn"
                    :disabled="graphEdgePage <= 1"
                    @click="graphEdgePage -= 1"
                  >
                    上一页
                  </button>
                  <span class="meta-label tabular-nums">{{ graphEdgePage }} / {{ graphEdgeTotalPages }}</span>
                  <button
                    type="button"
                    class="page-btn"
                    :disabled="graphEdgePage >= graphEdgeTotalPages"
                    @click="graphEdgePage += 1"
                  >
                    下一页
                  </button>
                </div>
              </div>
              <ul class="edge-list">
                <li v-for="e in pagedGraphEdges" :key="e.id" class="edge-row">
                  <span class="edge-text">
                    <strong>{{ nodeName(e.source_node_id) }}</strong>
                    <span class="edge-rel">{{ e.relation_type }}</span>
                    <strong>{{ nodeName(e.target_node_id) }}</strong>
                  </span>
                  <button
                    v-if="e.status === 'suggested'"
                    type="button"
                    class="edit-btn"
                    @click="app.confirmGraphEdge(e.id)"
                  >
                    确认关联
                  </button>
                  <span v-else class="origin-badge">已确认</span>
                </li>
              </ul>
            </article>
          </div>
        </template>

        <div v-else class="empty-card">
          <svg class="empty-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
            <circle cx="6" cy="6" r="3" />
            <circle cx="18" cy="6" r="3" />
            <circle cx="12" cy="18" r="3" />
            <path d="M8.5 7.5 11 15.5M15.5 7.5 13 15.5M9 6h6" />
          </svg>
          <p class="empty-title">暂无图谱节点</p>
          <p class="empty-desc">点击下方按钮自动提取当前知识库中的文档、概念与关联脉络。</p>
          <div class="empty-actions">
            <button type="button" class="primary-btn" @click="app.buildKnowledgeGraph()">
              构建知识图谱
            </button>
          </div>
        </div>
      </div>
    </div>

    <!-- 弹窗 1：左编辑 · 右实时预览分屏双链与 AI 写作工作台 -->
    <BaseModal
      :open="createModalOpen"
      :title="editingNoteId !== null ? '分屏编辑双链笔记' : '新建双链与 AI 辅助笔记'"
      subtitle="支持 [[文档或笔记名]] 双链引用，以及基于当前知识库的 AI 检索续写、大纲与润色"
      max-width="lg"
      :closeable="!saving"
      @close="createModalOpen = false"
    >
      <form id="new-note-modal-form" class="create-form" @submit.prevent="submitNewNote">
        <div class="split-top-row">
          <div class="field">
            <label for="note-title">笔记标题</label>
            <input id="note-title" v-model="title" type="text" required placeholder="例如：Agent 状态管理总结" />
          </div>
          <div class="field">
            <label for="note-tags">标签（逗号分隔）</label>
            <input id="note-tags" v-model="tagsInput" type="text" placeholder="例如：agent, langgraph" />
          </div>
        </div>

        <div v-if="app.selectedKb" class="ai-writer-bar">
          <input
            v-model="aiInstruction"
            type="text"
            class="ai-writer-input"
            placeholder="输入写作意图（可选），基于当前知识库检索证据..."
          />
          <button type="button" class="edit-btn" :disabled="aiWritingBusy" @click="runEditorAiAssist('outline')">
            AI 生成大纲
          </button>
          <button type="button" class="edit-btn" :disabled="aiWritingBusy" @click="runEditorAiAssist('continue')">
            AI 检索续写
          </button>
          <button type="button" class="edit-btn" :disabled="aiWritingBusy || !content.trim()" @click="runEditorAiAssist('polish')">
            润色草稿
          </button>
        </div>

        <div v-if="app.documents.length > 0 || app.notes.length > 0" class="tag-row">
          <span class="meta-label">快捷插入双链：</span>
          <button
            v-for="d in app.documents.slice(0, 5)"
            :key="`wl-d-${d.id}`"
            type="button"
            class="tag-chip clickable-chip"
            @click="insertWikilinkTarget(d.title)"
          >
            + [[{{ d.title.slice(0, 14) }}]]
          </button>
          <button
            v-for="n in app.notes.slice(0, 4)"
            :key="`wl-n-${n.id}`"
            type="button"
            class="tag-chip clickable-chip"
            @click="insertWikilinkTarget(n.title)"
          >
            + [[{{ n.title.slice(0, 14) }}]]
          </button>
        </div>

        <div class="split-editor-grid">
          <div class="field">
            <label for="note-content">Markdown 源码</label>
            <textarea id="note-content" v-model="content" rows="10" required placeholder="输入正文，用 [[标题]] 建立知识双链..." />
          </div>
          <div class="field">
            <label>实时渲染预览</label>
            <div class="live-preview-pane md-body" v-html="renderMarkdown(content || '（左侧输入后实时预览）')" />
          </div>
        </div>
        <p v-if="saveErr" class="err-text">{{ saveErr }}</p>
      </form>
      <template #footer>
        <button type="button" class="secondary-btn" :disabled="saving" @click="createModalOpen = false">
          取消
        </button>
        <button type="submit" form="new-note-modal-form" class="primary-btn" :disabled="saving">
          {{ saving ? "保存中..." : "保存笔记" }}
        </button>
      </template>
    </BaseModal>

    <!-- 弹窗 2：笔记历史版本列表与一键回滚 -->
    <BaseModal
      :open="noteHistoryTarget !== null"
      :title="`笔记历史版本：${noteHistoryTarget?.title || ''}`"
      subtitle="每次修改自动保留快照，可随时回滚至历史版本"
      max-width="md"
      @close="noteHistoryTarget = null"
    >
      <ul v-if="noteVersions.length > 0" class="edge-list">
        <li v-for="ver in noteVersions" :key="ver.version" class="edge-row">
          <div>
            <strong>v{{ ver.version }}</strong> · {{ ver.title }}
            <span class="meta-label">（{{ ver.content.slice(0, 46) }}...）</span>
          </div>
          <button type="button" class="secondary-btn" @click="handleRollbackNote(ver.version)">
            恢复此版
          </button>
        </li>
      </ul>
      <p v-else class="empty-state">该笔记暂无历史修改快照（编辑保存后将自动生成版本记录）。</p>
      <template #footer>
        <button type="button" class="primary-btn" @click="noteHistoryTarget = null">关闭</button>
      </template>
    </BaseModal>

    <!-- 弹窗 3：AI 成果与播客工作室 -->
    <BaseModal
      :open="studioModalOpen"
      :title="`AI 成果与播客工作室（${app.selectedKb?.name || ''}）`"
      subtitle="严格基于当前知识库真实资料生成简报、FAQ、结构导图或双人对话播客（支持原生语音朗读）"
      max-width="lg"
      @close="stopPodcastSpeech(); studioModalOpen = false"
    >
      <div class="create-form">
        <div class="tag-row">
          <button
            v-for="m in [
              { id: 'briefing', label: '核心知识简报' },
              { id: 'faq', label: '高频问答 FAQ' },
              { id: 'mindmap', label: '结构思维导图' },
              { id: 'podcast', label: 'Audio Overview 双人播客' },
            ]"
            :key="m.id"
            type="button"
            class="edit-btn"
            :class="{ 'active-studio': studioMode === m.id }"
            @click="studioMode = m.id as typeof studioMode"
          >
            {{ m.label }}
          </button>
        </div>
        <div class="ai-writer-bar">
          <input
            v-model="studioTopic"
            type="text"
            class="ai-writer-input"
            placeholder="聚焦主题（可选，留空则覆盖整个知识库核心脉络）"
          />
          <button type="button" class="primary-btn" :disabled="studioBusy" @click="generateStudioArtifact(false)">
            {{ studioBusy ? "生成中..." : "立即生成" }}
          </button>
        </div>

        <div v-if="studioResult" class="studio-output-box">
          <div class="note-head">
            <span class="origin-badge agent_summary">已生成成果</span>
            <div class="note-card-actions">
              <template v-if="studioResult.mode === 'podcast'">
                <button v-if="!speakingPodcast" type="button" class="edit-btn" @click="playPodcastSpeech">
                  双角色语音播报
                </button>
                <button v-else type="button" class="danger-btn" @click="stopPodcastSpeech">
                  停止播报
                </button>
              </template>
              <button
                type="button"
                class="edit-btn"
                @click="downloadMarkdown(`${app.selectedKb?.name || 'zhiku'}-${studioResult.mode}`, studioResult.content)"
              >
                导出 MD
              </button>
              <button type="button" class="primary-btn" :disabled="studioBusy" @click="generateStudioArtifact(true)">
                沉淀至笔记库
              </button>
            </div>
          </div>
          <div class="live-preview-pane md-body" v-html="renderMarkdown(studioResult.content)" />
        </div>
      </div>
      <template #footer>
        <button type="button" class="secondary-btn" @click="stopPodcastSpeech(); studioModalOpen = false">
          关闭
        </button>
      </template>
    </BaseModal>
  </section>
</template>

<style scoped>
.workspace {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-width: 0;
  min-height: 0;
}

.ws-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-4);
  padding: var(--sp-4) var(--sp-6);
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border-subtle);
  flex-wrap: wrap;
  flex-shrink: 0;
}

.ws-header-main {
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
  min-width: 0;
}

.ws-title-row {
  display: flex;
  align-items: center;
  gap: var(--sp-4);
  flex-wrap: wrap;
}

.ws-title {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  line-height: 1.3;
}

.ws-subtitle {
  margin: 0;
  font-size: 13px;
  color: var(--text-muted);
}

.header-actions {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  flex-wrap: wrap;
  flex-shrink: 0;
}

.sub-tabs {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
  padding: var(--sp-1);
  border-radius: var(--radius-sm);
  background: var(--bg-surface-muted);
  border: 1px solid var(--border-subtle);
}

.sub-tab-btn {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-2);
  height: 28px;
  padding: 0 var(--sp-3);
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: background var(--transition-fast), color var(--transition-fast);
}

.sub-tab-btn:hover {
  color: var(--text-primary);
}

.sub-tab-btn.active {
  background: var(--bg-surface);
  color: var(--accent);
  box-shadow: var(--shadow-card);
}

.sub-tab-count {
  font-size: 11px;
  padding: 1px var(--sp-2);
  border-radius: 999px;
  background: var(--bg-surface-muted);
  color: var(--text-muted);
}

.sub-tab-btn.active .sub-tab-count {
  background: var(--accent-soft);
  color: var(--accent);
}

.ws-panel {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
  padding: var(--sp-5) var(--sp-6) var(--sp-6);
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

.toolbar-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  padding: var(--sp-3) var(--sp-4);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-card);
  flex-wrap: wrap;
  flex-shrink: 0;
}

.toolbar-left,
.toolbar-right {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
  flex-wrap: wrap;
}

.segmented-group {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
  padding: 2px;
  border-radius: var(--radius-sm);
  background: var(--bg-surface-muted);
  border: 1px solid var(--border-subtle);
}

.seg-btn {
  height: 28px;
  padding: 0 var(--sp-3);
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background var(--transition-fast), color var(--transition-fast);
}

.seg-btn:hover {
  color: var(--text-primary);
}

.seg-btn.active {
  background: var(--bg-surface);
  color: var(--accent);
  box-shadow: var(--shadow-card);
}

.toolbar-input {
  height: 32px;
  width: 220px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 12px;
}

.toolbar-input:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.panel-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.card {
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
  padding: var(--sp-4);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-card);
}

.card-title {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
}

.notes-list,
.graph-list-stack {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
}

.note-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  flex-wrap: wrap;
}

.note-title-row {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  min-width: 0;
  flex-wrap: wrap;
}

.origin-badge {
  font-size: 12px;
  padding: 2px var(--sp-2);
  border-radius: 999px;
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
}

.origin-badge.agent_research,
.origin-badge.agent_summary {
  background: var(--accent-soft);
  color: var(--accent);
}

.note-content {
  word-break: break-word;
  color: var(--text-secondary);
  line-height: 1.65;
}

.note-content :deep(p) {
  margin: 0 0 var(--sp-2);
}

.note-content :deep(p:last-child) {
  margin-bottom: 0;
}

.note-content :deep(ul),
.note-content :deep(ol) {
  margin: 0 0 var(--sp-2);
  padding-left: var(--sp-5);
}

.note-content :deep(code) {
  font-family: var(--font-mono);
  font-size: 12px;
  padding: 1px 4px;
  border-radius: 4px;
  background: var(--bg-surface-muted);
}

.note-card-actions {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  flex-wrap: wrap;
  flex-shrink: 0;
}

.empty-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: var(--sp-3);
  padding: var(--sp-8) var(--sp-6);
  background: var(--bg-surface);
  border: 1px dashed var(--border-strong);
  border-radius: var(--radius-md);
  text-align: center;
}

.empty-icon {
  width: 36px;
  height: 36px;
  color: var(--text-muted);
  opacity: 0.7;
}

.empty-title {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--text-primary);
}

.empty-desc {
  margin: 0;
  max-width: 440px;
  font-size: 13px;
  color: var(--text-muted);
  line-height: 1.6;
}

.empty-actions {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  margin-top: var(--sp-1);
}

/* 图谱节点分页网格 */
.graph-canvas-card {
  padding: var(--sp-4);
}

.graph-hint {
  margin: 0 0 var(--sp-3);
  padding: var(--sp-2) var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 12px;
}

.node-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: var(--sp-2);
}

.node-pill {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  min-width: 0;
  padding: var(--sp-2) var(--sp-3);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  transition: background var(--transition-fast), border-color var(--transition-fast);
}

.node-pill:hover {
  background: var(--bg-hover);
  border-color: var(--border-strong);
}

.node-type-tag {
  font-size: 11px;
  font-weight: 500;
  padding: 1px var(--sp-2);
  border-radius: 999px;
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  flex-shrink: 0;
}

.node-type-tag.document {
  background: var(--card-icon-blue-bg);
  color: var(--card-icon-blue-fg);
}

.node-type-tag.concept {
  background: var(--card-icon-purple-bg);
  color: var(--card-icon-purple-fg);
}

.node-type-tag.note {
  background: var(--card-icon-teal-bg);
  color: var(--card-icon-teal-fg);
}

.node-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.edge-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.edge-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  padding: var(--sp-2) var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
  font-size: 13px;
}

.edge-text {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-2);
  flex-wrap: wrap;
}

.edge-rel {
  font-size: 12px;
  padding: 1px var(--sp-2);
  border-radius: 999px;
  background: var(--bg-surface-muted);
  color: var(--text-muted);
}

.pagination-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  padding: var(--sp-3) var(--sp-4);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  flex-shrink: 0;
}

.pagination-controls {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-2);
}

.page-btn {
  height: 28px;
  padding: 0 var(--sp-2);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
  transition: background var(--transition-fast), border-color var(--transition-fast);
}

.page-btn:hover:not(:disabled) {
  background: var(--bg-hover);
  border-color: var(--border-strong);
  color: var(--text-primary);
}

.page-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

/* 按钮与表单统一规范 */
.primary-btn,
.secondary-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: var(--sp-1);
  height: 32px;
  padding: 0 var(--sp-3);
  border-radius: var(--radius-sm);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  flex-shrink: 0;
  transition: background var(--transition-fast), border-color var(--transition-fast);
}

.primary-btn {
  border: none;
  background: var(--accent);
  color: var(--accent-text);
}

.primary-btn:hover:not(:disabled) {
  background: var(--accent-hover);
}

.secondary-btn {
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  color: var(--text-secondary);
}

.secondary-btn:hover:not(:disabled) {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.edit-btn,
.danger-btn {
  height: 28px;
  padding: 0 var(--sp-2);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  font-size: 12px;
  cursor: pointer;
  transition: background var(--transition-fast), color var(--transition-fast);
}

.edit-btn {
  color: var(--text-secondary);
}

.edit-btn:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.danger-btn {
  color: var(--status-err-fg);
}

.danger-btn:hover {
  background: var(--status-err-bg);
}

.primary-btn:disabled,
.secondary-btn:disabled,
.edit-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.create-form {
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

.field input,
.field textarea {
  padding: var(--sp-2) var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
}

.field input {
  height: 36px;
}

.field input:focus,
.field textarea:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.split-top-row,
.split-editor-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--sp-3);
}

.ai-writer-bar {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  flex-wrap: wrap;
}

.ai-writer-input {
  flex: 1;
  min-width: 180px;
  height: 32px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  font-size: 12px;
}

.live-preview-pane {
  height: 220px;
  overflow-y: auto;
  padding: var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
  font-size: 13px;
  line-height: 1.6;
}

.backlinks-panel,
.studio-output-box {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  padding: var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
}

.tag-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--sp-2);
}

.tag-chip {
  font-size: 12px;
  padding: 2px var(--sp-2);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
  color: var(--text-muted);
}

.clickable-chip {
  cursor: pointer;
}

.clickable-chip:hover,
.active-studio {
  border-color: var(--accent);
  color: var(--accent);
  background: var(--accent-soft);
}

.meta-label {
  font-size: 12px;
  color: var(--text-muted);
}

.err-text {
  margin: 0;
  font-size: 12px;
  color: var(--status-err-fg);
}

.empty-state {
  margin: 0;
  padding: var(--sp-6) 0;
  text-align: center;
  color: var(--text-muted);
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

.icon-sm {
  width: 14px;
  height: 14px;
}

@media (max-width: 720px) {
  .ws-header {
    padding: var(--sp-4);
  }

  .ws-panel {
    padding: var(--sp-4);
  }

  .toolbar-input {
    width: 100%;
  }

  .split-top-row,
  .split-editor-grid {
    grid-template-columns: 1fr;
  }
}
</style>
