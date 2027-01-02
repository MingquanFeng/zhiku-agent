import { defineStore } from "pinia";
import { api } from "../services/api";
import type {
  AppSettings,
  AppSettingsUpdate,
  ChunkItem,
  CitationBrief,
  CitationDetail,
  DocumentDetail,
  DocumentItem,
  DocumentVersionItem,
  EvalRunItem,
  IngestionJob,
  KbHealthReport,
  KnowledgeBase,
  KnowledgeBaseUpdate,
  KnowledgeGraphData,
  LearningPlan,
  MemoryItem,
  MemoryType,
  NoteCreate,
  NoteItem,
  ReaderDocumentData,
  RelatedDocumentItem,
  RunEvent,
  RunResult,
  SessionBrief,
} from "../types/api";

export type WorkspaceTab = "chat" | "knowledge" | "notes" | "learning" | "settings";
export type ThemeMode = "light" | "dark";

export interface ChatTurn {
  id: string;
  query: string;
  run: RunResult | null;
  events: RunEvent[];
  pending: boolean;
  streamingAnswer?: string;
  streamStage?: string;
  error: string | null;
}

/** 全局应用状态（M-18：状态由 Pinia 管理）。 */
export const useAppStore = defineStore("app", {
  state: () => ({
    backendBase: "http://127.0.0.1:8000",
    backendOnline: false,
    theme: "light" as ThemeMode,
    activeTab: "chat" as WorkspaceTab,
    rightPanelOpen: false,

    knowledgeBases: [] as KnowledgeBase[],
    selectedKbId: null as number | null,
    documents: [] as DocumentItem[],
    selectedDoc: null as DocumentDetail | null,
    selectedDocChunks: [] as ChunkItem[],
    selectedDocVersions: [] as DocumentVersionItem[],
    selectedDocRelated: [] as RelatedDocumentItem[],
    healthReport: null as KbHealthReport | null,

    activeJob: null as IngestionJob | null,
    reindexing: false,
    sessionId: null as number | null,
    sessions: [] as SessionBrief[],
    qaKbIds: [] as number[],
    pinnedDocIds: [] as number[],
    qaMode: "qa" as "qa" | "research",
    chatTurns: [] as ChatTurn[],
    activeAbortController: null as AbortController | null,
    selectedCitation: null as CitationDetail | null,
    citationLoading: false,
    readerData: null as ReaderDocumentData | null,
    readerHighlightChunkId: null as number | null,
    readerTargetPage: null as number | null,
    settings: null as AppSettings | null,
    notes: [] as NoteItem[],
    memories: [] as MemoryItem[],
    learningPlans: [] as LearningPlan[],
    knowledgeGraph: null as KnowledgeGraphData | null,
    evalRuns: [] as EvalRunItem[],

    loadingKbs: false,
    loadingDocs: false,
    bootstrapping: false,
    reconnectTimer: null as number | null,
    errorBanner: null as string | null,
    createKbTrigger: 0,
    importModalTrigger: 0,
    healthCheckTrigger: 0,
    notesOriginFilter: "" as string,
    commandPaletteOpen: false,
    settingsModalOpen: false,
    isHomeView: true,
    sidebarCollapsed: localStorage.getItem("zhiku-sb-collapsed") === "1",
  }),

  getters: {
    selectedKb(state): KnowledgeBase | null {
      return state.knowledgeBases.find((k) => k.id === state.selectedKbId) ?? null;
    },
    sessionsForKb(state) {
      return (kbId: number): SessionBrief[] =>
        state.sessions.filter((s) => s.knowledge_base_ids.includes(kbId));
    },
  },

  actions: {
    initTheme() {
      const saved = localStorage.getItem("zhiku-theme");
      if (saved === "light" || saved === "dark") {
        this.theme = saved;
      } else if (window.matchMedia("(prefers-color-scheme: dark)").matches) {
        this.theme = "dark";
      }
      document.documentElement.dataset.theme = this.theme;
    },

    toggleTheme() {
      this.theme = this.theme === "light" ? "dark" : "light";
      localStorage.setItem("zhiku-theme", this.theme);
      document.documentElement.dataset.theme = this.theme;
    },

    triggerCreateKb() {
      this.createKbTrigger += 1;
    },

    triggerImportModal() {
      this.activeTab = "knowledge";
      this.importModalTrigger += 1;
    },

    triggerHealthCheckModal() {
      this.activeTab = "knowledge";
      this.healthCheckTrigger += 1;
    },

    openNotesWithOrigin(origin: string) {
      this.activeTab = "notes";
      this.notesOriginFilter = origin;
      void this.fetchNotes(origin || null, null);
    },

    dismissError() {
      this.errorBanner = null;
    },

    stopAutoReconnect() {
      if (this.reconnectTimer !== null) {
        window.clearInterval(this.reconnectTimer);
        this.reconnectTimer = null;
      }
    },

    startAutoReconnect() {
      if (this.reconnectTimer !== null) return;
      this.reconnectTimer = window.setInterval(() => {
        if (this.backendOnline) {
          this.stopAutoReconnect();
          return;
        }
        void this.tryConnectOnce();
      }, 2000);
    },

    async tryConnectOnce(): Promise<boolean> {
      try {
        await api.getHealth();
        this.stopAutoReconnect();
        this.backendOnline = true;
        this.errorBanner = null;
        await Promise.all([
          this.fetchKnowledgeBases(),
          this.fetchSettings(),
          this.fetchNotes(),
          this.fetchMemories(),
          this.fetchSessions(),
        ]);
        return true;
      } catch {
        return false;
      }
    },

    async bootstrap() {
      if (this.bootstrapping) return;
      this.bootstrapping = true;
      try {
        // 首次冷启动或 macOS 弹出「允许访问文稿」授权框时，耐心等待最多 25 秒
        for (let i = 0; i < 50; i += 1) {
          if (await this.tryConnectOnce()) {
            return;
          }
          await new Promise((r) => setTimeout(r, 500));
        }
        this.backendOnline = false;
        this.errorBanner = "本地引擎正在启动或等待系统文件权限（点击「允许」后将自动连接）";
        // 超时后不放弃，开启后台 2 秒静默自愈轮询，用户点完「允许」后瞬间自动恢复
        this.startAutoReconnect();
      } finally {
        this.bootstrapping = false;
      }
    },

    async fetchKnowledgeBases() {
      this.loadingKbs = true;
      try {
        this.knowledgeBases = await api.listKnowledgeBases();
        if (this.selectedKbId === null && this.knowledgeBases.length > 0) {
          await this.selectKb(this.knowledgeBases[0].id);
        } else if (this.selectedKbId !== null) {
          await this.fetchDocuments(this.selectedKbId);
        }
      } catch (err) {
        this.errorBanner = err instanceof Error ? err.message : "加载知识库失败";
      } finally {
        this.loadingKbs = false;
      }
    },

    async selectKb(kbId: number) {
      this.selectedKbId = kbId;
      this.qaKbIds = [kbId];
      this.pinnedDocIds = [];
      this.selectedDoc = null;
      this.selectedDocChunks = [];
      this.selectedDocVersions = [];
      this.selectedDocRelated = [];
      this.healthReport = null;
      await this.fetchDocuments(kbId);
    },

    toggleQaKb(kbId: number) {
      if (this.qaKbIds.includes(kbId)) {
        if (this.qaKbIds.length > 1) {
          this.qaKbIds = this.qaKbIds.filter((id) => id !== kbId);
        }
      } else {
        this.qaKbIds = [...this.qaKbIds, kbId];
      }
    },

    togglePinnedDoc(docId: number) {
      if (this.pinnedDocIds.includes(docId)) {
        this.pinnedDocIds = this.pinnedDocIds.filter((id) => id !== docId);
      } else {
        this.pinnedDocIds = [...this.pinnedDocIds, docId];
      }
    },

    async openReaderForDocument(docId: number, chunkId?: number | null, page?: number | null) {
      this.rightPanelOpen = true;
      this.readerHighlightChunkId = chunkId ?? null;
      this.readerTargetPage = page ?? null;
      try {
        this.readerData = await api.getDocumentReader(docId);
      } catch (err) {
        this.errorBanner = err instanceof Error ? err.message : "加载内置阅读器失败";
      }
    },

    askEntityFromGraph(entityName: string) {
      this.activeTab = "chat";
      void this.askQuestion(`请详细梳理知识库中关于「${entityName}」的核心定义、关联脉络与应用场景`);
    },

    async createKb(name: string, description: string) {
      const kb = await api.createKnowledgeBase({
        name: name.trim(),
        description: description.trim() || null,
      });
      await this.fetchKnowledgeBases();
      await this.selectKb(kb.id);
      return kb;
    },

    async updateKb(kbId: number, payload: KnowledgeBaseUpdate) {
      const updated = await api.updateKnowledgeBase(kbId, payload);
      await this.fetchKnowledgeBases();
      return updated;
    },

    async deleteKb(kbId: number) {
      await api.deleteKnowledgeBase(kbId);
      if (this.selectedKbId === kbId) {
        this.selectedKbId = null;
        this.documents = [];
        this.selectedDoc = null;
        this.selectedDocChunks = [];
        this.selectedDocVersions = [];
        this.selectedDocRelated = [];
        this.healthReport = null;
        this.resetChat();
      }
      await this.fetchKnowledgeBases();
    },

    async fetchDocuments(kbId: number, query?: string) {
      this.loadingDocs = true;
      try {
        this.documents = await api.listDocuments(kbId, query);
      } catch (err) {
        this.errorBanner = err instanceof Error ? err.message : "加载文档列表失败";
      } finally {
        this.loadingDocs = false;
      }
    },

    async deleteDocument(docId: number) {
      await api.deleteDocument(docId);
      if (this.selectedDoc?.id === docId) {
        this.selectedDoc = null;
        this.selectedDocChunks = [];
        this.selectedDocVersions = [];
        this.selectedDocRelated = [];
      }
      await this.fetchKnowledgeBases();
    },

    async cancelActiveImport() {
      if (!this.activeJob) return;
      this.activeJob = await api.cancelIngestionJob(this.activeJob.id);
    },

    async openDocument(docId: number) {
      const [doc, chunks, versions, related] = await Promise.all([
        api.getDocument(docId),
        api.listChunks(docId),
        api.listDocumentVersions(docId),
        api.getRelatedDocuments(docId),
      ]);
      this.selectedDoc = doc;
      this.selectedDocChunks = chunks;
      this.selectedDocVersions = versions;
      this.selectedDocRelated = related;
    },

    async runHealthCheck() {
      if (this.selectedKbId === null) return;
      this.healthReport = await api.healthCheckKnowledgeBase(this.selectedKbId);
    },

    async refreshSelectedDoc() {
      if (!this.selectedDoc) return null;
      const res = await api.refreshDocument(this.selectedDoc.id);
      await this.openDocument(this.selectedDoc.id);
      await this.fetchKnowledgeBases();
      return res;
    },

    async summarizeSelectedDoc() {
      if (!this.selectedDoc) return null;
      const note = await api.summarizeDocument(this.selectedDoc.id);
      await this.fetchNotes();
      return note;
    },

    async importPathOrText(payload: {
      filePath?: string;
      textTitle?: string;
      textContent?: string;
      webUrl?: string;
    }) {
      if (this.selectedKbId === null) {
        throw new Error("请先选择或创建一个知识库");
      }
      this.activeJob = null;
      const accepted = await api.importDocuments({
        knowledge_base_id: this.selectedKbId,
        files: payload.filePath ? [{ path: payload.filePath.trim(), mode: "reference" }] : [],
        texts:
          payload.textTitle && payload.textContent
            ? [{ title: payload.textTitle.trim(), content: payload.textContent.trim() }]
            : [],
        urls: payload.webUrl ? [{ url: payload.webUrl.trim() }] : [],
      });
      await this.pollJob(accepted.job_id);
    },

    async pollJob(jobId: number) {
      for (let i = 0; i < 600; i += 1) {
        const job = await api.getIngestionJob(jobId);
        this.activeJob = job;
        if (
          job.status === "completed" ||
          job.status === "failed" ||
          job.status === "partial" ||
          job.status === "cancelled"
        ) {
          const hasImported = job.items.some((it) => it.status === "completed");
          if (job.status !== "failed" && hasImported && this.selectedKbId !== null) {
            await this.reindexSelectedKb();
          } else {
            await this.fetchKnowledgeBases();
          }
          return;
        }
        await new Promise((r) => setTimeout(r, 500));
      }
    },

    async reindexSelectedKb() {
      if (this.selectedKbId === null) return;
      const kbId = this.selectedKbId;
      this.reindexing = true;
      try {
        await api.reindexKnowledgeBase(kbId);
        for (let i = 0; i < 120; i += 1) {
          await this.fetchKnowledgeBases();
          const kb = this.knowledgeBases.find((k) => k.id === kbId);
          if (!kb || kb.index_status === "indexed" || kb.index_status === "failed") {
            return;
          }
          await new Promise((r) => setTimeout(r, 300));
        }
      } finally {
        this.reindexing = false;
      }
    },

    async askQuestion(query: string) {
      const targetKbIds =
        this.qaKbIds.length > 0
          ? this.qaKbIds
          : this.selectedKbId !== null
            ? [this.selectedKbId]
            : [];
      if (targetKbIds.length === 0) {
        this.errorBanner = "请先在左侧选择至少一个知识库";
        return;
      }
      const turn: ChatTurn = {
        id: `${Date.now()}`,
        query,
        run: null,
        events: [],
        pending: true,
        streamingAnswer: "",
        streamStage: "正在连接知识库引擎...",
        error: null,
      };
      this.chatTurns.push(turn);
      const target = this.chatTurns[this.chatTurns.length - 1];
      const controller = new AbortController();
      this.activeAbortController = controller;
      try {
        const res = await api.streamRun(
          {
            query,
            knowledge_base_ids: targetKbIds,
            session_id: this.sessionId,
            mode: this.qaMode,
            document_ids: this.pinnedDocIds.length > 0 ? this.pinnedDocIds : null,
          },
          {
            onStage: (label) => {
              target.streamStage = label;
            },
            onToken: (delta) => {
              target.streamingAnswer = (target.streamingAnswer || "") + delta;
            },
          },
          controller.signal,
        );
        target.run = res;
        target.streamStage = "";
        this.sessionId = res.session_id;
        void this.fetchSessions();
        try {
          target.events = await api.getRunEvents(res.id);
        } catch {
          // 事件回放失败不阻塞主回答展示
        }
        if (res.citations.length > 0) {
          await this.inspectCitation(res.citations[0]);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          target.error = "已取消本次问答请求";
        } else {
          target.error = err instanceof Error ? err.message : "问答请求失败";
        }
      } finally {
        if (this.activeAbortController === controller) {
          this.activeAbortController = null;
        }
        target.pending = false;
      }
    },

    async fetchSessions() {
      try {
        this.sessions = await api.listSessions();
      } catch {
        // 历史会话加载失败不阻塞主流程
      }
    },

    async loadSession(sessionId: number) {
      const detail = await api.getSession(sessionId);
      this.isHomeView = false;
      this.sessionId = detail.id;
      if (detail.knowledge_base_ids.length > 0) {
        this.qaKbIds = [...detail.knowledge_base_ids];
        this.selectedKbId = detail.knowledge_base_ids[0];
      }
      this.chatTurns = detail.runs.map((run) => ({
        id: `run-${run.id}`,
        query: run.query,
        run,
        events: [],
        pending: false,
        streamingAnswer: run.answer || "",
        streamStage: "",
        error: run.error,
      }));
      this.selectedCitation = null;
      this.activeTab = "chat";
    },

    async deleteSession(sessionId: number) {
      await api.deleteSession(sessionId);
      if (this.sessionId === sessionId) {
        this.resetChat();
      }
      await this.fetchSessions();
    },

    cancelPendingQuestion() {
      this.activeAbortController?.abort();
    },

    async inspectCitation(brief: CitationBrief) {
      this.rightPanelOpen = true;
      this.citationLoading = true;
      try {
        const detail = await api.getCitation(brief.id);
        this.selectedCitation = detail;
        if (detail.document_id) {
          const pStart = Number(detail.locator?.page_start || 0) || null;
          this.readerHighlightChunkId = detail.chunk_id;
          this.readerTargetPage = pStart;
          this.readerData = await api.getDocumentReader(detail.document_id);
        }
      } catch (err) {
        this.errorBanner = err instanceof Error ? err.message : "加载引用原文失败";
      } finally {
        this.citationLoading = false;
      }
    },

    resetChat(showHome = false) {
      this.isHomeView = showHome;
      this.sessionId = null;
      this.chatTurns = [];
      this.selectedCitation = null;
    },

    async fetchSettings() {
      this.settings = await api.getSettings();
    },

    async saveSettings(payload: AppSettingsUpdate) {
      this.settings = await api.updateSettings(payload);
      return this.settings;
    },

    async clearSavedApiKey() {
      this.settings = await api.clearApiKey();
      return this.settings;
    },

    async fetchNotes(originType?: string | null, tag?: string | null) {
      this.notes = await api.listNotes(this.selectedKbId, originType, tag);
    },

    async createNote(payload: NoteCreate) {
      const note = await api.createNote({
        ...payload,
        knowledge_base_id: payload.knowledge_base_id ?? this.selectedKbId,
      });
      await this.fetchNotes();
      return note;
    },

    async saveTurnAsNote(turn: ChatTurn) {
      if (!turn.run?.answer) return null;
      return this.createNote({
        title: turn.query.slice(0, 60),
        content: turn.run.answer,
        knowledge_base_id: this.selectedKbId,
        run_id: turn.run.id,
        origin_type: turn.run.mode === "research" ? "agent_research" : "agent_summary",
        source_citation_ids: turn.run.citations.map((c) => c.id),
      });
    },

    async updateNote(noteId: number, payload: { title?: string; content?: string; tags?: string[] }) {
      const updated = await api.updateNote(noteId, payload);
      await this.fetchNotes(this.notesOriginFilter || null, null);
      return updated;
    },

    async deleteNote(noteId: number) {
      await api.deleteNote(noteId);
      await this.fetchNotes(this.notesOriginFilter || null, null);
    },

    async fetchMemories() {
      this.memories = await api.listMemories();
    },

    async addMemory(payload: { memory_type: MemoryType; key: string; content: string }) {
      await api.createMemory({ ...payload, knowledge_base_id: this.selectedKbId });
      await this.fetchMemories();
    },

    async toggleMemory(memoryId: number, enabled: boolean) {
      await api.toggleMemory(memoryId, enabled);
      await this.fetchMemories();
    },

    async deleteMemory(memoryId: number) {
      await api.deleteMemory(memoryId);
      await this.fetchMemories();
    },

    async fetchLearningPlans() {
      this.learningPlans = await api.listLearningPlans(this.selectedKbId);
    },

    async createLearningPlan(goal: string, level: "beginner" | "intermediate" | "advanced") {
      if (this.selectedKbId === null) return null;
      const plan = await api.createLearningPlan({
        knowledge_base_id: this.selectedKbId,
        goal,
        level,
      });
      await this.fetchLearningPlans();
      return plan;
    },

    async submitCardReview(cardId: number, correct: boolean, rating?: "again" | "hard" | "good" | "easy") {
      if (rating) {
        await api.reviewCardWithRating(cardId, rating);
      } else {
        await api.reviewCard(cardId, correct);
      }
      await this.fetchLearningPlans();
    },

    async buildKnowledgeGraph() {
      if (this.selectedKbId === null) return;
      this.knowledgeGraph = await api.buildGraph(this.selectedKbId);
    },

    async fetchKnowledgeGraph(query?: string) {
      if (this.selectedKbId === null) return;
      this.knowledgeGraph = await api.getGraph(this.selectedKbId, query);
    },

    async confirmGraphEdge(edgeId: number) {
      await api.confirmEdge(edgeId);
      await this.fetchKnowledgeGraph();
    },

    async fetchEvalRuns() {
      if (this.selectedKbId === null) return;
      this.evalRuns = await api.listEvalRuns(this.selectedKbId);
    },

    async runKbEvaluation(strategy: "hybrid" | "keyword" | "vector") {
      if (this.selectedKbId === null) return null;
      const run = await api.runEvaluation(this.selectedKbId, strategy);
      await this.fetchEvalRuns();
      return run;
    },
  },
});
