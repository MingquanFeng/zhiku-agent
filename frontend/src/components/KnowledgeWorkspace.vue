<script setup lang="ts">
import { invoke } from "@tauri-apps/api/core";
import { getCurrentWebview } from "@tauri-apps/api/webview";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { api } from "../services/api";
import { useAppStore } from "../stores/app";
import type { DocumentItem, VersionDiffOut } from "../types/api";
import BaseModal from "./BaseModal.vue";

const app = useAppStore();

/* 弹窗开关（同屏最多一层，拒绝套娃） */
const importModalOpen = ref(false);
const editModalOpen = ref(false);
const deleteModalOpen = ref(false);
const healthModalOpen = ref(false);
const syncModalOpen = ref(false);
const syncFolders = ref<string[]>([]);
const newSyncFolder = ref("");
const syncBusy = ref(false);
const syncMsg = ref<string | null>(null);
const syncErr = ref<string | null>(null);
const deleteDocTarget = ref<DocumentItem | null>(null);
const deletingDoc = ref(false);
const docSearchQuery = ref("");
const fileTypeFilter = ref<string>("all");
const sortMode = ref<"recent" | "title">("recent");
const currentPage = ref(1);
const pageSize = ref(20);
const moreMenuOpen = ref(false);
const moreMenuRef = ref<HTMLElement | null>(null);
const dragOverActive = ref(false);
let unlistenDragDrop: (() => void) | null = null;
let searchDebounce: number | null = null;

const availableFileTypes = computed(() => {
  const types = new Set<string>();
  for (const doc of app.documents) {
    types.add((doc.file_type || "text").toLowerCase());
  }
  return Array.from(types).sort();
});

const filteredDocuments = computed(() => {
  let list = app.documents;
  if (fileTypeFilter.value !== "all") {
    list = list.filter((d) => (d.file_type || "text").toLowerCase() === fileTypeFilter.value);
  }
  if (sortMode.value === "title") {
    return [...list].sort((a, b) => a.title.localeCompare(b.title, "zh-Hans-CN"));
  }
  return list;
});

const totalPages = computed(() => Math.max(1, Math.ceil(filteredDocuments.value.length / pageSize.value)));

const pagedDocuments = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value;
  return filteredDocuments.value.slice(start, start + pageSize.value);
});

const pageRangeText = computed(() => {
  const total = filteredDocuments.value.length;
  if (total === 0) return "0 / 0";
  const start = (currentPage.value - 1) * pageSize.value + 1;
  const end = Math.min(total, currentPage.value * pageSize.value);
  return `${start}–${end} / 共 ${total} 篇`;
});

const visiblePageNumbers = computed<Array<number | "ellipsis">>(() => {
  const total = totalPages.value;
  const cur = currentPage.value;
  if (total <= 7) {
    return Array.from({ length: total }, (_, i) => i + 1);
  }
  const pages: Array<number | "ellipsis"> = [1];
  const left = Math.max(2, cur - 1);
  const right = Math.min(total - 1, cur + 1);
  if (left > 2) pages.push("ellipsis");
  for (let p = left; p <= right; p += 1) pages.push(p);
  if (right < total - 1) pages.push("ellipsis");
  pages.push(total);
  return pages;
});

function goToPage(page: number) {
  currentPage.value = Math.min(Math.max(1, page), totalPages.value);
}

function handleDocumentClickOutside(event: MouseEvent) {
  if (!moreMenuOpen.value) return;
  const target = event.target as Node | null;
  if (moreMenuRef.value && target && !moreMenuRef.value.contains(target)) {
    moreMenuOpen.value = false;
  }
}

function handleDocumentKeydown(event: KeyboardEvent) {
  if (event.key === "Escape" && moreMenuOpen.value) {
    moreMenuOpen.value = false;
  }
}

function handleTagEnter(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229) return;
  void saveDocTags();
}

function closeSelectedDoc() {
  app.selectedDoc = null;
  app.selectedDocChunks = [];
  app.selectedDocVersions = [];
  app.selectedDocRelated = [];
  docActionMsg.value = null;
}

const importMode = ref<"file" | "text" | "url">("file");
const filePath = ref("");
const textTitle = ref("");
const textContent = ref("");
const webUrl = ref("");
const importing = ref(false);
const picking = ref(false);
const importMsg = ref<string | null>(null);
const importErr = ref<string | null>(null);

const jobSummary = computed(() => {
  const job = app.activeJob;
  if (!job) return null;
  let completed = 0;
  let skipped = 0;
  let failed = 0;
  let activeFile: string | null = null;
  const failedItems: Array<{ name: string; error: string }> = [];
  for (const it of job.items) {
    if (it.status === "completed") completed += 1;
    else if (it.status === "skipped") skipped += 1;
    else if (it.status === "failed") {
      failed += 1;
      failedItems.push({
        name: it.file_name || it.source_uri,
        error: it.error || "处理失败",
      });
    } else if (!activeFile && (it.status === "parsing" || it.status === "cleaning" || it.status === "chunking")) {
      activeFile = it.file_name || it.source_uri;
    }
  }
  const done = completed + skipped + failed;
  return {
    status: job.status,
    total: job.items.length,
    done,
    completed,
    skipped,
    failed,
    activeFile,
    failedItems,
  };
});

const docActionMsg = ref<string | null>(null);
const editKbName = ref("");
const editKbDesc = ref("");
const editKbRules = ref("");
const editKbLocalOnly = ref(false);
const savingKb = ref(false);
const deletingKb = ref(false);
const kbManageErr = ref<string | null>(null);

const docTagInput = ref("");
const versionModalOpen = ref(false);
const diffFromVer = ref<number>(1);
const diffToVer = ref<number>(1);
const versionDiff = ref<VersionDiffOut | null>(null);
const diffLoading = ref(false);

function openImportModal() {
  if (!app.selectedKb) return;
  importMsg.value = null;
  importErr.value = null;
  importModalOpen.value = true;
}

async function openHealthModal() {
  if (!app.selectedKb) return;
  await app.runHealthCheck();
  healthModalOpen.value = true;
}

async function openSyncModal() {
  if (!app.selectedKb) return;
  syncMsg.value = null;
  syncErr.value = null;
  syncModalOpen.value = true;
  try {
    const res = await api.getSyncFolders(app.selectedKb.id);
    syncFolders.value = res.folders;
  } catch (err) {
    syncErr.value = err instanceof Error ? err.message : "加载同步目录失败";
  }
}

async function pickSyncFolder() {
  try {
    const picked = await invoke<string | null>("pick_local_path", { directory: true });
    if (picked) newSyncFolder.value = picked;
  } catch {
    // 非桌面环境手动输入路径
  }
}

async function addSyncFolder() {
  if (!app.selectedKb || !newSyncFolder.value.trim()) return;
  syncErr.value = null;
  syncMsg.value = null;
  syncBusy.value = true;
  try {
    const next = [...syncFolders.value, newSyncFolder.value.trim()];
    const res = await api.updateSyncFolders(app.selectedKb.id, next);
    syncFolders.value = res.folders;
    newSyncFolder.value = "";
    syncMsg.value = "已保存同步目录";
  } catch (err) {
    syncErr.value = err instanceof Error ? err.message : "添加目录失败";
  } finally {
    syncBusy.value = false;
  }
}

async function removeSyncFolder(folder: string) {
  if (!app.selectedKb) return;
  syncErr.value = null;
  syncBusy.value = true;
  try {
    const next = syncFolders.value.filter((f) => f !== folder);
    const res = await api.updateSyncFolders(app.selectedKb.id, next);
    syncFolders.value = res.folders;
  } catch (err) {
    syncErr.value = err instanceof Error ? err.message : "移除目录失败";
  } finally {
    syncBusy.value = false;
  }
}

async function runIncrementalSync() {
  if (!app.selectedKb) return;
  syncErr.value = null;
  syncMsg.value = null;
  syncBusy.value = true;
  try {
    const res = await api.syncKbFolders(app.selectedKb.id);
    if (res.new_or_changed === 0) {
      syncMsg.value = `扫描 ${res.scanned_files} 个文件，全部无变更（已跳过 ${res.skipped_unchanged} 个）`;
    } else {
      syncMsg.value = `扫描 ${res.scanned_files} 个文件，已提交增量导入 ${res.new_or_changed} 个（跳过未变更 ${res.skipped_unchanged} 个），索引将自动更新`;
      if (res.job_id !== null) {
        void app.pollJob(res.job_id);
      }
    }
  } catch (err) {
    syncErr.value = err instanceof Error ? err.message : "增量同步失败";
  } finally {
    syncBusy.value = false;
  }
}

function startEditKb() {
  if (!app.selectedKb) return;
  kbManageErr.value = null;
  editKbName.value = app.selectedKb.name;
  editKbDesc.value = app.selectedKb.description ?? "";
  editKbRules.value = app.selectedKb.rules ?? "";
  editKbLocalOnly.value = Boolean(app.selectedKb.retrieval_config?.local_only);
  editModalOpen.value = true;
}

async function saveDocTags() {
  if (!app.selectedDoc) return;
  const tags = docTagInput.value
    .split(/[,，\s]+/)
    .map((t) => t.trim())
    .filter(Boolean);
  const res = await api.setDocumentTags(app.selectedDoc.id, tags);
  app.selectedDoc.tags = res.tags;
  if (app.selectedKbId !== null) {
    await app.fetchDocuments(app.selectedKbId, docSearchQuery.value);
  }
  docActionMsg.value = "文档标签已保存";
}

async function openVersionModal() {
  if (!app.selectedDoc) return;
  versionDiff.value = null;
  const vers = app.selectedDocVersions;
  if (vers.length >= 2) {
    diffToVer.value = vers[0].version;
    diffFromVer.value = vers[1].version;
    await loadVersionDiff();
  } else if (vers.length === 1) {
    diffToVer.value = vers[0].version;
    diffFromVer.value = vers[0].version;
  }
  versionModalOpen.value = true;
}

async function loadVersionDiff() {
  if (!app.selectedDoc || diffFromVer.value === diffToVer.value) {
    versionDiff.value = null;
    return;
  }
  diffLoading.value = true;
  try {
    versionDiff.value = await api.getDocumentVersionsDiff(
      app.selectedDoc.id,
      diffFromVer.value,
      diffToVer.value,
    );
  } finally {
    diffLoading.value = false;
  }
}

async function handleRollbackVersion(versionId: number) {
  if (!app.selectedDoc) return;
  const res = await api.rollbackDocumentVersion(app.selectedDoc.id, versionId);
  await app.openDocument(app.selectedDoc.id);
  await app.fetchKnowledgeBases();
  docActionMsg.value = `已回滚至版本 v${res.version}，建议点击重建索引同步`;
  versionModalOpen.value = false;
}

function openDeleteModal() {
  if (!app.selectedKb) return;
  kbManageErr.value = null;
  deleteModalOpen.value = true;
}

watch(
  () => app.importModalTrigger,
  () => {
    openImportModal();
  },
);

watch(
  () => app.healthCheckTrigger,
  () => {
    void openHealthModal();
  },
);

watch(docSearchQuery, (q) => {
  currentPage.value = 1;
  if (app.selectedKbId === null) return;
  if (searchDebounce) window.clearTimeout(searchDebounce);
  searchDebounce = window.setTimeout(() => {
    if (app.selectedKbId !== null) {
      void app.fetchDocuments(app.selectedKbId, q);
    }
  }, 180);
});

watch([fileTypeFilter, sortMode, pageSize], () => {
  currentPage.value = 1;
});

watch(totalPages, (nextTotal) => {
  if (currentPage.value > nextTotal) {
    currentPage.value = nextTotal;
  }
});

watch(
  () => app.selectedKbId,
  () => {
    docSearchQuery.value = "";
    fileTypeFilter.value = "all";
    sortMode.value = "recent";
    currentPage.value = 1;
    moreMenuOpen.value = false;
  },
);

async function confirmDeleteDoc() {
  if (!deleteDocTarget.value) return;
  deletingDoc.value = true;
  try {
    await app.deleteDocument(deleteDocTarget.value.id);
    deleteDocTarget.value = null;
  } finally {
    deletingDoc.value = false;
  }
}

onMounted(async () => {
  document.addEventListener("click", handleDocumentClickOutside);
  document.addEventListener("keydown", handleDocumentKeydown);
  try {
    unlistenDragDrop = await getCurrentWebview().onDragDropEvent((event) => {
      if (event.payload.type === "over" || event.payload.type === "enter") {
        dragOverActive.value = true;
      } else if (event.payload.type === "leave") {
        dragOverActive.value = false;
      } else if (event.payload.type === "drop") {
        dragOverActive.value = false;
        const paths = event.payload.paths;
        if (paths && paths.length > 0 && app.selectedKb) {
          importMode.value = "file";
          filePath.value = paths[0];
          openImportModal();
        }
      }
    });
  } catch {
    // 非 Tauri 浏览器预览模式忽略原生拖拽监听
  }
});

onBeforeUnmount(() => {
  document.removeEventListener("click", handleDocumentClickOutside);
  document.removeEventListener("keydown", handleDocumentKeydown);
  if (searchDebounce) window.clearTimeout(searchDebounce);
  unlistenDragDrop?.();
});

watch(
  () => app.selectedDoc,
  (doc) => {
    docTagInput.value = (doc?.tags || []).join(", ");
  },
);

async function submitEditKb() {
  if (!app.selectedKb) return;
  const name = editKbName.value.trim();
  if (!name) return;
  kbManageErr.value = null;
  savingKb.value = true;
  try {
    const prevRcfg = app.selectedKb.retrieval_config ?? {};
    await app.updateKb(app.selectedKb.id, {
      name,
      description: editKbDesc.value.trim() || null,
      rules: editKbRules.value.trim() || null,
      retrieval_config: { ...prevRcfg, local_only: editKbLocalOnly.value },
    });
    editModalOpen.value = false;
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
    deleteModalOpen.value = false;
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
    const summary = jobSummary.value;
    if (summary) {
      if (summary.status === "failed") {
        importErr.value = `导入失败：共 ${summary.failed} 项处理失败，请检查下方明细。`;
      } else if (summary.status === "partial") {
        importMsg.value = `部分导入完成：成功 ${summary.completed} 篇，跳过 ${summary.skipped} 篇，失败 ${summary.failed} 篇${summary.completed > 0 ? "（已为成功文档重建索引）" : ""}。`;
      } else if (summary.completed === 0 && summary.skipped > 0) {
        importMsg.value = `导入完成：${summary.skipped} 篇文档与现有资料重复，已自动跳过。`;
      } else {
        importMsg.value = `导入完成：成功 ${summary.completed} 篇${summary.skipped > 0 ? `，跳过 ${summary.skipped} 篇` : ""}，已自动重建索引。`;
      }
    } else {
      importMsg.value = "导入任务已完成。";
    }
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
        <div class="ws-title-row">
          <h1 class="ws-title">{{ app.selectedKb ? app.selectedKb.name : "知识库管理" }}</h1>
          <div v-if="app.selectedKb" class="kb-metrics" aria-label="知识库指标">
            <span class="metric-chip tabular-nums">
              <strong class="metric-num">{{ app.selectedKb.document_count }}</strong> 篇文档
            </span>
            <span class="metric-chip tabular-nums">
              <strong class="metric-num">{{ app.selectedKb.chunk_count }}</strong> 片段
            </span>
            <span
              class="status-pill"
              :class="app.selectedKb.index_status === 'indexed' ? 'ok' : app.selectedKb.index_status === 'failed' ? 'err' : 'warn'"
            >
              {{ app.selectedKb.index_status }}
            </span>
          </div>
        </div>
        <p class="ws-subtitle">
          <template v-if="app.selectedKb">
            {{ app.selectedKb.description || "本地优先知识库 · 支持文档解析、扫描版 PDF OCR 与混合索引" }}
          </template>
          <template v-else>请先在左侧选择或创建一个知识库</template>
        </p>
      </div>
      <div v-if="app.selectedKb" class="header-actions">
        <button type="button" class="primary-btn" @click="openImportModal">
          <svg class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
            <path d="M12 5v14M5 12h14" />
          </svg>
          <span>导入资料</span>
        </button>
        <button type="button" class="secondary-btn" @click="openSyncModal">
          目录同步
        </button>
        <button type="button" class="secondary-btn" :disabled="app.reindexing" @click="app.reindexSelectedKb()">
          {{ app.reindexing ? "索引中..." : "重建索引" }}
        </button>
        <div ref="moreMenuRef" class="more-menu-wrap">
          <button
            type="button"
            class="secondary-btn icon-only-btn"
            aria-label="更多知识库操作"
            aria-haspopup="menu"
            :aria-expanded="moreMenuOpen"
            @click="moreMenuOpen = !moreMenuOpen"
          >
            <svg class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
              <circle cx="5" cy="12" r="1.5" />
              <circle cx="12" cy="12" r="1.5" />
              <circle cx="19" cy="12" r="1.5" />
            </svg>
          </button>
          <div v-if="moreMenuOpen" class="more-dropdown" role="menu">
            <button
              type="button"
              role="menuitem"
              class="menu-item"
              @click="moreMenuOpen = false; openHealthModal()"
            >
              健康检查
            </button>
            <button
              type="button"
              role="menuitem"
              class="menu-item"
              @click="moreMenuOpen = false; startEditKb()"
            >
              编辑知识库
            </button>
            <div class="menu-divider" role="separator" />
            <button
              type="button"
              role="menuitem"
              class="menu-item danger"
              @click="moreMenuOpen = false; openDeleteModal()"
            >
              删除知识库
            </button>
          </div>
        </div>
      </div>
    </header>

    <div v-if="app.selectedKb" class="ws-split">
      <!-- 左栏：分页文档列表 -->
      <article class="pane-card list-pane" :class="{ 'drag-highlight': dragOverActive }">
        <div class="pane-head">
          <div class="pane-head-left">
            <h2 class="card-title">文档列表</h2>
            <span class="meta-text tabular-nums">{{ pageRangeText }}</span>
          </div>
          <div class="doc-toolbar">
            <input
              v-model="docSearchQuery"
              type="search"
              class="doc-search-input"
              aria-label="搜索文档标题"
              placeholder="搜索文档标题..."
            />
            <select
              v-if="availableFileTypes.length > 1"
              v-model="fileTypeFilter"
              class="toolbar-select"
              aria-label="按文件类型筛选"
            >
              <option value="all">全部类型</option>
              <option v-for="ft in availableFileTypes" :key="ft" :value="ft">{{ ft }}</option>
            </select>
            <select
              v-model="sortMode"
              class="toolbar-select"
              aria-label="文档排序方式"
            >
              <option value="recent">最近导入</option>
              <option value="title">标题 A-Z</option>
            </select>
          </div>
        </div>

        <div class="pane-scroll">
          <ul v-if="pagedDocuments.length > 0" class="doc-list">
            <li v-for="doc in pagedDocuments" :key="doc.id" class="doc-item-wrap">
              <button
                type="button"
                class="doc-row"
                :class="{ active: app.selectedDoc?.id === doc.id }"
                @click="app.openDocument(doc.id)"
              >
                <div class="doc-main">
                  <span class="doc-title">{{ doc.title }}</span>
                  <div v-if="doc.tags && doc.tags.length > 0" class="doc-tag-list">
                    <span v-for="tag in doc.tags.slice(0, 2)" :key="tag" class="doc-tag-pill">{{ tag }}</span>
                    <span v-if="doc.tags.length > 2" class="doc-tag-pill">+{{ doc.tags.length - 2 }}</span>
                  </div>
                </div>
                <span class="doc-type">{{ doc.file_type || "text" }}</span>
              </button>
              <button
                type="button"
                class="doc-del-btn"
                aria-label="删除文档"
                title="从知识库移除（不删本地原文件）"
                @click="deleteDocTarget = doc"
              >
                删除
              </button>
            </li>
          </ul>
          <div v-else class="empty-box">
            <p class="empty-state">
              {{
                docSearchQuery.trim() || fileTypeFilter !== "all"
                  ? "没有匹配的文档"
                  : "当前知识库暂无文档（支持直接拖入本地文件或文件夹）"
              }}
            </p>
            <button
              v-if="!docSearchQuery.trim() && fileTypeFilter === 'all'"
              type="button"
              class="primary-btn"
              @click="openImportModal"
            >
              立即导入资料
            </button>
          </div>
        </div>

        <!-- 分页底栏 -->
        <footer v-if="filteredDocuments.length > 0" class="pagination-bar" aria-label="文档列表分页">
          <div class="pagination-size">
            <label for="kb-page-size" class="meta-text">每页</label>
            <select id="kb-page-size" v-model.number="pageSize" class="toolbar-select compact">
              <option :value="20">20 篇</option>
              <option :value="50">50 篇</option>
              <option :value="100">100 篇</option>
            </select>
          </div>
          <nav class="pagination-controls" aria-label="页码导航">
            <button
              type="button"
              class="page-btn"
              :disabled="currentPage <= 1"
              aria-label="上一页"
              @click="goToPage(currentPage - 1)"
            >
              上一页
            </button>
            <template v-for="(item, idx) in visiblePageNumbers" :key="`${item}-${idx}`">
              <span v-if="item === 'ellipsis'" class="page-ellipsis" aria-hidden="true">…</span>
              <button
                v-else
                type="button"
                class="page-btn tabular-nums"
                :class="{ active: item === currentPage }"
                :aria-current="item === currentPage ? 'page' : undefined"
                @click="goToPage(item)"
              >
                {{ item }}
              </button>
            </template>
            <button
              type="button"
              class="page-btn"
              :disabled="currentPage >= totalPages"
              aria-label="下一页"
              @click="goToPage(currentPage + 1)"
            >
              下一页
            </button>
          </nav>
        </footer>
      </article>

      <!-- 右栏：选中文档详情与片段预览 -->
      <aside class="pane-card detail-pane" aria-label="文档详情与片段预览">
        <template v-if="app.selectedDoc">
          <div class="detail-head">
            <div class="detail-title-group">
              <h2 class="card-title detail-title">{{ app.selectedDoc.title }}</h2>
              <p class="meta-text tabular-nums">
                状态：{{ app.selectedDoc.parse_status || "unknown" }} · {{ app.selectedDocChunks.length }} 个片段 ·
                共 {{ app.selectedDocVersions.length }} 个版本
              </p>
            </div>
            <button
              type="button"
              class="icon-close-btn"
              aria-label="关闭文档预览"
              @click="closeSelectedDoc"
            >
              <svg class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
                <path d="M18 6 6 18M6 6l12 12" />
              </svg>
            </button>
          </div>

          <div class="detail-actions-bar">
            <button type="button" class="pill-btn" @click="app.openReaderForDocument(app.selectedDoc.id)">
              内置阅读器
            </button>
            <button type="button" class="pill-btn" @click="openVersionModal">
              版本对比 ({{ app.selectedDocVersions.length }})
            </button>
            <button type="button" class="pill-btn" @click="handleRefreshDoc">检查更新</button>
            <button type="button" class="pill-btn" @click="handleSummarizeDoc">生成摘要</button>
          </div>

          <div class="detail-tag-row">
            <label for="doc-tag-input" class="sr-only">文档标签</label>
            <input
              id="doc-tag-input"
              v-model="docTagInput"
              type="text"
              class="doc-tag-input"
              placeholder="文档标签（逗号分隔，如：架构, 核心必读）"
              @keydown.enter="handleTagEnter"
            />
            <button type="button" class="secondary-btn compact-btn" @click="saveDocTags">保存标签</button>
          </div>

          <p v-if="docActionMsg" class="msg-ok detail-feedback">{{ docActionMsg }}</p>

          <div v-if="app.selectedDocRelated.length > 0" class="related-row detail-related">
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

          <div class="pane-scroll detail-chunks-scroll">
            <div v-if="app.selectedDocChunks.length > 0" class="chunk-list">
              <div v-for="chunk in app.selectedDocChunks" :key="chunk.id" class="chunk-item">
                <div class="chunk-meta tabular-nums">
                  <span>#{{ chunk.chunk_index }}</span>
                  <span v-if="chunk.title_path?.length">{{ chunk.title_path.join(" / ") }}</span>
                </div>
                <p class="chunk-content">{{ chunk.content }}</p>
              </div>
            </div>
            <div v-else class="empty-box">
              <p class="empty-state">该文档暂无可预览的切片内容</p>
            </div>
          </div>
        </template>

        <div v-else class="detail-empty">
          <svg class="detail-empty-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
            <polyline points="14 2 14 8 20 8" />
            <line x1="8" y1="13" x2="16" y2="13" />
            <line x1="8" y1="17" x2="13" y2="17" />
          </svg>
          <p class="detail-empty-title">选择一篇文档查看详情</p>
          <p class="meta-text">点击左侧任意文档，可在此直接预览切片、编辑标签、对比版本或打开内置阅读器。</p>
        </div>
      </aside>
    </div>

    <div v-else class="ws-body">
      <article class="card empty-kb-card">
        <div class="card-head">
          <h2 class="card-title">还没有选中知识库</h2>
        </div>
        <p class="empty-state">
          知识库用于按主题或书籍隔离存放资料。点击下方按钮或左侧边栏「我的知识库」右上角 + 号创建一个新知识库，然后即可导入本地 PDF / Markdown / TXT 文件、粘贴文本或网页链接。
        </p>
        <div class="form-actions">
          <button type="button" class="primary-btn" @click="app.triggerCreateKb()">
            立即创建知识库
          </button>
        </div>
      </article>
    </div>

    <!-- 弹窗 1：导入知识资料（单层 3 Tab，拒绝套娃） -->
    <BaseModal
      :open="importModalOpen"
      :title="app.selectedKb ? `导入资料至「${app.selectedKb.name}」` : '导入知识资料'"
      subtitle="支持 PDF/DOCX/EPUB/PPTX/XLSX/CSV/HTML/代码、独立图片 Vision OCR、.srt/.vtt 字幕与网页剪藏"
      max-width="lg"
      :closeable="!importing"
      @close="importModalOpen = false"
    >
      <div class="mode-switch" role="tablist" aria-label="导入方式">
        <button
          type="button"
          role="tab"
          :aria-selected="importMode === 'file'"
          class="pill-btn"
          :class="{ active: importMode === 'file' }"
          @click="importMode = 'file'"
        >
          本地路径 / OCR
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

      <form id="kb-import-modal-form" class="import-form" @submit.prevent="submitImport">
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
              rows="5"
              required
              placeholder="粘贴 Markdown 或纯文本内容..."
            />
          </div>
        </template>

        <p v-if="importMsg && !jobSummary?.failed" class="msg-ok">{{ importMsg }}</p>
        <p v-if="importMsg && jobSummary?.failed" class="msg-warn">{{ importMsg }}</p>
        <p v-if="importErr" class="msg-err">{{ importErr }}</p>

        <div v-if="importing || (jobSummary && jobSummary.failed > 0)" class="import-status-box" role="status" aria-live="polite">
          <template v-if="importing">
            <div class="import-status-row">
              <span v-if="app.reindexing" class="import-status-title">
                正在为知识库构建全文与向量索引，完成后即可开始问答...
              </span>
              <span v-else-if="jobSummary" class="import-status-title tabular-nums">
                正在导入并解析：已完成 {{ jobSummary.done }} / {{ jobSummary.total }}
                （成功 {{ jobSummary.completed }} · 跳过 {{ jobSummary.skipped }} · 失败 {{ jobSummary.failed }}）
              </span>
              <span v-else class="import-status-title">
                正在扫描文件并提交导入任务，请稍候...
              </span>
            </div>
            <progress
              v-if="jobSummary && jobSummary.total > 0 && !app.reindexing"
              class="import-progress"
              :value="jobSummary.done"
              :max="jobSummary.total"
            />
            <p v-if="jobSummary?.activeFile && !app.reindexing" class="meta-text">
              当前处理：{{ jobSummary.activeFile }}
            </p>
          </template>

          <template v-if="!importing && jobSummary && jobSummary.failed > 0">
            <p class="import-status-title msg-warn">
              失败文件明细（共 {{ jobSummary.failed }} 项）：
            </p>
            <ul class="issue-list">
              <li v-for="(f, idx) in jobSummary.failedItems.slice(0, 5)" :key="idx" class="issue-item">
                <span class="issue-code">{{ f.name }}</span>
                <span>{{ f.error }}</span>
              </li>
            </ul>
            <p v-if="jobSummary.failedItems.length > 5" class="meta-text">
              仅展示前 5 条，其余 {{ jobSummary.failedItems.length - 5 }} 条可在导入任务记录中查看。
            </p>
          </template>
        </div>
      </form>

      <template #footer>
        <button
          v-if="importing && app.activeJob && !app.reindexing"
          type="button"
          class="danger-btn"
          @click="app.cancelActiveImport()"
        >
          取消导入
        </button>
        <button type="button" class="secondary-btn" :disabled="importing" @click="importModalOpen = false">
          关闭
        </button>
        <button type="submit" form="kb-import-modal-form" class="primary-btn" :disabled="importing">
          {{ importing ? (app.reindexing ? "重建索引中..." : "导入处理中...") : "开始导入" }}
        </button>
      </template>
    </BaseModal>

    <!-- 弹窗 5：确认删除单篇文档 -->
    <BaseModal
      :open="!!deleteDocTarget"
      :title="`确认移除文档「${deleteDocTarget?.title || ''}」？`"
      max-width="sm"
      :closeable="!deletingDoc"
      @close="deleteDocTarget = null"
    >
      <p class="danger-desc">
        仅从当前知识库移除该文档及其切片与索引记录，不会删除你电脑上的原始文件。
      </p>
      <template #footer>
        <button type="button" class="secondary-btn" :disabled="deletingDoc" @click="deleteDocTarget = null">
          取消
        </button>
        <button type="button" class="danger-solid-btn" :disabled="deletingDoc" @click="confirmDeleteDoc">
          {{ deletingDoc ? "移除中..." : "确认移除" }}
        </button>
      </template>
    </BaseModal>

    <!-- 弹窗 2：编辑知识库 -->
    <BaseModal
      :open="editModalOpen"
      title="编辑知识库"
      subtitle="更新知识库名称或用途说明"
      max-width="sm"
      :closeable="!savingKb"
      @close="editModalOpen = false"
    >
      <form id="kb-edit-modal-form" class="import-form" @submit.prevent="submitEditKb">
        <div class="field">
          <label for="edit-kb-name">知识库名称</label>
          <input id="edit-kb-name" v-model="editKbName" type="text" required />
        </div>
        <div class="field">
          <label for="edit-kb-desc">说明（可选）</label>
          <input id="edit-kb-desc" v-model="editKbDesc" type="text" placeholder="知识库用途简述" />
        </div>
        <div class="field">
          <label for="edit-kb-rules">专属 Agent 规则（可选）</label>
          <input id="edit-kb-rules" v-model="editKbRules" type="text" placeholder="例如：回答一律附带代码示例与版本号" />
        </div>
        <label class="checkbox-row">
          <input v-model="editKbLocalOnly" type="checkbox" />
          <span>开启「纯本地隐私锁」（严禁该库任何文档片段发送至非本地公网 API）</span>
        </label>
        <p v-if="kbManageErr" class="msg-err">{{ kbManageErr }}</p>
      </form>
      <template #footer>
        <button type="button" class="secondary-btn" :disabled="savingKb" @click="editModalOpen = false">
          取消
        </button>
        <button
          type="submit"
          form="kb-edit-modal-form"
          class="primary-btn"
          :disabled="savingKb || !editKbName.trim()"
        >
          {{ savingKb ? "保存中..." : "保存修改" }}
        </button>
      </template>
    </BaseModal>

    <!-- 弹窗 3：确认删除知识库 -->
    <BaseModal
      :open="deleteModalOpen"
      :title="`确认删除知识库「${app.selectedKb?.name || ''}」？`"
      max-width="sm"
      :closeable="!deletingKb"
      @close="deleteModalOpen = false"
    >
      <p class="danger-desc">
        将移除该知识库及其文档、切片与索引记录（不会删除你电脑上的原始文件），此操作不可撤销。
      </p>
      <p v-if="kbManageErr" class="msg-err">{{ kbManageErr }}</p>
      <template #footer>
        <button type="button" class="secondary-btn" :disabled="deletingKb" @click="deleteModalOpen = false">
          取消
        </button>
        <button type="button" class="danger-solid-btn" :disabled="deletingKb" @click="submitDeleteKb">
          {{ deletingKb ? "删除中..." : "确认删除" }}
        </button>
      </template>
    </BaseModal>

    <!-- 弹窗 4：索引健康检查报告 -->
    <BaseModal
      :open="healthModalOpen"
      :title="app.healthReport ? `健康检查报告（${app.healthReport.healthy ? '状态健康' : '发现待处理项'}）` : '健康检查报告'"
      :subtitle="app.healthReport ? `${app.healthReport.document_count} 篇文档 · ${app.healthReport.chunk_count} 个片段` : ''"
      max-width="md"
      @close="healthModalOpen = false"
    >
      <template v-if="app.healthReport">
        <ul v-if="app.healthReport.issues.length > 0" class="issue-list">
          <li v-for="(iss, idx) in app.healthReport.issues" :key="idx" class="issue-item">
            <span class="issue-code">[{{ iss.code }}]</span>
            <span>{{ iss.message }}</span>
          </li>
        </ul>
        <p v-else class="msg-ok">未发现缺失文件、重复文档或索引异常。</p>
      </template>
      <template #footer>
        <button type="button" class="primary-btn" @click="healthModalOpen = false">知道了</button>
      </template>
    </BaseModal>

    <!-- 弹窗 5：本地文件夹绑定与一键增量同步 -->
    <BaseModal
      :open="syncModalOpen"
      title="本地文件夹增量同步"
      subtitle="支持 .md / .txt / .pdf / .docx / .epub / .pptx 及常见代码文件，按内容哈希自动跳过未变更文件"
      max-width="md"
      @close="syncModalOpen = false"
    >
      <div class="modal-fields">
        <div class="field">
          <label for="sync-folder-input">绑定本地文件夹路径</label>
          <div class="path-row">
            <input
              id="sync-folder-input"
              v-model="newSyncFolder"
              type="text"
              placeholder="例如：/Users/you/Documents/notes"
            />
            <button type="button" class="secondary-btn" @click="pickSyncFolder">选择文件夹</button>
            <button
              type="button"
              class="secondary-btn"
              :disabled="syncBusy || !newSyncFolder.trim()"
              @click="addSyncFolder"
            >
              添加
            </button>
          </div>
        </div>

        <ul v-if="syncFolders.length > 0" class="issue-list">
          <li v-for="folder in syncFolders" :key="folder" class="issue-item">
            <span class="mono-text">{{ folder }}</span>
            <button type="button" class="doc-del-btn" :disabled="syncBusy" @click="removeSyncFolder(folder)">
              移除
            </button>
          </li>
        </ul>
        <p v-else class="meta-text">暂未绑定同步目录，添加后可随时一键增量扫描。</p>

        <p v-if="syncMsg" class="msg-ok">{{ syncMsg }}</p>
        <p v-if="syncErr" class="msg-err">{{ syncErr }}</p>
      </div>
      <template #footer>
        <button type="button" class="secondary-btn" @click="syncModalOpen = false">关闭</button>
        <button
          type="button"
          class="primary-btn"
          :disabled="syncBusy || syncFolders.length === 0"
          @click="runIncrementalSync"
        >
          {{ syncBusy ? "同步中..." : "立即增量同步" }}
        </button>
      </template>
    </BaseModal>
    <!-- 弹窗 6：文档历史版本 Diff 对比与安全回滚 -->
    <BaseModal
      :open="versionModalOpen"
      :title="`文档版本管理：${app.selectedDoc?.title || ''}`"
      subtitle="支持跨版本 Unified Diff 差异对比与一键安全回滚历史版本"
      max-width="lg"
      @close="versionModalOpen = false"
    >
      <div class="modal-fields">
        <ul class="issue-list">
          <li v-for="ver in app.selectedDocVersions" :key="ver.id" class="issue-item">
            <span>
              <strong>v{{ ver.version }}</strong> · {{ ver.parse_status }} ·
              {{ ver.is_current ? "当前生效版本" : "历史版本" }}
            </span>
            <button
              v-if="!ver.is_current"
              type="button"
              class="pill-btn"
              @click="handleRollbackVersion(ver.id)"
            >
              回滚到此版本
            </button>
          </li>
        </ul>

        <div v-if="app.selectedDocVersions.length >= 2" class="path-row">
          <select v-model.number="diffFromVer" @change="loadVersionDiff">
            <option v-for="v in app.selectedDocVersions" :key="`f-${v.id}`" :value="v.version">
              基准 v{{ v.version }}
            </option>
          </select>
          <span>对比 →</span>
          <select v-model.number="diffToVer" @change="loadVersionDiff">
            <option v-for="v in app.selectedDocVersions" :key="`t-${v.id}`" :value="v.version">
              目标 v{{ v.version }}
            </option>
          </select>
        </div>

        <p v-if="diffLoading" class="meta-text">正在计算版本差异...</p>
        <div v-else-if="versionDiff" class="diff-box">
          <p class="meta-text tabular-nums">
            新增 +{{ versionDiff.added_lines }} 行 · 移除 -{{ versionDiff.removed_lines }} 行
          </p>
          <pre class="diff-pre">{{ versionDiff.diff || "两个版本正文内容完全一致。" }}</pre>
        </div>
      </div>
      <template #footer>
        <button type="button" class="primary-btn" @click="versionModalOpen = false">完成</button>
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
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
}

.ws-title-row {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
  flex-wrap: wrap;
}

.ws-title {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  line-height: 1.3;
}

.kb-metrics {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-2);
  flex-wrap: wrap;
}

.metric-chip {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
  padding: 2px var(--sp-2);
  border-radius: var(--radius-sm);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 12px;
}

.metric-num {
  color: var(--text-primary);
  font-weight: 600;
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
}

.more-menu-wrap {
  position: relative;
}

.icon-only-btn {
  width: 32px;
  padding: 0;
}

.more-dropdown {
  position: absolute;
  top: calc(100% + var(--sp-1));
  right: 0;
  z-index: 30;
  min-width: 144px;
  padding: var(--sp-1);
  border-radius: var(--radius-sm);
  background: var(--flyout-bg);
  border: 1px solid var(--flyout-border);
  box-shadow: var(--shadow-flyout);
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.menu-item {
  width: 100%;
  height: 32px;
  padding: 0 var(--sp-3);
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--flyout-text);
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  transition: background var(--transition-fast), color var(--transition-fast);
}

.menu-item:hover {
  background: var(--flyout-hover-bg);
  color: var(--flyout-hover-text);
}

.menu-item.danger {
  color: var(--status-err-fg);
}

.menu-item.danger:hover {
  background: var(--status-err-bg);
  color: var(--status-err-fg);
}

.menu-divider {
  height: 1px;
  margin: var(--sp-1) var(--sp-2);
  background: var(--border-subtle);
}

/* 主体：左右双栏独立滚动（Master-Detail） */
.ws-split {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr);
  grid-template-rows: minmax(0, 1fr);
  gap: var(--sp-4);
  padding: var(--sp-5) var(--sp-6) var(--sp-6);
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

.ws-body {
  display: flex;
  flex-direction: column;
  gap: var(--sp-6);
  padding: var(--sp-5) var(--sp-6) var(--sp-6);
  overflow-y: auto;
  flex: 1;
  min-height: 0;
}

.pane-card {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-width: 0;
  min-height: 0;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-card);
  overflow: hidden;
}

.pane-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  padding: var(--sp-4);
  border-bottom: 1px solid var(--border-subtle);
  flex-wrap: wrap;
  flex-shrink: 0;
}

.pane-head-left {
  display: flex;
  align-items: baseline;
  gap: var(--sp-2);
}

.doc-toolbar {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  flex-wrap: wrap;
}

.toolbar-select {
  height: 32px;
  padding: 0 var(--sp-2);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 12px;
  cursor: pointer;
}

.toolbar-select.compact {
  height: 28px;
}

.toolbar-select:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.pane-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: var(--sp-2) var(--sp-3);
}

.pagination-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  padding: var(--sp-3) var(--sp-4);
  border-top: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  flex-wrap: wrap;
  flex-shrink: 0;
}

.pagination-size {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-2);
}

.pagination-controls {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
  flex-wrap: wrap;
}

.page-btn {
  min-width: 28px;
  height: 28px;
  padding: 0 var(--sp-2);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background var(--transition-fast), border-color var(--transition-fast), color var(--transition-fast);
}

.page-btn:hover:not(:disabled) {
  background: var(--bg-hover);
  border-color: var(--border-strong);
  color: var(--text-primary);
}

.page-btn.active {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--accent-text);
}

.page-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.page-ellipsis {
  padding: 0 var(--sp-1);
  color: var(--text-muted);
  font-size: 12px;
}

/* 右栏详情区 */
.detail-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--sp-3);
  padding: var(--sp-4) var(--sp-4) var(--sp-3);
  border-bottom: 1px solid var(--border-subtle);
  flex-shrink: 0;
}

.detail-title-group {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
}

.detail-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.icon-close-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  flex-shrink: 0;
  transition: background var(--transition-fast), color var(--transition-fast);
}

.icon-close-btn:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.detail-actions-bar {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  padding: var(--sp-3) var(--sp-4) 0;
  flex-wrap: wrap;
  flex-shrink: 0;
}

.detail-tag-row {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  padding: var(--sp-3) var(--sp-4);
  border-bottom: 1px solid var(--border-subtle);
  flex-shrink: 0;
}

.doc-tag-input {
  flex: 1;
  min-width: 0;
  height: 32px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 12px;
}

.doc-tag-input:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.detail-feedback {
  padding: var(--sp-2) var(--sp-4) 0;
  flex-shrink: 0;
}

.detail-related {
  padding: var(--sp-2) var(--sp-4) 0;
  flex-shrink: 0;
}

.detail-chunks-scroll {
  padding: var(--sp-3) var(--sp-4) var(--sp-4);
}

.detail-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: var(--sp-2);
  padding: var(--sp-8) var(--sp-6);
  text-align: center;
}

.detail-empty-icon {
  width: 36px;
  height: 36px;
  color: var(--text-muted);
  opacity: 0.7;
}

.detail-empty-title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-secondary);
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

.status-pill {
  font-size: 12px;
  font-weight: 500;
  padding: 2px var(--sp-2);
  border-radius: 999px;
}

.status-pill.ok {
  background: var(--status-ok-bg);
  color: var(--status-ok-fg);
}

.status-pill.warn {
  background: var(--status-warn-bg);
  color: var(--status-warn-fg);
}

.status-pill.err {
  background: var(--status-err-bg);
  color: var(--status-err-fg);
}

.card {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
  padding: var(--sp-4);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-card);
}

.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  flex-wrap: wrap;
}

.card-title {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
}

.mode-switch {
  display: inline-flex;
  align-self: flex-start;
  gap: var(--sp-1);
  padding: var(--sp-1);
  border-radius: var(--radius-sm);
  background: var(--bg-surface-muted);
  border: 1px solid var(--border-subtle);
}

.pill-btn {
  height: 28px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm);
  background: var(--bg-surface-muted);
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background var(--transition-fast), color var(--transition-fast), border-color var(--transition-fast);
}

.mode-switch .pill-btn {
  border-color: transparent;
  background: transparent;
}

.pill-btn:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.pill-btn.active {
  background: var(--bg-surface);
  color: var(--accent);
  box-shadow: var(--shadow-card);
}

.import-form,
.modal-fields {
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
  color: var(--text-primary);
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

.path-input-row,
.path-row {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
}

.path-input-row input,
.path-row input {
  flex: 1;
  min-width: 0;
}

.mono-text {
  font-family: var(--font-mono);
  font-size: 12px;
  word-break: break-all;
  flex: 1;
}

.form-actions {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
}

.primary-btn,
.secondary-btn,
.danger-btn,
.danger-solid-btn {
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

.compact-btn {
  font-size: 12px;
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

.danger-btn {
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  color: var(--status-err-fg);
}

.danger-btn:hover:not(:disabled) {
  background: var(--status-err-bg);
}

.danger-solid-btn {
  border: none;
  background: var(--status-err-fg);
  color: #ffffff;
}

.primary-btn:disabled,
.secondary-btn:disabled,
.danger-solid-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.danger-desc {
  margin: 0;
  font-size: 13px;
  color: var(--text-secondary);
  line-height: 1.6;
}

.doc-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
}

.drag-highlight {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.doc-search-input {
  height: 32px;
  width: 180px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  font-size: 12px;
}

.doc-search-input:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.doc-item-wrap {
  display: flex;
  align-items: center;
  gap: var(--sp-1);
}

.doc-item-wrap .doc-row {
  flex: 1;
  min-width: 0;
}

.doc-del-btn {
  height: 28px;
  padding: 0 var(--sp-2);
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-muted);
  font-size: 12px;
  cursor: pointer;
  flex-shrink: 0;
  opacity: 0.65;
  transition: opacity var(--transition-fast), background var(--transition-fast), color var(--transition-fast), border-color var(--transition-fast);
}

.doc-item-wrap:hover .doc-del-btn,
.doc-del-btn:focus-visible {
  opacity: 1;
}

.doc-del-btn:hover {
  border-color: var(--border-strong);
  background: var(--status-err-bg);
  color: var(--status-err-fg);
}

.doc-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  width: 100%;
  padding: var(--sp-2) var(--sp-3);
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  cursor: pointer;
  text-align: left;
  transition: background var(--transition-fast), border-color var(--transition-fast);
}

.doc-row:hover {
  background: var(--bg-surface-muted);
}

.doc-row.active {
  background: var(--bg-active);
  border-color: var(--border-subtle);
  color: var(--accent);
  font-weight: 500;
}

.doc-main {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  min-width: 0;
  flex: 1;
}

.doc-title {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.doc-tag-list {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
  flex-shrink: 0;
}

.doc-tag-pill {
  font-size: 11px;
  padding: 1px var(--sp-2);
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 500;
}

.doc-type {
  font-size: 12px;
  padding: 2px var(--sp-2);
  border-radius: var(--radius-sm);
  background: var(--bg-surface-muted);
  color: var(--text-muted);
  flex-shrink: 0;
}

.related-row {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  flex-wrap: wrap;
}

.chunk-list {
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
}

.chunk-item {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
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
}

.chunk-content {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 13px;
}

.import-status-box {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  padding: var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--bg-surface-muted);
  border: 1px solid var(--border-subtle);
}

.import-status-title {
  margin: 0;
  font-size: 13px;
  font-weight: 500;
}

.import-progress {
  width: 100%;
  height: 6px;
  accent-color: var(--accent);
}

.issue-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.issue-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-2);
  padding: var(--sp-2) var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--bg-surface-muted);
  font-size: 13px;
}

.issue-code {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--status-warn-fg);
  flex-shrink: 0;
}

.empty-box {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--sp-3);
  padding: var(--sp-8) var(--sp-4);
  text-align: center;
}

.empty-state {
  margin: 0;
  color: var(--text-muted);
}

.meta-text {
  margin: 0;
  font-size: 12px;
  color: var(--text-muted);
}

.msg-ok {
  margin: 0;
  font-size: 13px;
  color: var(--status-ok-fg);
}

.msg-warn {
  margin: 0;
  font-size: 13px;
  color: var(--status-warn-fg);
}

.msg-err {
  margin: 0;
  font-size: 13px;
  color: var(--status-err-fg);
}

.icon-sm {
  width: 14px;
  height: 14px;
}

.checkbox-row {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  font-size: 13px;
  color: var(--text-primary);
  cursor: pointer;
}

.diff-box {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.diff-pre {
  margin: 0;
  max-height: 280px;
  overflow: auto;
  padding: var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
  font-family: var(--font-mono);
  font-size: 12px;
  line-height: 1.5;
  white-space: pre-wrap;
}

@media (max-width: 960px) {
  .ws-split {
    grid-template-columns: 1fr;
    grid-template-rows: auto;
    overflow-y: auto;
  }

  .pane-card {
    height: auto;
    overflow: visible;
  }

  .pane-scroll {
    max-height: 480px;
  }
}

@media (max-width: 720px) {
  .ws-header {
    padding: var(--sp-4);
  }

  .ws-split {
    padding: var(--sp-4);
  }

  .doc-search-input {
    width: 100%;
    flex: 1;
  }

  .path-input-row {
    flex-direction: column;
    align-items: stretch;
  }
}
</style>
