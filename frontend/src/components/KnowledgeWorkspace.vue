<script setup lang="ts">
import { invoke } from "@tauri-apps/api/core";
import { ref } from "vue";
import { useAppStore } from "../stores/app";

const app = useAppStore();
const importMode = ref<"file" | "text" | "url">("file");
const filePath = ref("");
const textTitle = ref("");
const textContent = ref("");
const webUrl = ref("");
const importing = ref(false);
const picking = ref(false);
const importMsg = ref<string | null>(null);
const importErr = ref<string | null>(null);
const docActionMsg = ref<string | null>(null);
const editingKb = ref(false);
const editKbName = ref("");
const editKbDesc = ref("");
const savingKb = ref(false);
const confirmDeleteKb = ref(false);
const deletingKb = ref(false);
const kbManageErr = ref<string | null>(null);

function startEditKb() {
  if (!app.selectedKb) return;
  kbManageErr.value = null;
  confirmDeleteKb.value = false;
  editKbName.value = app.selectedKb.name;
  editKbDesc.value = app.selectedKb.description ?? "";
  editingKb.value = true;
}

async function submitEditKb() {
  if (!app.selectedKb) return;
  const name = editKbName.value.trim();
  if (!name) return;
  kbManageErr.value = null;
  savingKb.value = true;
  try {
    await app.updateKb(app.selectedKb.id, {
      name,
      description: editKbDesc.value.trim() || null,
    });
    editingKb.value = false;
  } catch (err) {
    kbManageErr.value = err instanceof Error ? err.message : "更新知识库失败";
  } finally {
    savingKb.value = false;
  }
}

async function submitDeleteKb() {
  if (!app.selectedKb) return;
  kbManageErr.value = null;
  deletingKb.value = true;
  try {
    await app.deleteKb(app.selectedKb.id);
    confirmDeleteKb.value = false;
    editingKb.value = false;
  } catch (err) {
    kbManageErr.value = err instanceof Error ? err.message : "删除知识库失败";
  } finally {
    deletingKb.value = false;
  }
}

async function browseLocalPath(directory: boolean) {
  importErr.value = null;
  picking.value = true;
  try {
    const selected = await invoke<string | null>("pick_local_path", { directory });
    if (selected) {
      filePath.value = selected;
    }
  } catch (err) {
    importErr.value =
      err instanceof Error
        ? `无法打开系统选择器（请手动输入绝对路径）：${err.message}`
        : "无法打开系统选择器，请手动输入绝对路径";
  } finally {
    picking.value = false;
  }
}

async function handleRefreshDoc() {
  docActionMsg.value = null;
  const res = await app.refreshSelectedDoc();
  if (res) {
    docActionMsg.value = res.changed
      ? `已更新至版本 v${res.version}（建议重建索引）`
      : `源文件未变化（v${res.version}）`;
  }
}

async function handleSummarizeDoc() {
  docActionMsg.value = null;
  const note = await app.summarizeSelectedDoc();
  if (note) {
    docActionMsg.value = `已生成摘要笔记「${note.title}」`;
  }
}

async function submitImport() {
  importMsg.value = null;
  importErr.value = null;
  importing.value = true;
  try {
    if (importMode.value === "file") {
      await app.importPathOrText({ filePath: filePath.value });
      filePath.value = "";
    } else if (importMode.value === "url") {
      await app.importPathOrText({ webUrl: webUrl.value });
      webUrl.value = "";
    } else {
      await app.importPathOrText({
        textTitle: textTitle.value,
        textContent: textContent.value,
      });
      textTitle.value = "";
      textContent.value = "";
    }
    importMsg.value = `导入任务完成（状态：${app.activeJob?.status ?? "unknown"}）`;
  } catch (err) {
    importErr.value = err instanceof Error ? err.message : "导入失败";
  } finally {
    importing.value = false;
  }
}
</script>

<template>
  <section class="workspace" aria-label="知识库管理">
    <header class="ws-header">
      <div class="ws-header-main">
        <h1 class="ws-title">{{ app.selectedKb ? app.selectedKb.name : "知识库管理" }}</h1>
        <p class="ws-subtitle">
          <template v-if="app.selectedKb">
            <span class="tabular-nums">{{ app.selectedKb.document_count }}</span> 篇文档 ·
            <span class="tabular-nums">{{ app.selectedKb.chunk_count }}</span> 个片段 ·
            索引状态：{{ app.selectedKb.index_status }}
          </template>
          <template v-else>请先在左侧选择或创建一个知识库</template>
        </p>
      </div>
      <div v-if="app.selectedKb" class="header-actions">
        <button type="button" class="secondary-btn" @click="app.runHealthCheck()">
          健康检查
        </button>
        <button type="button" class="secondary-btn" @click="app.reindexSelectedKb()">
          重建索引
        </button>
        <button type="button" class="secondary-btn" @click="startEditKb">
          编辑
        </button>
        <button
          type="button"
          class="danger-btn"
          @click="confirmDeleteKb = !confirmDeleteKb; editingKb = false; kbManageErr = null"
        >
          删除
        </button>
      </div>
    </header>

    <div v-if="app.selectedKb" class="ws-body">
      <article v-if="editingKb" class="card">
        <div class="card-head">
          <h2 class="card-title">编辑知识库</h2>
        </div>
        <form class="import-form" @submit.prevent="submitEditKb">
          <div class="field">
            <label for="edit-kb-name">知识库名称</label>
            <input id="edit-kb-name" v-model="editKbName" type="text" required />
          </div>
          <div class="field">
            <label for="edit-kb-desc">说明（可选）</label>
            <input id="edit-kb-desc" v-model="editKbDesc" type="text" placeholder="知识库用途简述" />
          </div>
          <div class="form-actions">
            <button type="submit" class="primary-btn" :disabled="savingKb || !editKbName.trim()">
              {{ savingKb ? "保存中..." : "保存修改" }}
            </button>
            <button type="button" class="secondary-btn" @click="editingKb = false">
              取消
            </button>
            <span v-if="kbManageErr" class="msg-err">{{ kbManageErr }}</span>
          </div>
        </form>
      </article>

      <article v-if="confirmDeleteKb" class="card danger-card">
        <div class="card-head">
          <h2 class="card-title">确认删除知识库「{{ app.selectedKb.name }}」？</h2>
        </div>
        <p class="danger-desc">
          将移除该知识库及其文档/切片/索引记录（不会删除你电脑上的原始文件），此操作不可撤销。
        </p>
        <div class="form-actions">
          <button
            type="button"
            class="danger-solid-btn"
            :disabled="deletingKb"
            @click="submitDeleteKb"
          >
            {{ deletingKb ? "删除中..." : "确认删除" }}
          </button>
          <button type="button" class="secondary-btn" @click="confirmDeleteKb = false">
            取消
          </button>
          <span v-if="kbManageErr" class="msg-err">{{ kbManageErr }}</span>
        </div>
      </article>
      <article v-if="app.healthReport" class="card">
        <div class="card-head">
          <h2 class="card-title">
            知识库健康报告（{{ app.healthReport.healthy ? "状态健康" : "发现待处理项" }}）
          </h2>
          <span class="meta-text tabular-nums">
            {{ app.healthReport.document_count }} 篇文档 · {{ app.healthReport.chunk_count }} 片段
          </span>
        </div>
        <ul v-if="app.healthReport.issues.length > 0" class="issue-list">
          <li v-for="(iss, idx) in app.healthReport.issues" :key="idx" class="issue-item">
            <span class="issue-code">[{{ iss.code }}]</span>
            <span>{{ iss.message }}</span>
          </li>
        </ul>
        <p v-else class="msg-ok">未发现缺失文件、重复文档或索引异常。</p>
      </article>
      <article class="card">
        <div class="card-head">
          <h2 class="card-title">导入知识资料</h2>
          <div class="mode-switch" role="tablist" aria-label="导入方式">
            <button
              type="button"
              role="tab"
              :aria-selected="importMode === 'file'"
              class="pill-btn"
              :class="{ active: importMode === 'file' }"
              @click="importMode = 'file'"
            >
              本地路径
            </button>
            <button
              type="button"
              role="tab"
              :aria-selected="importMode === 'text'"
              class="pill-btn"
              :class="{ active: importMode === 'text' }"
              @click="importMode = 'text'"
            >
              粘贴文本
            </button>
            <button
              type="button"
              role="tab"
              :aria-selected="importMode === 'url'"
              class="pill-btn"
              :class="{ active: importMode === 'url' }"
              @click="importMode = 'url'"
            >
              网页链接
            </button>
          </div>
        </div>

        <form class="import-form" @submit.prevent="submitImport">
          <div v-if="importMode === 'file'" class="field">
            <label for="import-path">文件或文件夹绝对路径（支持 .pdf / .docx / .md / .txt 等）</label>
            <div class="path-input-row">
              <input
                id="import-path"
                v-model="filePath"
                type="text"
                required
                placeholder="/Users/.../notes"
              />
              <button
                type="button"
                class="secondary-btn"
                :disabled="picking || importing"
                @click="browseLocalPath(false)"
              >
                选择文件
              </button>
              <button
                type="button"
                class="secondary-btn"
                :disabled="picking || importing"
                @click="browseLocalPath(true)"
              >
                选择目录
              </button>
            </div>
          </div>

          <div v-else-if="importMode === 'url'" class="field">
            <label for="import-url">网页地址（仅支持 http:// 或 https://）</label>
            <input
              id="import-url"
              v-model="webUrl"
              type="url"
              required
              placeholder="https://example.com/article"
            />
          </div>

          <template v-else>
            <div class="field">
              <label for="import-text-title">资料标题</label>
              <input
                id="import-text-title"
                v-model="textTitle"
                type="text"
                required
                placeholder="例如：LangChain 中间件笔记"
              />
            </div>
            <div class="field">
              <label for="import-text-content">正文内容</label>
              <textarea
                id="import-text-content"
                v-model="textContent"
                rows="4"
                required
                placeholder="粘贴 Markdown 或纯文本内容..."
              />
            </div>
          </template>

          <div class="form-actions">
            <button type="submit" class="primary-btn" :disabled="importing">
              {{ importing ? "导入与索引中..." : "开始导入" }}
            </button>
            <span v-if="importMsg" class="msg-ok">{{ importMsg }}</span>
            <span v-if="importErr" class="msg-err">{{ importErr }}</span>
          </div>
        </form>
      </article>

      <article class="card">
        <div class="card-head">
          <h2 class="card-title">文档列表</h2>
          <span class="meta-text tabular-nums">共 {{ app.documents.length }} 篇</span>
        </div>

        <ul v-if="app.documents.length > 0" class="doc-list">
          <li v-for="doc in app.documents" :key="doc.id">
            <button
              type="button"
              class="doc-row"
              :class="{ active: app.selectedDoc?.id === doc.id }"
              @click="app.openDocument(doc.id)"
            >
              <span class="doc-title">{{ doc.title }}</span>
              <span class="doc-type">{{ doc.file_type || "text" }}</span>
            </button>
          </li>
        </ul>
        <p v-else class="empty-state">当前知识库暂无文档，可在上方导入本地资料。</p>
      </article>

      <article v-if="app.selectedDoc" class="card">
        <div class="card-head">
          <h2 class="card-title">片段预览：{{ app.selectedDoc.title }}</h2>
          <div class="doc-actions">
            <button type="button" class="pill-btn" @click="handleRefreshDoc">检查更新</button>
            <button type="button" class="pill-btn" @click="handleSummarizeDoc">生成摘要</button>
          </div>
        </div>
        <p class="meta-text tabular-nums">
          状态：{{ app.selectedDoc.parse_status || "unknown" }} · {{ app.selectedDocChunks.length }} 个片段 ·
          共 {{ app.selectedDocVersions.length }} 个版本
        </p>
        <p v-if="docActionMsg" class="msg-ok">{{ docActionMsg }}</p>
        <div v-if="app.selectedDocRelated.length > 0" class="related-row">
          <span class="meta-text">关联文档：</span>
          <button
            v-for="rel in app.selectedDocRelated"
            :key="rel.document_id"
            type="button"
            class="pill-btn"
            @click="app.openDocument(rel.document_id)"
          >
            {{ rel.title }}
          </button>
        </div>
        <div class="chunk-list">
          <div v-for="chunk in app.selectedDocChunks" :key="chunk.id" class="chunk-item">
            <div class="chunk-meta tabular-nums">
              <span>#{{ chunk.chunk_index }}</span>
              <span v-if="chunk.title_path?.length">{{ chunk.title_path.join(" / ") }}</span>
            </div>
            <p class="chunk-content">{{ chunk.content }}</p>
          </div>
        </div>
      </article>
    </div>

    <div v-else class="ws-body">
      <article class="card empty-kb-card">
        <div class="card-head">
          <h2 class="card-title">还没有选中知识库</h2>
        </div>
        <p class="empty-state">
          知识库用于按主题或书籍隔离存放资料。点击下方按钮或左侧边栏「知识库」右上角 + 号创建一个新知识库，然后即可导入本地 PDF / Markdown / TXT 文件、粘贴文本或网页链接。
        </p>
        <div class="form-actions">
          <button type="button" class="primary-btn" @click="app.triggerCreateKb()">
            立即创建知识库
          </button>
        </div>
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
  flex-wrap: wrap;
  gap: var(--sp-3) var(--sp-4);
  padding: var(--sp-4) var(--sp-6);
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border-subtle);
}

.ws-header-main {
  min-width: 0;
  flex: 1;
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
  gap: var(--sp-4);
  padding: var(--sp-4);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
}

.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
}

.card-title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}

.mode-switch {
  display: flex;
  gap: var(--sp-1);
}

.pill-btn {
  height: 28px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-subtle);
  border-radius: 999px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
}

.pill-btn.active {
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent);
  font-weight: 500;
}

.import-form {
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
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

.path-input-row {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  flex-wrap: wrap;
}

.path-input-row input {
  flex: 1;
  min-width: 220px;
}

.path-input-row .secondary-btn {
  flex-shrink: 0;
}

.form-actions {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
}

.primary-btn,
.secondary-btn {
  height: 36px;
  padding: 0 var(--sp-4);
  border-radius: var(--radius-sm);
  font-weight: 500;
  cursor: pointer;
}

.primary-btn {
  border: none;
  background: var(--accent);
  color: var(--accent-text);
}

.primary-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.secondary-btn {
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  color: var(--text-primary);
}

.msg-ok {
  font-size: 12px;
  color: var(--status-ok-fg);
}

.msg-err {
  font-size: 12px;
  color: var(--status-err-fg);
}

.meta-text {
  font-size: 12px;
  color: var(--text-muted);
}

.doc-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.doc-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  width: 100%;
  padding: var(--sp-2) var(--sp-3);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  cursor: pointer;
  text-align: left;
}

.doc-row:hover {
  background: var(--bg-hover);
}

.doc-row.active {
  border-color: var(--accent);
  background: var(--bg-active);
}

.doc-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.doc-type {
  font-size: 12px;
  color: var(--text-muted);
}

.chunk-list {
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
}

.chunk-item {
  padding: var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
}

.chunk-meta {
  display: flex;
  gap: var(--sp-2);
  font-size: 12px;
  color: var(--text-muted);
  margin-bottom: var(--sp-1);
}

.chunk-content {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
}

.empty-state {
  margin: 0;
  padding: var(--sp-8) 0;
  text-align: center;
  color: var(--text-muted);
}

.header-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--sp-2);
  flex-shrink: 0;
}

.header-actions .secondary-btn,
.header-actions .danger-btn {
  height: 32px;
  padding: 0 var(--sp-3);
  font-size: 13px;
  white-space: nowrap;
}

.doc-actions,
.related-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--sp-2);
}

.issue-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.issue-item {
  display: flex;
  gap: var(--sp-2);
  font-size: 13px;
  color: var(--status-warn-fg);
}

.issue-code {
  font-family: var(--font-mono);
}

.danger-btn,
.danger-solid-btn {
  height: 36px;
  padding: 0 var(--sp-4);
  border-radius: var(--radius-sm);
  font-weight: 500;
  cursor: pointer;
}

.danger-btn {
  border: 1px solid var(--status-err-fg);
  background: transparent;
  color: var(--status-err-fg);
}

.danger-solid-btn {
  border: none;
  background: var(--status-err-fg);
  color: #ffffff;
}

.danger-solid-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.danger-card {
  border-color: var(--status-err-fg);
}

.danger-desc {
  margin: 0;
  font-size: 13px;
  color: var(--text-secondary);
}
</style>
