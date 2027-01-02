<script setup lang="ts">
import { onBeforeUnmount, reactive, ref, watch } from "vue";
import { api } from "../services/api";
import { useAppStore } from "../stores/app";
import type { BackupItemOut, MemoryType } from "../types/api";
import BaseModal from "./BaseModal.vue";

const props = defineProps<{
  open: boolean;
}>();

const emit = defineEmits<{
  close: [];
  "open-onboarding": [];
}>();

type SettingsSection = "general" | "models" | "agent" | "backup" | "developer";

const activeSection = ref<SettingsSection>("general");

const SECTIONS: { id: SettingsSection; label: string; desc: string }[] = [
  { id: "general", label: "通用与引导", desc: "外观主题、新手引导与本地存储路径" },
  { id: "models", label: "模型与检索", desc: "大语言模型网关、Embedding 向量与重排序引擎" },
  { id: "agent", label: "Agent 与记忆", desc: "推理步数预算与跨会话个性化记忆" },
  { id: "backup", label: "数据与备份", desc: "SQLite 在线热备份与历史快照安全恢复" },
  { id: "developer", label: "开发者工具", desc: "检索策略回归评估与基准指标" },
];

const app = useAppStore();
const memoryModalOpen = ref(false);
const saving = ref(false);
const saveMsg = ref<string | null>(null);
const saveErr = ref<string | null>(null);
const memType = ref<MemoryType>("user");
const memKey = ref("");
const memContent = ref("");
const evalStrategy = ref<"hybrid" | "keyword" | "vector">("hybrid");
const evalRunning = ref(false);
const apiKeyInput = ref("");
const backups = ref<BackupItemOut[]>([]);
const backupBusy = ref(false);
const backupMsg = ref<string | null>(null);
const backupErr = ref<string | null>(null);
const restoreTarget = ref<BackupItemOut | null>(null);
const testingEmb = ref(false);
const embTestMsg = ref<string | null>(null);
const extractingMem = ref(false);

async function handleTestEmbedding() {
  testingEmb.value = true;
  embTestMsg.value = null;
  saveErr.value = null;
  try {
    await submit();
    const res = await api.testEmbedding();
    embTestMsg.value = `连通成功：模型 ${res.model} · 维度 ${res.dim} · 耗时 ${res.latency_ms}ms（切换模型后请到知识库点击重建索引）`;
  } catch (err) {
    saveErr.value = err instanceof Error ? err.message : "Embedding 连通测试失败";
  } finally {
    testingEmb.value = false;
  }
}

async function handleAutoExtractMemory() {
  extractingMem.value = true;
  try {
    const items = await api.extractMemories(app.selectedKbId, app.sessionId);
    await app.fetchMemories();
    saveMsg.value = items.length > 0 ? "已从近期对话自动提炼并更新偏好记忆" : "暂无可提炼的近期对话记录";
  } finally {
    extractingMem.value = false;
  }
}

async function loadBackups() {
  try {
    backups.value = await api.listBackups();
  } catch {
    backups.value = [];
  }
}

async function handleCreateBackup() {
  backupBusy.value = true;
  backupMsg.value = null;
  backupErr.value = null;
  try {
    const item = await api.createBackup();
    await loadBackups();
    backupMsg.value = `已创建本地备份：${item.filename}`;
  } catch (err) {
    backupErr.value = err instanceof Error ? err.message : "备份失败";
  } finally {
    backupBusy.value = false;
  }
}

async function confirmRestoreBackup() {
  if (!restoreTarget.value) return;
  backupBusy.value = true;
  backupMsg.value = null;
  backupErr.value = null;
  try {
    const res = await api.restoreBackup(restoreTarget.value.filename);
    restoreTarget.value = null;
    await loadBackups();
    await app.bootstrap();
    backupMsg.value = `已从 ${res.restored_from} 恢复（自动保留恢复前快照 ${res.pre_restore_backup}）`;
  } catch (err) {
    backupErr.value = err instanceof Error ? err.message : "恢复失败";
  } finally {
    backupBusy.value = false;
  }
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

async function handleClearKey() {
  saveMsg.value = null;
  saveErr.value = null;
  await app.clearSavedApiKey();
  saveMsg.value = "已从系统钥匙串清除保存的 API Key";
}

async function triggerEval() {
  evalRunning.value = true;
  try {
    await app.runKbEvaluation(evalStrategy.value);
  } finally {
    evalRunning.value = false;
  }
}

async function submitMemory() {
  if (!memKey.value.trim() || !memContent.value.trim()) return;
  await app.addMemory({
    memory_type: memType.value,
    key: memKey.value.trim(),
    content: memContent.value.trim(),
  });
  memKey.value = "";
  memContent.value = "";
  memoryModalOpen.value = false;
}

const form = reactive({
  llm_provider: "local" as "local" | "openai",
  llm_base_url: "https://api.openai.com/v1",
  llm_model: "gpt-4o-mini",
  llm_timeout_seconds: 30,
  agent_max_steps: 4,
  context_token_budget: 6000,
  embedding_provider: "hash" as "hash" | "openai" | "ollama",
  embedding_base_url: "",
  embedding_model: "text-embedding-3-small",
  reranker_provider: "lexical" as "lexical" | "api",
  reranker_base_url: "",
  reranker_model: "BAAI/bge-reranker-v2-m3",
});

function syncFromStore() {
  if (!app.settings) return;
  form.llm_provider = app.settings.llm_provider;
  form.llm_base_url = app.settings.llm_base_url;
  form.llm_model = app.settings.llm_model;
  form.llm_timeout_seconds = app.settings.llm_timeout_seconds;
  form.agent_max_steps = app.settings.agent_max_steps;
  form.context_token_budget = app.settings.context_token_budget;
  form.embedding_provider = app.settings.embedding_provider || "hash";
  form.embedding_base_url = app.settings.embedding_base_url || "";
  form.embedding_model = app.settings.embedding_model || "text-embedding-3-small";
  form.reranker_provider = app.settings.reranker_provider || "lexical";
  form.reranker_base_url = app.settings.reranker_base_url || "";
  form.reranker_model = app.settings.reranker_model || "BAAI/bge-reranker-v2-m3";
}

async function refreshOnOpen() {
  saveMsg.value = null;
  saveErr.value = null;
  embTestMsg.value = null;
  if (!app.settings && app.backendOnline) {
    await app.fetchSettings();
  }
  if (app.backendOnline && app.selectedKbId !== null) {
    await app.fetchEvalRuns();
  }
  if (app.backendOnline) {
    await loadBackups();
  }
  syncFromStore();
}

function handleKeydown(e: KeyboardEvent) {
  if (e.key === "Escape" && props.open && !memoryModalOpen.value && restoreTarget.value === null) {
    emit("close");
  }
}

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) {
      window.addEventListener("keydown", handleKeydown);
      void refreshOnOpen();
    } else {
      window.removeEventListener("keydown", handleKeydown);
    }
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleKeydown);
});

watch(() => app.settings, syncFromStore);

async function submit() {
  saving.value = true;
  saveMsg.value = null;
  saveErr.value = null;
  try {
    const payload: Record<string, unknown> = { ...form };
    if (apiKeyInput.value.trim()) {
      payload.llm_api_key = apiKeyInput.value.trim();
    }
    await app.saveSettings(payload);
    apiKeyInput.value = "";
    saveMsg.value = "设置已保存并即时生效";
  } catch (err) {
    saveErr.value = err instanceof Error ? err.message : "保存失败";
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <Teleport to="body">
    <Transition name="settings-dialog">
      <div
        v-if="open"
        class="settings-backdrop"
        role="dialog"
        aria-modal="true"
        aria-label="系统设置"
        @click.self="emit('close')"
      >
        <section class="settings-modal">
          <aside class="settings-nav-col">
            <div class="settings-nav-title">系统设置</div>
            <nav class="settings-nav" role="tablist" aria-label="设置功能分区">
              <button
                v-for="sec in SECTIONS"
                :key="sec.id"
                type="button"
                role="tab"
                :aria-selected="activeSection === sec.id"
                class="settings-nav-btn"
                :class="{ active: activeSection === sec.id }"
                @click="activeSection = sec.id"
              >
                <svg v-if="sec.id === 'general'" class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
                  <circle cx="12" cy="12" r="3" />
                  <path d="M12 2v3M12 19v3M4.93 4.93l2.12 2.12M16.95 16.95l2.12 2.12M2 12h3M19 12h3M4.93 19.07l2.12-2.12M16.95 7.05l2.12-2.12" />
                </svg>
                <svg v-else-if="sec.id === 'models'" class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
                  <rect x="4" y="4" width="16" height="16" rx="2" />
                  <rect x="9" y="9" width="6" height="6" />
                  <path d="M9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 14h3M1 9h3M1 14h3" />
                </svg>
                <svg v-else-if="sec.id === 'agent'" class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
                  <path d="M12 3a7 7 0 0 0-4 12.7V18h8v-2.3A7 7 0 0 0 12 3z" />
                  <path d="M9 21h6" />
                </svg>
                <svg v-else-if="sec.id === 'backup'" class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
                  <ellipse cx="12" cy="5" rx="9" ry="3" />
                  <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5" />
                  <path d="M3 12c0 1.66 4 3 9 3s9-1.34 9-3" />
                </svg>
                <svg v-else class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
                  <path d="M16 18l6-6-6-6M8 6l-6 6 6 6" />
                </svg>
                <span>{{ sec.label }}</span>
              </button>
            </nav>
          </aside>

          <div class="settings-main">
            <header class="ws-header">
              <div class="ws-head-text">
                <h2 class="ws-title">{{ SECTIONS.find((s) => s.id === activeSection)?.label }}</h2>
                <p class="ws-subtitle">{{ SECTIONS.find((s) => s.id === activeSection)?.desc }}</p>
              </div>
              <div class="ws-head-actions">
                <button
                  v-if="activeSection === 'models' || activeSection === 'agent'"
                  type="button"
                  class="primary-btn"
                  :disabled="saving || !app.backendOnline"
                  @click="submit"
                >
                  {{ saving ? "保存中..." : "保存设置" }}
                </button>
                <button
                  type="button"
                  class="modal-close-btn"
                  aria-label="关闭系统设置"
                  @click="emit('close')"
                >
                  <svg class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" aria-hidden="true">
                    <path d="M18 6L6 18M6 6l12 12" />
                  </svg>
                </button>
              </div>
            </header>

            <form class="ws-body" @submit.prevent="submit">
        <p v-if="saveMsg" class="banner-ok">{{ saveMsg }}</p>
        <p v-if="saveErr" class="banner-err">{{ saveErr }}</p>

        <!-- 分区 1：通用与引导 -->
        <template v-if="activeSection === 'general'">
          <div class="setting-group">
            <h3 class="group-heading">外观与引导</h3>
            <article class="group-card">
              <div class="setting-row">
                <div class="setting-row-meta">
                  <span class="setting-row-title">界面外观</span>
                  <span class="setting-row-desc">在浅色「云雾靛蓝」与深色「深邃靛蓝」之间切换</span>
                </div>
                <div class="theme-segment" role="radiogroup" aria-label="界面外观">
                  <button
                    type="button"
                    role="radio"
                    :aria-checked="app.theme === 'light'"
                    class="segment-btn"
                    :class="{ active: app.theme === 'light' }"
                    @click="app.theme !== 'light' && app.toggleTheme()"
                  >
                    <svg class="icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
                      <circle cx="12" cy="12" r="4" />
                      <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
                    </svg>
                    <span>浅色</span>
                  </button>
                  <button
                    type="button"
                    role="radio"
                    :aria-checked="app.theme === 'dark'"
                    class="segment-btn"
                    :class="{ active: app.theme === 'dark' }"
                    @click="app.theme !== 'dark' && app.toggleTheme()"
                  >
                    <svg class="icon-xs" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
                      <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
                    </svg>
                    <span>深色</span>
                  </button>
                </div>
              </div>

              <div class="setting-row">
                <div class="setting-row-meta">
                  <span class="setting-row-title">新手引导</span>
                  <span class="setting-row-desc">重新查看 3 步快速上手向导</span>
                </div>
                <button type="button" class="row-action-btn" @click="emit('open-onboarding')">
                  重新打开
                </button>
              </div>
            </article>
          </div>

          <div class="setting-group">
            <h3 class="group-heading">本地存储与密钥</h3>
            <article class="group-card">
              <div class="setting-row">
                <div class="setting-row-meta">
                  <span class="setting-row-title">数据目录</span>
                  <span class="setting-row-desc">本地知识库索引与附件默认保存路径</span>
                </div>
                <span class="path-pill" :title="app.settings?.data_dir || 'data'">
                  {{ app.settings?.data_dir || "data" }}
                </span>
              </div>

              <div class="setting-row">
                <div class="setting-row-meta">
                  <span class="setting-row-title">API Key 托管</span>
                  <span class="setting-row-desc">密钥仅存入系统钥匙串或环境变量，不落盘数据库</span>
                </div>
                <div class="row-right-group">
                  <span class="status-tag" :class="app.settings?.has_api_key ? 'ok' : 'muted'">
                    {{ app.settings?.has_api_key ? "已托管" : "未配置" }}
                  </span>
                  <button
                    v-if="app.settings?.has_api_key"
                    type="button"
                    class="row-action-btn danger"
                    @click="handleClearKey"
                  >
                    清除密钥
                  </button>
                </div>
              </div>
            </article>
          </div>
        </template>

        <!-- 分区 2：模型与检索 -->
        <template v-else-if="activeSection === 'models'">
          <div class="setting-group">
            <h3 class="group-heading">大语言模型网关</h3>
            <article class="group-card">
              <div class="setting-row">
                <div class="setting-row-meta">
                  <label for="cfg-provider" class="setting-row-title">模型提供方</label>
                  <span class="setting-row-desc">切换离线抽取模式或 OpenAI 兼容在线接口</span>
                </div>
                <select id="cfg-provider" v-model="form.llm_provider" class="control-select">
                  <option value="local">local（离线确定性抽取）</option>
                  <option value="openai">openai（OpenAI 兼容接口）</option>
                </select>
              </div>

              <template v-if="form.llm_provider === 'openai'">
                <div class="setting-row">
                  <div class="setting-row-meta">
                    <label for="cfg-model" class="setting-row-title">模型名称</label>
                    <span class="setting-row-desc">接口调用的目标模型 ID，如 step-5 / gpt-4o-mini</span>
                  </div>
                  <input id="cfg-model" v-model="form.llm_model" type="text" required class="control-input" />
                </div>

                <div class="setting-row">
                  <div class="setting-row-meta">
                    <label for="cfg-base-url" class="setting-row-title">接口地址（Base URL）</label>
                    <span class="setting-row-desc">兼容 OpenAI Chat Completions 协议的服务端地址</span>
                  </div>
                  <input id="cfg-base-url" v-model="form.llm_base_url" type="url" required class="control-input" />
                </div>

                <div class="setting-row">
                  <div class="setting-row-meta">
                    <label for="cfg-api-key" class="setting-row-title">API Key</label>
                    <span class="setting-row-desc">保存时写入 macOS 钥匙串，不落盘数据库且不回显（留空保持不变）</span>
                  </div>
                  <input
                    id="cfg-api-key"
                    v-model="apiKeyInput"
                    type="password"
                    autocomplete="off"
                    placeholder="输入新 API Key..."
                    class="control-input"
                  />
                </div>
              </template>

              <div class="setting-row">
                <div class="setting-row-meta">
                  <label for="cfg-timeout" class="setting-row-title">请求超时</label>
                  <span class="setting-row-desc">单次模型请求的最长等待时间（1–300 秒）</span>
                </div>
                <div class="unit-input">
                  <input id="cfg-timeout" v-model.number="form.llm_timeout_seconds" type="number" min="1" max="300" step="1" class="tabular-nums" />
                  <span class="unit-suffix">秒</span>
                </div>
              </div>
            </article>
          </div>

          <div class="setting-group">
            <div class="group-heading-row">
              <h3 class="group-heading">语义向量（Embedding）</h3>
              <button
                type="button"
                class="row-action-btn"
                :disabled="testingEmb || !app.backendOnline"
                @click="handleTestEmbedding"
              >
                {{ testingEmb ? "探测中..." : "保存并探测向量维度" }}
              </button>
            </div>
            <p v-if="embTestMsg" class="banner-ok">{{ embTestMsg }}</p>
            <article class="group-card">
              <div class="setting-row">
                <div class="setting-row-meta">
                  <label for="cfg-emb-provider" class="setting-row-title">Embedding 提供方</label>
                  <span class="setting-row-desc">决定文档切片如何编码为语义向量（切换后需重建索引）</span>
                </div>
                <select id="cfg-emb-provider" v-model="form.embedding_provider" class="control-select">
                  <option value="hash">hash（离线零依赖快速索引）</option>
                  <option value="ollama">ollama（本地语义向量 如 bge-m3）</option>
                  <option value="openai">openai（云端 / SiliconFlow 接口）</option>
                </select>
              </div>

              <template v-if="form.embedding_provider !== 'hash'">
                <div class="setting-row">
                  <div class="setting-row-meta">
                    <label for="cfg-emb-model" class="setting-row-title">Embedding 模型名称</label>
                    <span class="setting-row-desc">如 bge-m3 或 text-embedding-3-small</span>
                  </div>
                  <input id="cfg-emb-model" v-model="form.embedding_model" type="text" placeholder="text-embedding-3-small" class="control-input" />
                </div>

                <div class="setting-row">
                  <div class="setting-row-meta">
                    <label for="cfg-emb-url" class="setting-row-title">Embedding 接口地址</label>
                    <span class="setting-row-desc">留空时 Ollama 默认 11434 端口，OpenAI 复用上方 Base URL</span>
                  </div>
                  <input id="cfg-emb-url" v-model="form.embedding_base_url" type="text" placeholder="http://127.0.0.1:11434/v1" class="control-input" />
                </div>
              </template>
            </article>
          </div>

          <div class="setting-group">
            <h3 class="group-heading">重排序（Reranker）</h3>
            <article class="group-card">
              <div class="setting-row">
                <div class="setting-row-meta">
                  <label for="cfg-rerank-provider" class="setting-row-title">重排序引擎</label>
                  <span class="setting-row-desc">对召回片段做二次精排，提升长文档命中精准度</span>
                </div>
                <select id="cfg-rerank-provider" v-model="form.reranker_provider" class="control-select">
                  <option value="lexical">lexical（本地词项短语重排）</option>
                  <option value="api">api（Cross-Encoder /v1/rerank）</option>
                </select>
              </div>

              <div v-if="form.reranker_provider === 'api'" class="setting-row">
                <div class="setting-row-meta">
                  <label for="cfg-rerank-model" class="setting-row-title">Reranker 模型名称</label>
                  <span class="setting-row-desc">例如 BAAI/bge-reranker-v2-m3</span>
                </div>
                <input id="cfg-rerank-model" v-model="form.reranker_model" type="text" placeholder="BAAI/bge-reranker-v2-m3" class="control-input" />
              </div>
            </article>
          </div>
        </template>

        <!-- 分区 3：Agent 与记忆 -->
        <template v-else-if="activeSection === 'agent'">
          <div class="setting-group">
            <h3 class="group-heading">推理与上下文预算</h3>
            <article class="group-card">
              <div class="setting-row">
                <div class="setting-row-meta">
                  <label for="cfg-max-steps" class="setting-row-title">单轮最大检索步数</label>
                  <span class="setting-row-desc">Agent 多步检索与深度研究允许执行的工具调用上限（1–10）</span>
                </div>
                <div class="unit-input">
                  <input id="cfg-max-steps" v-model.number="form.agent_max_steps" type="number" min="1" max="10" class="tabular-nums" />
                  <span class="unit-suffix">步</span>
                </div>
              </div>

              <div class="setting-row">
                <div class="setting-row-meta">
                  <label for="cfg-budget" class="setting-row-title">上下文 Token 预算</label>
                  <span class="setting-row-desc">每轮注入给模型的证据片段总字数上限（500–262144，最高 256K）</span>
                </div>
                <div class="unit-input wide">
                  <input id="cfg-budget" v-model.number="form.context_token_budget" type="number" min="500" max="262144" step="500" class="tabular-nums" />
                  <span class="unit-suffix">Tokens</span>
                </div>
              </div>
            </article>
          </div>

          <div class="setting-group">
            <div class="group-heading-row">
              <h3 class="group-heading">用户与知识库记忆</h3>
              <div class="row-right-group">
                <button
                  type="button"
                  class="row-action-btn"
                  :disabled="extractingMem"
                  @click="handleAutoExtractMemory"
                >
                  {{ extractingMem ? "提炼中..." : "从近期对话自动提炼" }}
                </button>
                <button type="button" class="row-action-btn" @click="memoryModalOpen = true">添加记忆</button>
              </div>
            </div>
            <article class="group-card">
              <template v-if="app.memories.length > 0">
                <div v-for="m in app.memories" :key="m.id" class="setting-row">
                  <div class="setting-row-meta">
                    <div class="row-title-with-tag">
                      <span class="status-tag muted">{{ m.memory_type }}</span>
                      <span class="setting-row-title">{{ m.key }}</span>
                    </div>
                    <span class="setting-row-desc">{{ m.content }}</span>
                  </div>
                  <div class="row-right-group">
                    <button type="button" class="row-action-btn" @click="app.toggleMemory(m.id, !m.enabled)">
                      {{ m.enabled ? "已启用" : "已停用" }}
                    </button>
                    <button type="button" class="row-action-btn danger" @click="app.deleteMemory(m.id)">删除</button>
                  </div>
                </div>
              </template>
              <div v-else class="setting-empty">
                暂无记忆条目，可手动添加或点击右上角「从近期对话自动提炼」。
              </div>
            </article>
          </div>
        </template>

        <!-- 分区 4：数据与备份 -->
        <template v-else-if="activeSection === 'backup'">
          <div class="setting-group">
            <div class="group-heading-row">
              <h3 class="group-heading">SQLite 在线热备份</h3>
              <button
                type="button"
                class="row-action-btn"
                :disabled="backupBusy || !app.backendOnline"
                @click="handleCreateBackup"
              >
                {{ backupBusy ? "处理中..." : "立即创建备份" }}
              </button>
            </div>
            <p v-if="backupMsg" class="banner-ok">{{ backupMsg }}</p>
            <p v-if="backupErr" class="banner-err">{{ backupErr }}</p>
            <article class="group-card">
              <template v-if="backups.length > 0">
                <div v-for="bk in backups.slice(0, 8)" :key="bk.filename" class="setting-row tabular-nums">
                  <div class="setting-row-meta">
                    <span class="setting-row-title mono-val">{{ bk.filename }}</span>
                    <span class="setting-row-desc">文件大小：{{ formatSize(bk.size_bytes) }}</span>
                  </div>
                  <button
                    type="button"
                    class="row-action-btn"
                    :disabled="backupBusy"
                    @click="restoreTarget = bk"
                  >
                    恢复此备份
                  </button>
                </div>
              </template>
              <div v-else class="setting-empty">
                暂无本地快照。点击右上角即可在线热备份 SQLite 数据库，不中断当前服务。
              </div>
            </article>
          </div>
        </template>

        <!-- 分区 5：开发者工具 -->
        <template v-else>
          <div class="setting-group">
            <h3 class="group-heading">
              检索策略回归评估{{ app.selectedKb ? ` · ${app.selectedKb.name}` : "" }}
            </h3>
            <article class="group-card">
              <template v-if="app.selectedKb">
                <div class="setting-row">
                  <div class="setting-row-meta">
                    <label for="eval-strategy" class="setting-row-title">检索策略</label>
                    <span class="setting-row-desc">对比混合检索、FTS5 关键词与纯向量召回的命中率与引用准确度</span>
                  </div>
                  <div class="row-right-group">
                    <select id="eval-strategy" v-model="evalStrategy" class="control-select compact">
                      <option value="hybrid">hybrid（混合检索 + 重排序）</option>
                      <option value="keyword">keyword（FTS5 关键词）</option>
                      <option value="vector">vector（语义向量）</option>
                    </select>
                    <button type="button" class="row-action-btn" :disabled="evalRunning" @click="triggerEval">
                      {{ evalRunning ? "评估中..." : "运行回归评估" }}
                    </button>
                  </div>
                </div>

                <div v-for="ev in app.evalRuns.slice(0, 5)" :key="ev.id" class="setting-row tabular-nums">
                  <div class="setting-row-meta">
                    <span class="setting-row-title">
                      {{ ev.strategy }} · 通过 {{ ev.passed_cases }}/{{ ev.total_cases }}
                    </span>
                    <span class="setting-row-desc">{{ ev.model_name }} / {{ ev.chunk_strategy }}</span>
                  </div>
                  <div class="eval-metrics">
                    <span class="metric-chip">Hit@5 {{ (ev.hit_rate_at_5 * 100).toFixed(0) }}%</span>
                    <span class="metric-chip">MRR {{ ev.mrr.toFixed(2) }}</span>
                    <span class="metric-chip">引用 {{ (ev.citation_validity * 100).toFixed(0) }}%</span>
                    <span class="metric-chip">{{ ev.avg_latency_ms }}ms</span>
                  </div>
                </div>
              </template>
              <div v-else class="setting-empty">
                请先在左侧选择一个知识库，再运行检索策略回归评估。
              </div>
            </article>
          </div>
        </template>
            </form>
          </div>
        </section>
      </div>
    </Transition>
  </Teleport>

    <BaseModal
      :open="restoreTarget !== null"
      title="确认恢复本地数据库备份"
      subtitle="恢复前系统会自动创建一份 pre_restore_ 安全快照，防止误操作"
      max-width="sm"
      :closeable="!backupBusy"
      @close="restoreTarget = null"
    >
      <p class="info-label">
        即将从 <strong class="mono-val">{{ restoreTarget?.filename }}</strong> 恢复当前本地数据库，恢复后将自动刷新知识库与会话列表。
      </p>
      <template #footer>
        <button type="button" class="secondary-btn" :disabled="backupBusy" @click="restoreTarget = null">
          取消
        </button>
        <button type="button" class="primary-btn" :disabled="backupBusy" @click="confirmRestoreBackup">
          {{ backupBusy ? "恢复中..." : "确认恢复" }}
        </button>
      </template>
    </BaseModal>

    <BaseModal
      :open="memoryModalOpen"
      title="添加记忆条目"
      subtitle="记录你的问答偏好或当前知识库规则，将在对话中自动生效"
      max-width="sm"
      @close="memoryModalOpen = false"
    >
      <div class="modal-fields">
        <div class="field">
          <label for="mem-type">记忆类型</label>
          <select id="mem-type" v-model="memType">
            <option value="user">用户偏好</option>
            <option value="kb">知识库规则</option>
            <option value="learning">学习记忆</option>
          </select>
        </div>
        <div class="field">
          <label for="mem-key">记忆标签</label>
          <input id="mem-key" v-model="memKey" type="text" placeholder="例如：解释风格" />
        </div>
        <div class="field">
          <label for="mem-content">记忆内容</label>
          <input id="mem-content" v-model="memContent" type="text" placeholder="例如：优先用简洁要点和代码示例说明" />
        </div>
      </div>
      <template #footer>
        <button type="button" class="secondary-btn" @click="memoryModalOpen = false">取消</button>
        <button type="button" class="primary-btn" :disabled="!memKey.trim() || !memContent.trim()" @click="submitMemory">
          保存记忆
        </button>
      </template>
    </BaseModal>
</template>

<style scoped>
.settings-backdrop {
  position: fixed;
  inset: 0;
  z-index: 100;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--sp-6);
  background: var(--modal-scrim);
  backdrop-filter: blur(4px);
}

.settings-modal {
  width: min(880px, 100%);
  height: min(640px, 86vh);
  display: flex;
  overflow: hidden;
  border-radius: var(--radius-lg);
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
  box-shadow: var(--modal-shadow);
}

.settings-nav-col {
  width: 200px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
  padding: var(--sp-5) var(--sp-3) var(--sp-6);
  background: var(--sb-bg);
  border-right: 1px solid var(--border-subtle);
}

.settings-nav-title {
  padding: 0 var(--sp-3);
  font-size: 15px;
  font-weight: 600;
  color: var(--text-primary);
}

.settings-nav {
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
  overflow-y: auto;
}

.settings-main {
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: var(--bg-canvas);
}

.ws-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-4);
  padding: var(--sp-5) var(--sp-6);
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border-subtle);
  flex-shrink: 0;
}

.ws-head-text {
  min-width: 0;
}

.ws-head-actions {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-2);
  flex-shrink: 0;
}

.modal-close-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  padding: 0;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text-secondary);
  cursor: pointer;
  transition: background var(--transition-fast), color var(--transition-fast);
}

.modal-close-btn:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.settings-dialog-enter-active,
.settings-dialog-leave-active {
  transition: opacity 180ms ease;
}

.settings-dialog-enter-active .settings-modal,
.settings-dialog-leave-active .settings-modal {
  transition: transform 200ms cubic-bezier(0.2, 0, 0, 1), opacity 180ms ease;
}

.settings-dialog-enter-from,
.settings-dialog-leave-to {
  opacity: 0;
}

.settings-dialog-enter-from .settings-modal,
.settings-dialog-leave-to .settings-modal {
  transform: scale(0.97) translateY(6px);
  opacity: 0;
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

.settings-nav-btn {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  height: 36px;
  padding: 0 var(--sp-3);
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  font-size: 13px;
  font-weight: 500;
  text-align: left;
  cursor: pointer;
  white-space: nowrap;
  transition: background var(--transition-fast), color var(--transition-fast), border-color var(--transition-fast);
}

.settings-nav-btn:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.settings-nav-btn.active {
  background: var(--accent-soft);
  border-color: var(--border-subtle);
  color: var(--accent);
  font-weight: 600;
}

.icon-sm {
  width: 15px;
  height: 15px;
  flex-shrink: 0;
}

.ws-body {
  display: flex;
  flex-direction: column;
  gap: var(--sp-6);
  padding: var(--sp-5) var(--sp-6) var(--sp-6);
  overflow-y: auto;
  flex: 1;
  min-width: 0;
}

.info-meta {
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
}

.info-hint {
  font-size: 12px;
  color: var(--text-muted);
}

.setting-group {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.group-heading {
  margin: 0;
  padding: 0 var(--sp-1);
  font-size: 12px;
  font-weight: 600;
  color: var(--text-muted);
}

.group-heading-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
}

.control-input,
.control-select {
  width: 248px;
  height: 34px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 13px;
  flex-shrink: 0;
  transition: border-color var(--transition-fast), box-shadow var(--transition-fast);
}

.control-select.compact {
  width: 210px;
}

.control-input:focus,
.control-select:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.unit-input {
  display: inline-flex;
  align-items: center;
  width: 112px;
  height: 34px;
  padding: 0 var(--sp-2);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  flex-shrink: 0;
}

.unit-input.wide {
  width: 148px;
}

.unit-input:focus-within {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.unit-input input {
  width: 100%;
  min-width: 0;
  border: none;
  background: transparent;
  outline: none;
  font-size: 13px;
  color: var(--text-primary);
}

.unit-suffix {
  font-size: 12px;
  color: var(--text-muted);
  white-space: nowrap;
  padding-left: var(--sp-1);
}

.row-title-with-tag {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
}

.setting-empty {
  padding: var(--sp-5) var(--sp-4);
  font-size: 13px;
  color: var(--text-muted);
  text-align: center;
}

.metric-chip {
  padding: 2px var(--sp-2);
  border-radius: 999px;
  background: var(--bg-surface-muted);
  border: 1px solid var(--border-subtle);
  font-size: 12px;
  color: var(--text-secondary);
  white-space: nowrap;
}

.group-card {
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  overflow: hidden;
}

.setting-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-4);
  padding: var(--sp-4);
  border-bottom: 1px solid var(--border-subtle);
}

.setting-row:last-child {
  border-bottom: none;
}

.setting-row-meta {
  display: flex;
  flex-direction: column;
  gap: var(--sp-1);
  min-width: 0;
}

.setting-row-title {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
}

.setting-row-desc {
  font-size: 12px;
  color: var(--text-muted);
}

.theme-segment {
  display: inline-flex;
  align-items: center;
  padding: 3px;
  border-radius: var(--radius-sm);
  background: var(--bg-surface-muted);
  border: 1px solid var(--border-subtle);
  gap: 2px;
  flex-shrink: 0;
}

.segment-btn {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
  height: 26px;
  padding: 0 var(--sp-3);
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
  transition: background var(--transition-fast), color var(--transition-fast), box-shadow var(--transition-fast);
}

.segment-btn.active {
  background: var(--bg-surface);
  color: var(--accent);
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(26, 35, 58, 0.08);
}

.row-action-btn {
  height: 32px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  flex-shrink: 0;
  cursor: pointer;
  transition: background var(--transition-fast), border-color var(--transition-fast), color var(--transition-fast);
}

.row-action-btn:hover {
  background: var(--bg-hover);
  border-color: var(--accent);
  color: var(--accent);
}

.row-action-btn.danger:hover {
  border-color: var(--status-err-fg);
  background: var(--status-err-bg);
  color: var(--status-err-fg);
}

.row-right-group {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-2);
  flex-shrink: 0;
}

.path-pill {
  max-width: 280px;
  padding: var(--sp-1) var(--sp-2);
  border-radius: var(--radius-sm);
  background: var(--bg-surface-muted);
  border: 1px solid var(--border-subtle);
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--text-secondary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  flex-shrink: 0;
}

.icon-xs {
  width: 13px;
  height: 13px;
  flex-shrink: 0;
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

.card-title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}

.card-head-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
}

.modal-fields {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
}

.info-grid {
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
}

.info-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-4);
}

.info-label {
  font-size: 13px;
  color: var(--text-secondary);
}

.mono-val {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--text-primary);
}

.status-tag {
  font-size: 12px;
  font-weight: 500;
  padding: var(--sp-1) var(--sp-2);
  border-radius: 999px;
  white-space: nowrap;
  flex-shrink: 0;
}

.status-tag.ok {
  background: var(--status-ok-bg);
  color: var(--status-ok-fg);
}

.status-tag.muted {
  background: var(--bg-surface-muted);
  color: var(--text-muted);
}

.fields-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--sp-3) var(--sp-4);
}

.field {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.field-wide {
  grid-column: 1 / -1;
}

.field label {
  font-size: 12px;
  color: var(--text-secondary);
}

.field input,
.field select {
  height: 36px;
  padding: 0 var(--sp-3);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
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
  height: 32px;
  border: 1px solid var(--border-strong);
  background: var(--bg-canvas);
}

.banner-ok {
  margin: 0;
  padding: var(--sp-2) var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--status-ok-bg);
  color: var(--status-ok-fg);
  font-size: 13px;
}

.banner-err {
  margin: 0;
  padding: var(--sp-2) var(--sp-3);
  border-radius: var(--radius-sm);
  background: var(--status-err-bg);
  color: var(--status-err-fg);
  font-size: 13px;
}

@media (max-width: 720px) {
  .settings-backdrop {
    padding: var(--sp-3);
  }

  .settings-modal {
    flex-direction: column;
    height: min(90vh, 720px);
  }

  .settings-nav-col {
    width: 100%;
    padding: var(--sp-3) var(--sp-4);
    border-right: none;
    border-bottom: 1px solid var(--border-subtle);
    gap: var(--sp-2);
  }

  .settings-nav-title {
    padding: 0;
  }

  .settings-nav {
    flex-direction: row;
    overflow-x: auto;
  }

  .fields-grid {
    grid-template-columns: 1fr;
  }

  .setting-row {
    flex-direction: column;
    align-items: flex-start;
  }

  .control-input,
  .control-select,
  .control-select.compact {
    width: 100%;
  }

  .info-row {
    flex-direction: column;
    align-items: flex-start;
  }
}

.mem-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.mem-row {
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

.mem-actions {
  display: flex;
  gap: var(--sp-2);
  flex-shrink: 0;
}

.eval-btn-wrap {
  justify-content: flex-end;
}

.eval-metrics {
  display: flex;
  flex-wrap: wrap;
  gap: var(--sp-3);
  font-size: 12px;
  color: var(--text-secondary);
}
</style>
