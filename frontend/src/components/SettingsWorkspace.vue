<script setup lang="ts">
import { onMounted, reactive, ref, watch } from "vue";
import { useAppStore } from "../stores/app";
import type { MemoryType } from "../types/api";

const app = useAppStore();
const saving = ref(false);
const saveMsg = ref<string | null>(null);
const saveErr = ref<string | null>(null);
const memType = ref<MemoryType>("user");
const memKey = ref("");
const memContent = ref("");
const evalStrategy = ref<"hybrid" | "keyword" | "vector">("hybrid");
const evalRunning = ref(false);
const apiKeyInput = ref("");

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
}

const form = reactive({
  llm_provider: "local" as "local" | "openai",
  llm_base_url: "https://api.openai.com/v1",
  llm_model: "gpt-4o-mini",
  llm_timeout_seconds: 30,
  agent_max_steps: 4,
  context_token_budget: 6000,
});

function syncFromStore() {
  if (!app.settings) return;
  form.llm_provider = app.settings.llm_provider;
  form.llm_base_url = app.settings.llm_base_url;
  form.llm_model = app.settings.llm_model;
  form.llm_timeout_seconds = app.settings.llm_timeout_seconds;
  form.agent_max_steps = app.settings.agent_max_steps;
  form.context_token_budget = app.settings.context_token_budget;
}

onMounted(async () => {
  if (!app.settings && app.backendOnline) {
    await app.fetchSettings();
  }
  if (app.backendOnline && app.selectedKbId !== null) {
    await app.fetchEvalRuns();
  }
  syncFromStore();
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
  <section class="workspace" aria-label="系统设置">
    <header class="ws-header">
      <div>
        <h1 class="ws-title">系统设置</h1>
        <p class="ws-subtitle">配置本地与模型运行参数，敏感密钥仅通过环境变量注入</p>
      </div>
      <button type="button" class="primary-btn" :disabled="saving || !app.backendOnline" @click="submit">
        {{ saving ? "保存中..." : "保存设置" }}
      </button>
    </header>

    <form class="ws-body" @submit.prevent="submit">
      <p v-if="saveMsg" class="banner-ok">{{ saveMsg }}</p>
      <p v-if="saveErr" class="banner-err">{{ saveErr }}</p>

      <article class="card">
        <h2 class="card-title">通用与本地存储</h2>
        <div class="info-grid">
          <div class="info-row">
            <span class="info-label">界面主题</span>
            <button type="button" class="secondary-btn" @click="app.toggleTheme()">
              {{ app.theme === "light" ? "当前浅色（切为深色）" : "当前深色（切为浅色）" }}
            </button>
          </div>
          <div class="info-row">
            <span class="info-label">本地数据目录</span>
            <span class="mono-val">{{ app.settings?.data_dir || "data" }}</span>
          </div>
          <div class="info-row">
            <span class="info-label">API Key 状态（环境变量 / 系统钥匙串）</span>
            <div class="mem-actions">
              <span class="status-tag" :class="app.settings?.has_api_key ? 'ok' : 'muted'">
                {{ app.settings?.has_api_key ? "已配置（安全托管）" : "未配置（仅可用离线模式）" }}
              </span>
              <button
                v-if="app.settings?.has_api_key"
                type="button"
                class="secondary-btn"
                @click="handleClearKey"
              >
                清除钥匙串 Key
              </button>
            </div>
          </div>
        </div>
      </article>

      <article class="card">
        <h2 class="card-title">模型网关设置</h2>
        <div class="fields-grid">
          <div class="field">
            <label for="cfg-provider">模型提供方</label>
            <select id="cfg-provider" v-model="form.llm_provider">
              <option value="local">local（离线确定性抽取）</option>
              <option value="openai">openai（OpenAI 兼容接口）</option>
            </select>
          </div>
          <div class="field">
            <label for="cfg-model">模型名称</label>
            <input id="cfg-model" v-model="form.llm_model" type="text" required />
          </div>
          <div class="field field-wide">
            <label for="cfg-base-url">接口地址（Base URL）</label>
            <input id="cfg-base-url" v-model="form.llm_base_url" type="url" required />
          </div>
          <div class="field field-wide">
            <label for="cfg-api-key">API Key（保存时写入 macOS 钥匙串，不落盘数据库且不回显）</label>
            <input
              id="cfg-api-key"
              v-model="apiKeyInput"
              type="password"
              autocomplete="off"
              placeholder="输入新 API Key 后点击右上角「保存设置」（留空则保持不变）"
            />
          </div>
          <div class="field">
            <label for="cfg-timeout">请求超时（秒）</label>
            <input id="cfg-timeout" v-model.number="form.llm_timeout_seconds" type="number" min="1" max="300" step="1" class="tabular-nums" />
          </div>
        </div>
      </article>

      <article class="card">
        <h2 class="card-title">Agent 与上下文预算</h2>
        <div class="fields-grid">
          <div class="field">
            <label for="cfg-max-steps">单轮最大检索步数（1–10）</label>
            <input id="cfg-max-steps" v-model.number="form.agent_max_steps" type="number" min="1" max="10" class="tabular-nums" />
          </div>
          <div class="field">
            <label for="cfg-budget">上下文 Token 预算（500–128000）</label>
            <input id="cfg-budget" v-model.number="form.context_token_budget" type="number" min="500" max="128000" step="500" class="tabular-nums" />
          </div>
        </div>
      </article>

      <article class="card">
        <h2 class="card-title">用户与知识库记忆（M-13）</h2>
        <div class="fields-grid">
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
          <div class="field field-wide">
            <label for="mem-content">记忆内容</label>
            <input id="mem-content" v-model="memContent" type="text" placeholder="例如：优先用简洁要点和代码示例说明" />
          </div>
        </div>
        <div>
          <button type="button" class="secondary-btn" @click="submitMemory">添加记忆</button>
        </div>
        <ul v-if="app.memories.length > 0" class="mem-list">
          <li v-for="m in app.memories" :key="m.id" class="mem-row">
            <div>
              <strong>[{{ m.memory_type }}] {{ m.key }}</strong>：{{ m.content }}
            </div>
            <div class="mem-actions">
              <button type="button" class="secondary-btn" @click="app.toggleMemory(m.id, !m.enabled)">
                {{ m.enabled ? "已启用" : "已停用" }}
              </button>
              <button type="button" class="secondary-btn" @click="app.deleteMemory(m.id)">删除</button>
            </div>
          </li>
        </ul>
      </article>

      <article v-if="app.selectedKb" class="card">
        <h2 class="card-title">开发者评估基准（M-17）</h2>
        <div class="fields-grid">
          <div class="field">
            <label for="eval-strategy">检索策略</label>
            <select id="eval-strategy" v-model="evalStrategy">
              <option value="hybrid">hybrid（混合检索 + 重排序）</option>
              <option value="keyword">keyword（FTS5 关键词）</option>
              <option value="vector">vector（语义向量）</option>
            </select>
          </div>
          <div class="field eval-btn-wrap">
            <button type="button" class="secondary-btn" :disabled="evalRunning" @click="triggerEval">
              {{ evalRunning ? "评估中..." : "运行回归评估" }}
            </button>
          </div>
        </div>
        <ul v-if="app.evalRuns.length > 0" class="mem-list">
          <li v-for="ev in app.evalRuns.slice(0, 5)" :key="ev.id" class="mem-row tabular-nums">
            <div>
              <strong>{{ ev.strategy }}</strong>（{{ ev.model_name }} / {{ ev.chunk_strategy }}）·
              通过 {{ ev.passed_cases }}/{{ ev.total_cases }}
            </div>
            <div class="eval-metrics">
              <span>Hit@5 {{ (ev.hit_rate_at_5 * 100).toFixed(0) }}%</span>
              <span>MRR {{ ev.mrr.toFixed(2) }}</span>
              <span>引用 {{ (ev.citation_validity * 100).toFixed(0) }}%</span>
              <span>拒答 {{ (ev.abstention_accuracy * 100).toFixed(0) }}%</span>
              <span>{{ ev.avg_latency_ms }}ms</span>
            </div>
          </li>
        </ul>
      </article>
    </form>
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
  padding: 2px var(--sp-2);
  border-radius: 999px;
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
  .fields-grid {
    grid-template-columns: 1fr;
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
