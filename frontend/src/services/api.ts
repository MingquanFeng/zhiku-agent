/** 后端 REST API 客户端（M-19）。UI 不直接访问向量数据库，一律经由本层。 */

import { useAppStore } from "../stores/app";
import type {
  AppSettings,
  AppSettingsUpdate,
  ChunkItem,
  CitationDetail,
  DocumentDetail,
  DocumentItem,
  Health,
  ImportAccepted,
  ImportRequest,
  IngestionJob,
  KnowledgeBase,
  KnowledgeBaseCreate,
  NoteCreate,
  NoteItem,
  RunEvent,
  RunResult,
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
  reindexKnowledgeBase: (kbId: number) =>
    request<{ index_version_id: number }>(`/api/v1/knowledge-bases/${kbId}/reindex`, {
      method: "POST",
    }),

  listDocuments: (kbId: number) =>
    request<DocumentItem[]>(`/api/v1/documents?knowledge_base_id=${kbId}`),
  getDocument: (docId: number) => request<DocumentDetail>(`/api/v1/documents/${docId}`),
  listChunks: (docId: number) => request<ChunkItem[]>(`/api/v1/documents/${docId}/chunks`),

  importDocuments: (payload: ImportRequest) =>
    request<ImportAccepted>("/api/v1/documents/import", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getIngestionJob: (jobId: number) => request<IngestionJob>(`/api/v1/ingestion-jobs/${jobId}`),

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

  getCitation: (citationId: number) =>
    request<CitationDetail>(`/api/v1/citations/${citationId}`),

  getSettings: () => request<AppSettings>("/api/v1/settings"),
  updateSettings: (payload: AppSettingsUpdate) =>
    request<AppSettings>("/api/v1/settings", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  listNotes: (kbId?: number | null) =>
    request<NoteItem[]>(
      kbId != null ? `/api/v1/notes?knowledge_base_id=${kbId}` : "/api/v1/notes",
    ),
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
};
