/** 后端 REST API 客户端（M-19）。UI 不直接访问向量数据库，一律经由本层。 */

import { useAppStore } from "../stores/app";
import type {
  AiAssistOut,
  AppSettings,
  AppSettingsUpdate,
  BackupItemOut,
  CardEvaluationOut,
  ChunkItem,
  CitationDetail,
  DocumentDetail,
  DocumentItem,
  DocumentVersionItem,
  EvalRunItem,
  Health,
  ImportAccepted,
  ImportRequest,
  IngestionJob,
  KbHealthReport,
  KnowledgeBase,
  KnowledgeBaseCreate,
  KnowledgeBaseUpdate,
  KnowledgeGraphData,
  LearningPlan,
  MemoryItem,
  MemoryType,
  NoteBacklinksOut,
  NoteCreate,
  NoteItem,
  NoteVersionItem,
  ReaderDocumentData,
  RelatedDocumentItem,
  RestoreResultOut,
  ReviewCard,
  RunEvent,
  RunResult,
  SessionBrief,
  SessionDetail,
  SyncFoldersOut,
  SyncResultOut,
  VersionDiffOut,
} from "../types/api";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const app = useAppStore();
  const resp = await fetch(`${app.backendBase}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });
  if (!resp.ok) {
    let detail = `${resp.status} ${resp.statusText}`;
    try {
      const body = (await resp.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // 忽略非 JSON 错误体
    }
    throw new Error(detail);
  }
  if (resp.status === 204) return undefined as T;
  return resp.json() as Promise<T>;
}

export const api = {
  getHealth: () => request<Health>("/api/v1/health"),

  listKnowledgeBases: () => request<KnowledgeBase[]>("/api/v1/knowledge-bases"),
  createKnowledgeBase: (payload: KnowledgeBaseCreate) =>
    request<KnowledgeBase>("/api/v1/knowledge-bases", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateKnowledgeBase: (kbId: number, payload: KnowledgeBaseUpdate) =>
    request<KnowledgeBase>(`/api/v1/knowledge-bases/${kbId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteKnowledgeBase: (kbId: number) =>
    request<void>(`/api/v1/knowledge-bases/${kbId}`, {
      method: "DELETE",
    }),
  reindexKnowledgeBase: (kbId: number) =>
    request<{ index_version_id: number }>(`/api/v1/knowledge-bases/${kbId}/reindex`, {
      method: "POST",
    }),
  healthCheckKnowledgeBase: (kbId: number) =>
    request<KbHealthReport>(`/api/v1/knowledge-bases/${kbId}/health-check`),

  listDocuments: (kbId: number, q?: string) => {
    const params = new URLSearchParams({ knowledge_base_id: String(kbId) });
    if (q && q.trim()) params.set("q", q.trim());
    return request<DocumentItem[]>(`/api/v1/documents?${params.toString()}`);
  },
  deleteDocument: (docId: number) =>
    request<void>(`/api/v1/documents/${docId}`, { method: "DELETE" }),
  getDocument: (docId: number) => request<DocumentDetail>(`/api/v1/documents/${docId}`),
  listChunks: (docId: number) => request<ChunkItem[]>(`/api/v1/documents/${docId}/chunks`),
  listDocumentVersions: (docId: number) =>
    request<DocumentVersionItem[]>(`/api/v1/documents/${docId}/versions`),
  refreshDocument: (docId: number) =>
    request<{ changed: boolean; reason: string; version: number }>(
      `/api/v1/documents/${docId}/refresh`,
      { method: "POST" },
    ),
  getRelatedDocuments: (docId: number) =>
    request<RelatedDocumentItem[]>(`/api/v1/documents/${docId}/related`),
  summarizeDocument: (docId: number) =>
    request<NoteItem>(`/api/v1/documents/${docId}/summarize`, { method: "POST" }),

  importDocuments: (payload: ImportRequest) =>
    request<ImportAccepted>("/api/v1/documents/import", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getIngestionJob: (jobId: number) => request<IngestionJob>(`/api/v1/ingestion-jobs/${jobId}`),
  cancelIngestionJob: (jobId: number) =>
    request<IngestionJob>(`/api/v1/ingestion-jobs/${jobId}/cancel`, { method: "POST" }),

  createRun: (
    payload: {
      query: string;
      knowledge_base_ids: number[];
      session_id?: number | null;
      mode?: "qa" | "research";
    },
    signal?: AbortSignal,
  ) =>
    request<RunResult>("/api/v1/runs", {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    }),
  getRunEvents: async (runId: number): Promise<RunEvent[]> => {
    const app = useAppStore();
    const resp = await fetch(`${app.backendBase}/api/v1/runs/${runId}/events`);
    if (!resp.ok) {
      throw new Error(`events fetch failed: ${resp.status}`);
    }
    const text = await resp.text();
    const events: RunEvent[] = [];
    for (const line of text.split("\n")) {
      if (line.startsWith("data: ")) {
        events.push(JSON.parse(line.slice(6)) as RunEvent);
      }
    }
    return events;
  },
  cancelRun: (runId: number) =>
    request<RunResult>(`/api/v1/runs/${runId}/cancel`, { method: "POST" }),

  streamRun: async (
    payload: {
      query: string;
      knowledge_base_ids: number[];
      session_id?: number | null;
      mode?: "qa" | "research";
      document_ids?: number[] | null;
    },
    callbacks: {
      onStage?: (label: string) => void;
      onToken?: (delta: string) => void;
      onDone?: (res: RunResult) => void;
    },
    signal?: AbortSignal,
  ): Promise<RunResult> => {
    const app = useAppStore();
    const resp = await fetch(`${app.backendBase}/api/v1/runs/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal,
    });
    if (!resp.ok || !resp.body) {
      throw new Error(`流式问答失败: ${resp.status} ${resp.statusText}`);
    }
    const reader = resp.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";
    let currentEvent = "";
    let finalResult: RunResult | null = null;

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";
      for (const rawLine of lines) {
        const line = rawLine.trimEnd();
        if (line.startsWith("event: ")) {
          currentEvent = line.slice(7).trim();
        } else if (line.startsWith("data: ")) {
          const data = JSON.parse(line.slice(6));
          if (currentEvent === "stage" && data.label) {
            callbacks.onStage?.(String(data.label));
          } else if (currentEvent === "token" && data.delta) {
            callbacks.onToken?.(String(data.delta));
          } else if (currentEvent === "done") {
            finalResult = data as RunResult;
            callbacks.onDone?.(finalResult);
          } else if (currentEvent === "error") {
            throw new Error(data.detail || "问答流式执行失败");
          }
        }
      }
    }
    if (!finalResult) {
      throw new Error("流式响应意外中断，未返回完整结果");
    }
    return finalResult;
  },

  listSessions: (kbId?: number | null) => {
    const qs = kbId != null ? `?knowledge_base_id=${kbId}` : "";
    return request<SessionBrief[]>(`/api/v1/sessions${qs}`);
  },
  getSession: (sessionId: number) => request<SessionDetail>(`/api/v1/sessions/${sessionId}`),
  deleteSession: (sessionId: number) =>
    request<void>(`/api/v1/sessions/${sessionId}`, { method: "DELETE" }),

  getCitation: (citationId: number) =>
    request<CitationDetail>(`/api/v1/citations/${citationId}`),

  getSettings: () => request<AppSettings>("/api/v1/settings"),
  updateSettings: (payload: AppSettingsUpdate) =>
    request<AppSettings>("/api/v1/settings", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  clearApiKey: () =>
    request<AppSettings>("/api/v1/settings/api-key", { method: "DELETE" }),

  listNotes: (kbId?: number | null, originType?: string | null, tag?: string | null) => {
    const params = new URLSearchParams();
    if (kbId != null) params.set("knowledge_base_id", String(kbId));
    if (originType) params.set("origin_type", originType);
    if (tag) params.set("tag", tag);
    const qs = params.toString();
    return request<NoteItem[]>(qs ? `/api/v1/notes?${qs}` : "/api/v1/notes");
  },
  createNote: (payload: NoteCreate) =>
    request<NoteItem>("/api/v1/notes", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateNote: (noteId: number, payload: { title?: string; content?: string; tags?: string[] }) =>
    request<NoteItem>(`/api/v1/notes/${noteId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteNote: (noteId: number) =>
    request<void>(`/api/v1/notes/${noteId}`, { method: "DELETE" }),

  listMemories: () => request<MemoryItem[]>("/api/v1/memories"),
  createMemory: (payload: {
    memory_type: MemoryType;
    key: string;
    content: string;
    knowledge_base_id?: number | null;
  }) =>
    request<MemoryItem>("/api/v1/memories", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  toggleMemory: (memoryId: number, enabled: boolean) =>
    request<MemoryItem>(`/api/v1/memories/${memoryId}`, {
      method: "PATCH",
      body: JSON.stringify({ enabled }),
    }),
  deleteMemory: (memoryId: number) =>
    request<void>(`/api/v1/memories/${memoryId}`, { method: "DELETE" }),

  listLearningPlans: (kbId?: number | null) =>
    request<LearningPlan[]>(
      kbId != null ? `/api/v1/learning/plans?knowledge_base_id=${kbId}` : "/api/v1/learning/plans",
    ),
  createLearningPlan: (payload: {
    knowledge_base_id: number;
    goal: string;
    level: "beginner" | "intermediate" | "advanced";
  }) =>
    request<LearningPlan>("/api/v1/learning/plans", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  reviewCard: (cardId: number, correct: boolean) =>
    request<ReviewCard>(`/api/v1/learning/cards/${cardId}/review`, {
      method: "POST",
      body: JSON.stringify({ correct }),
    }),

  getGraph: (kbId: number, query?: string) => {
    const params = new URLSearchParams({ knowledge_base_id: String(kbId) });
    if (query) params.set("query", query);
    return request<KnowledgeGraphData>(`/api/v1/graph?${params.toString()}`);
  },
  buildGraph: (kbId: number) =>
    request<KnowledgeGraphData>("/api/v1/graph/build", {
      method: "POST",
      body: JSON.stringify({ knowledge_base_id: kbId }),
    }),
  confirmEdge: (edgeId: number) =>
    request<{ id: number; status: string }>(`/api/v1/graph/edges/${edgeId}`, {
      method: "PATCH",
      body: JSON.stringify({ status: "confirmed" }),
    }),

  runEvaluation: (kbId: number, strategy: "hybrid" | "keyword" | "vector") =>
    request<EvalRunItem>("/api/v1/evaluations/run", {
      method: "POST",
      body: JSON.stringify({ knowledge_base_id: kbId, strategy }),
    }),
  listEvalRuns: (kbId: number) =>
    request<EvalRunItem[]>(`/api/v1/evaluations/runs?knowledge_base_id=${kbId}`),

  getSyncFolders: (kbId: number) =>
    request<SyncFoldersOut>(`/api/v1/knowledge-bases/${kbId}/sync-folders`),
  updateSyncFolders: (kbId: number, folders: string[]) =>
    request<SyncFoldersOut>(`/api/v1/knowledge-bases/${kbId}/sync-folders`, {
      method: "PUT",
      body: JSON.stringify({ folders }),
    }),
  syncKbFolders: (kbId: number) =>
    request<SyncResultOut>(`/api/v1/knowledge-bases/${kbId}/sync`, {
      method: "POST",
    }),

  listBackups: () => request<BackupItemOut[]>("/api/v1/settings/backups"),
  createBackup: () =>
    request<BackupItemOut>("/api/v1/settings/backups", { method: "POST" }),
  restoreBackup: (filename: string) =>
    request<RestoreResultOut>("/api/v1/settings/backups/restore", {
      method: "POST",
      body: JSON.stringify({ filename }),
    }),
  testEmbedding: () =>
    request<{ ok: boolean; model: string; dim: number; latency_ms: number }>(
      "/api/v1/settings/test-embedding",
      { method: "POST" },
    ),

  setDocumentTags: (docId: number, tags: string[]) =>
    request<{ document_id: number; tags: string[] }>(`/api/v1/documents/${docId}/tags`, {
      method: "PUT",
      body: JSON.stringify({ tags }),
    }),
  getDocumentReader: (docId: number) =>
    request<ReaderDocumentData>(`/api/v1/documents/${docId}/reader`),
  getDocumentVersionsDiff: (docId: number, fromVersion: number, toVersion: number) =>
    request<VersionDiffOut>(
      `/api/v1/documents/${docId}/versions/diff?from_version=${fromVersion}&to_version=${toVersion}`,
    ),
  rollbackDocumentVersion: (docId: number, versionId: number) =>
    request<{ document_id: number; current_version_id: number; version: number }>(
      `/api/v1/documents/${docId}/versions/${versionId}/rollback`,
      { method: "POST" },
    ),

  listNoteVersions: (noteId: number) =>
    request<NoteVersionItem[]>(`/api/v1/notes/${noteId}/versions`),
  rollbackNoteVersion: (noteId: number, versionNum: number) =>
    request<NoteItem>(`/api/v1/notes/${noteId}/versions/${versionNum}/rollback`, {
      method: "POST",
    }),
  getNoteBacklinks: (noteId: number) =>
    request<NoteBacklinksOut>(`/api/v1/notes/${noteId}/backlinks`),
  aiWritingAssist: (payload: {
    knowledge_base_id: number;
    mode: "continue" | "outline" | "polish" | "briefing" | "faq" | "mindmap" | "podcast";
    instruction?: string;
    draft_content?: string;
    save_as_note?: boolean;
  }) =>
    request<AiAssistOut>("/api/v1/notes/ai-assist", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  reviewCardWithRating: (cardId: number, rating: "again" | "hard" | "good" | "easy") =>
    request<ReviewCard>(`/api/v1/learning/cards/${cardId}/review`, {
      method: "POST",
      body: JSON.stringify({ correct: rating !== "again", rating }),
    }),
  evaluateCardAnswer: (cardId: number, userAnswer: string) =>
    request<CardEvaluationOut>(`/api/v1/learning/cards/${cardId}/evaluate`, {
      method: "POST",
      body: JSON.stringify({ user_answer: userAnswer }),
    }),

  extractMemories: (kbId?: number | null, sessionId?: number | null) =>
    request<MemoryItem[]>("/api/v1/memories/extract", {
      method: "POST",
      body: JSON.stringify({ knowledge_base_id: kbId ?? null, session_id: sessionId ?? null }),
    }),
};
