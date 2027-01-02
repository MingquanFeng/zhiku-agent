/** 后端 API 类型定义（M-18/M-19）。 */

export interface Health {
  status: string;
}

export interface KnowledgeBase {
  id: number;
  name: string;
  description: string | null;
  icon: string | null;
  storage_path: string | null;
  index_status: string;
  embedding_model_config?: Record<string, unknown> | null;
  retrieval_config?: Record<string, unknown> | null;
  rules?: string | null;
  is_archived: boolean;
  document_count: number;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeBaseCreate {
  name: string;
  description?: string | null;
  rules?: string | null;
  retrieval_config?: Record<string, unknown> | null;
}

export interface KnowledgeBaseUpdate {
  name?: string;
  description?: string | null;
  rules?: string | null;
  embedding_model_config?: Record<string, unknown> | null;
  retrieval_config?: Record<string, unknown> | null;
  is_archived?: boolean;
}

export interface DocumentItem {
  id: number;
  knowledge_base_id: number;
  title: string;
  file_name: string | null;
  file_type: string | null;
  language: string | null;
  current_version_id: number | null;
  tags?: string[];
  created_at: string;
  updated_at: string;
}

export interface DocumentDetail extends DocumentItem {
  parse_status: string | null;
  parse_warnings: string[] | null;
  parser_name: string | null;
  parser_version: string | null;
}

export interface ChunkItem {
  id: number;
  document_id: number;
  chunk_index: number;
  content: string;
  title_path: string[] | null;
  page_start: number | null;
  page_end: number | null;
  token_count: number | null;
}

export interface ImportRequest {
  knowledge_base_id: number;
  files?: Array<{ path: string; mode: "reference" | "managed" }>;
  texts?: Array<{ title: string; content: string }>;
  urls?: Array<{ url: string }>;
}

export interface ImportAccepted {
  job_id: number;
  item_count: number;
}

export interface IngestionJobItem {
  id: number;
  source_type: string;
  source_uri: string;
  file_name: string | null;
  status: string;
  error: string | null;
  document_id: number | null;
}

export interface IngestionJob {
  id: number;
  knowledge_base_id: number;
  status: string;
  error: string | null;
  items: IngestionJobItem[];
}

export interface CitationBrief {
  id: number;
  citation_index: number;
  chunk_id: number | null;
  document_id: number | null;
  document_version_id: number | null;
  quote: string;
  locator: Record<string, unknown>;
}

export interface RunResult {
  id: number;
  session_id: number;
  knowledge_base_ids: number[];
  query: string;
  mode: string;
  status: string;
  max_steps: number;
  steps_used: number;
  answer: string | null;
  error: string | null;
  citations: CitationBrief[];
}

export interface RunEvent {
  event_id: string;
  event_type: string;
  sequence: number;
  timestamp: string;
  payload: Record<string, unknown>;
}

export interface AppSettings {
  llm_provider: "local" | "openai";
  llm_base_url: string;
  llm_model: string;
  llm_timeout_seconds: number;
  agent_max_steps: number;
  context_token_budget: number;
  data_dir: string;
  has_api_key: boolean;
  embedding_provider?: "hash" | "openai" | "ollama";
  embedding_base_url?: string;
  embedding_model?: string;
  reranker_provider?: "lexical" | "api";
  reranker_base_url?: string;
  reranker_model?: string;
}

export type AppSettingsUpdate = Partial<
  Omit<AppSettings, "data_dir" | "has_api_key">
> & {
  llm_api_key?: string;
};

export type NoteOriginType = "user_note" | "agent_summary" | "agent_research";

export interface NoteItem {
  id: number;
  knowledge_base_id: number | null;
  run_id: number | null;
  title: string;
  content: string;
  origin_type: NoteOriginType;
  tags: string[];
  source_citation_ids: number[];
  created_at: string;
  updated_at: string;
}

export interface NoteCreate {
  title: string;
  content: string;
  knowledge_base_id?: number | null;
  run_id?: number | null;
  origin_type?: NoteOriginType;
  tags?: string[];
  source_citation_ids?: number[];
}

export interface HealthIssue {
  code: string;
  severity: string;
  message: string;
  document_id?: number;
  chunk_id?: number;
}

export interface KbHealthReport {
  knowledge_base_id: number;
  index_status: string;
  document_count: number;
  chunk_count: number;
  healthy: boolean;
  issues: HealthIssue[];
}

export interface DocumentVersionItem {
  id: number;
  document_id: number;
  version: number;
  parser_name: string | null;
  parse_status: string;
  is_current: boolean;
  created_at: string;
}

export interface RelatedDocumentItem {
  document_id: number;
  title: string;
  file_type: string | null;
  score: number;
}

export type MemoryType = "user" | "learning" | "research" | "kb" | "task";

export interface MemoryItem {
  id: number;
  memory_type: MemoryType;
  knowledge_base_id: number | null;
  key: string;
  content: string;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface LearningItem {
  id: number;
  plan_id: number;
  title: string;
  summary: string;
  source_chunk_id: number | null;
  status: string;
  mastery_score: number;
}

export interface ReviewCard {
  id: number;
  knowledge_base_id: number;
  plan_id: number;
  learning_item_id: number | null;
  question: string;
  answer: string;
  source_chunk_id: number | null;
  review_count: number;
  correct_count: number;
  last_reviewed_at: string | null;
  next_review_at: string;
}

export interface LearningPlan {
  id: number;
  knowledge_base_id: number;
  goal: string;
  level: string;
  status: string;
  created_at: string;
  items: LearningItem[];
  cards: ReviewCard[];
}

export interface GraphNode {
  id: number;
  name: string;
  node_type: string;
  source_document_id: number | null;
}

export interface GraphEdge {
  id: number;
  source_node_id: number;
  target_node_id: number;
  relation_type: string;
  status: "suggested" | "confirmed";
}

export interface KnowledgeGraphData {
  knowledge_base_id: number;
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface SyncFoldersOut {
  knowledge_base_id: number;
  folders: string[];
}

export interface SyncResultOut {
  knowledge_base_id: number;
  job_id: number | null;
  scanned_files: number;
  new_or_changed: number;
  skipped_unchanged: number;
}

export interface BackupItemOut {
  filename: string;
  size_bytes: number;
  created_at: string;
}

export interface RestoreResultOut {
  restored_from: string;
  pre_restore_backup: string;
}

export interface ReaderDocumentData {
  document_id: number;
  title: string;
  file_name: string | null;
  file_type: string | null;
  source_uri: string | null;
  local_path: string | null;
  has_raw_pdf: boolean;
  chunks: Array<{
    id: number;
    chunk_index: number;
    title_path: string[];
    page_start: number | null;
    page_end: number | null;
    source_offset: Record<string, unknown>;
    content: string;
  }>;
}

export interface VersionDiffOut {
  document_id: number;
  from_version: number;
  to_version: number;
  added_lines: number;
  removed_lines: number;
  diff: string;
}

export interface NoteVersionItem {
  version: number;
  title: string;
  content: string;
  tags: string[];
  saved_at: string;
}

export interface NoteBacklinksOut {
  note_id: number;
  wikilinks: string[];
  outgoing_notes: Array<{ id: number; title: string }>;
  outgoing_documents: Array<{ id: number; title: string; file_type: string | null }>;
  backlinks: Array<{ id: number; title: string; origin_type: string }>;
}

export interface AiAssistOut {
  mode: string;
  content: string;
  dialogue: Array<{ speaker: "A" | "B"; name: string; text: string }>;
  saved_note_id: number | null;
}

export interface CardEvaluationOut {
  card_id: number;
  score: number;
  verdict: "correct" | "partial" | "incorrect";
  feedback: string;
  suggested_rating: "again" | "hard" | "good" | "easy";
}

export interface EvalRunItem {
  id: number;
  knowledge_base_id: number;
  strategy: string;
  model_name: string;
  chunk_strategy: string;
  total_cases: number;
  passed_cases: number;
  hit_rate_at_5: number;
  mrr: number;
  citation_validity: number;
  abstention_accuracy: number;
  avg_latency_ms: number;
  created_at: string;
}

export interface CitationDetail {
  id: number;
  run_id: number;
  citation_index: number;
  available: boolean;
  unavailable_reason: string | null;
  knowledge_base_id: number | null;
  knowledge_base_name: string | null;
  document_id: number | null;
  document_name: string | null;
  document_version_id: number | null;
  version_number: number | null;
  chunk_id: number | null;
  title_path: string[] | null;
  quote: string;
  full_content: string | null;
  source_uri: string | null;
  locator: Record<string, unknown>;
}

export interface SessionBrief {
  id: number;
  title: string;
  knowledge_base_ids: number[];
  turn_count: number;
  created_at: string;
  updated_at: string;
}

export interface SessionDetail extends SessionBrief {
  runs: RunResult[];
}
