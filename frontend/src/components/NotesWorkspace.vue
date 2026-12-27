<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useAppStore } from "../stores/app";
import type { NoteOriginType } from "../types/api";

const app = useAppStore();
const creating = ref(false);
const title = ref("");
const content = ref("");
const tagsInput = ref("");
const filterOrigin = ref("");
const filterTag = ref("");
const graphQuery = ref("");
const saveErr = ref<string | null>(null);

function nodeName(nodeId: number): string {
  const n = app.knowledgeGraph?.nodes.find((x) => x.id === nodeId);
  return n ? n.name : `#${nodeId}`;
}

const ORIGIN_LABELS: Record<NoteOriginType, string> = {
  user_note: "用户笔记",
  agent_summary: "问答沉淀",
  agent_research: "研究报告",
};

onMounted(() => {
  if (app.backendOnline) {
    void app.fetchNotes();
  }
});

async function applyFilters() {
  await app.fetchNotes(filterOrigin.value || null, filterTag.value.trim() || null);
}

async function submitNewNote() {
  if (!title.value.trim() || !content.value.trim()) return;
  saveErr.value = null;
  const tags = tagsInput.value
    .split(/[,，]/)
    .map((s) => s.trim())
    .filter(Boolean);
  try {
    await app.createNote({
      title: title.value.trim(),
      content: content.value.trim(),
      origin_type: "user_note",
      tags,
    });
    title.value = "";
    content.value = "";
    tagsInput.value = "";
    creating.value = false;
  } catch (err) {
    saveErr.value = err instanceof Error ? err.message : "保存笔记失败";
  }
}
</script>

<template>
  <section class="workspace" aria-label="知识笔记">
    <header class="ws-header">
      <div>
        <h1 class="ws-title">知识笔记</h1>
        <p class="ws-subtitle">
          当前知识库：{{ app.selectedKb ? app.selectedKb.name : "全部" }} ·
          共 <span class="tabular-nums">{{ app.notes.length }}</span> 篇（区分原始资料与生成笔记）
        </p>
      </div>
      <button type="button" class="primary-btn" @click="creating = !creating">
        {{ creating ? "取消新建" : "新建笔记" }}
      </button>
    </header>

    <div class="ws-body">
      <form v-if="creating" class="card create-form" @submit.prevent="submitNewNote">
        <h2 class="card-title">新建用户笔记</h2>
        <div class="field">
          <label for="note-title">笔记标题</label>
          <input id="note-title" v-model="title" type="text" required placeholder="例如：Agent 状态管理总结" />
        </div>
        <div class="field">
          <label for="note-content">Markdown 正文</label>
          <textarea id="note-content" v-model="content" rows="5" required placeholder="记录核心知识点..." />
        </div>
        <div class="field">
          <label for="note-tags">标签（逗号分隔，可选）</label>
          <input id="note-tags" v-model="tagsInput" type="text" placeholder="例如：agent, langgraph" />
        </div>
        <p v-if="saveErr" class="err-text">{{ saveErr }}</p>
        <div class="form-actions">
          <button type="submit" class="primary-btn">保存笔记</button>
        </div>
      </form>

      <div class="filter-bar">
        <div class="filter-field">
          <label for="filter-origin">来源类型</label>
          <select id="filter-origin" v-model="filterOrigin" @change="applyFilters">
            <option value="">全部来源</option>
            <option value="user_note">用户笔记</option>
            <option value="agent_summary">问答/文档摘要</option>
            <option value="agent_research">研究报告</option>
          </select>
        </div>
        <div class="filter-field">
          <label for="filter-tag">按标签筛选</label>
          <input
            id="filter-tag"
            v-model="filterTag"
            type="text"
            placeholder="输入标签后回车"
            @keyup.enter="applyFilters"
          />
        </div>
      </div>

      <div v-if="app.notes.length > 0" class="notes-list">
        <article v-for="note in app.notes" :key="note.id" class="card note-card">
          <div class="note-head">
            <div class="note-title-row">
              <h2 class="card-title">{{ note.title }}</h2>
              <span class="origin-badge" :class="note.origin_type">
                {{ ORIGIN_LABELS[note.origin_type] || note.origin_type }}
              </span>
            </div>
            <button type="button" class="danger-btn" @click="app.deleteNote(note.id)">
              删除
            </button>
          </div>
          <div v-if="note.tags?.length" class="tag-row">
            <span v-for="t in note.tags" :key="t" class="tag-chip">#{{ t }}</span>
          </div>
          <div class="note-content">{{ note.content }}</div>
        </article>
      </div>
      <p v-else class="empty-state">暂无知识笔记，可在问答中点击「存为知识笔记」或右上角新建。</p>

      <article v-if="app.selectedKb" class="card">
        <div class="note-head">
          <h2 class="card-title">知识图谱（概念与关联）</h2>
          <button type="button" class="secondary-btn" @click="app.buildKnowledgeGraph()">
            构建 / 刷新图谱
          </button>
        </div>
        <div class="filter-bar">
          <div class="filter-field">
            <label for="graph-search">搜索节点</label>
            <input
              id="graph-search"
              v-model="graphQuery"
              type="text"
              placeholder="输入概念或文档名回车"
              @keyup.enter="app.fetchKnowledgeGraph(graphQuery)"
            />
          </div>
        </div>
        <template v-if="app.knowledgeGraph">
          <div class="tag-row">
            <span v-for="n in app.knowledgeGraph.nodes" :key="n.id" class="tag-chip">
              [{{ n.node_type }}] {{ n.name }}
            </span>
          </div>
          <ul v-if="app.knowledgeGraph.edges.length > 0" class="edge-list">
            <li v-for="e in app.knowledgeGraph.edges" :key="e.id" class="edge-row">
              <span>
                {{ nodeName(e.source_node_id) }} —<em>{{ e.relation_type }}</em>→ {{ nodeName(e.target_node_id) }}
              </span>
              <button
                v-if="e.status === 'suggested'"
                type="button"
                class="secondary-btn"
                @click="app.confirmGraphEdge(e.id)"
              >
                确认关联
              </button>
              <span v-else class="origin-badge">已确认</span>
            </li>
          </ul>
        </template>
      </article>
    </div>
  </section>
</template>

<style scoped>
.workspace {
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

.ws-body {
  display: flex;
  flex-direction: column;
  gap: var(--sp-6);
  padding: var(--sp-5) var(--sp-6) var(--sp-6);
  overflow-y: auto;
  flex: 1;
}

.card {
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
  padding: var(--sp-4);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
}

.card-title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}

.field {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.field label {
  font-size: 12px;
  color: var(--text-secondary);
}

.field input,
.field textarea {
  padding: var(--sp-2) var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
}

.field input {
  height: 36px;
}

.notes-list {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
}

.note-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
}

.note-title-row {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
}

.origin-badge {
  font-size: 12px;
  padding: 2px var(--sp-2);
  border-radius: 999px;
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
}

.origin-badge.agent_research {
  background: var(--accent-soft);
  color: var(--accent);
}

.note-content {
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--text-secondary);
}

.primary-btn {
  height: 36px;
  padding: 0 var(--sp-4);
  border: none;
  border-radius: var(--radius-sm);
  background: var(--accent);
  color: var(--accent-text);
  font-weight: 500;
  cursor: pointer;
}

.danger-btn {
  height: 28px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  color: var(--status-err-fg);
  font-size: 12px;
  cursor: pointer;
}

.err-text {
  margin: 0;
  font-size: 12px;
  color: var(--status-err-fg);
}

.empty-state {
  margin: 0;
  padding: var(--sp-8) 0;
  text-align: center;
  color: var(--text-muted);
}

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  gap: var(--sp-4);
  align-items: flex-end;
}

.filter-field {
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
}

.filter-field label {
  font-size: 12px;
  color: var(--text-secondary);
}

.filter-field select,
.filter-field input {
  height: 32px;
  padding: 0 var(--sp-2);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
}

.tag-row {
  display: flex;
  flex-wrap: wrap;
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

.secondary-btn {
  height: 28px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  font-size: 12px;
  cursor: pointer;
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
</style>
