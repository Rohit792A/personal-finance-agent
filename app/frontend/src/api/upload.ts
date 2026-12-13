/** Document upload (PDF, Excel, receipt images) for AI extraction. */
import { apiClient } from './client';
import { API_ENDPOINTS, IMPORT_TIMEOUT_MS } from './config';

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

export interface PipelineStage {
  id: string;
  title: string;
  subtitle: string;
  module: string;
  status: 'pending' | 'running' | 'done' | 'skipped' | 'error';
  detail: string;
  metrics: Record<string, string | number | boolean>;
  duration_ms: number | null;
}

export interface PipelineRunSummary {
  pages_total?: number;
  pages_parsed?: number;
  pages_skipped?: number;
  rows_extracted?: number;
  balance_checks_passed?: number;
  balance_checks_total?: number;
  self_transfers?: number;
  learned_rules?: number;
  vector_auto?: number;
  vector_suggested?: number;
  rule_suggested?: number;
  ollama_suggested?: number;
  flagged_review?: number;
  added?: number;
  already_in_ledger?: number;
  pdf_chunks_indexed?: number;
  tx_vectors_synced?: number;
}

export interface PipelineRun {
  run_id: string;
  file_name: string;
  source: string;
  runtime: string;
  model: string;
  embed_model?: string | null;
  parser_mode: string;
  status: 'running' | 'completed' | 'failed';
  started_at: string;
  finished_at?: string | null;
  duration_ms: number;
  error?: string | null;
  summary: PipelineRunSummary;
  stages: PipelineStage[];
}

export interface PipelineRecentItem {
  run_id: string;
  file_name: string;
  source: string;
  parser_mode: string;
  status: string;
  started_at: string;
  duration_ms: number;
  rows_extracted: number;
  added: number;
}

export interface UploadResult {
  status: string;
  message: string;
  notifications: string[];
  pipeline?: PipelineRun | null;
}

/**
 * Uploads a document for AI extraction. `password` opens a password-protected PDF: the backend
 * uses it in memory only and never stores it (DEC-060).
 */
export async function uploadDocument(
  file: File | null | undefined,
  password = '',
  runId = '',
): Promise<UploadResult> {
  if (!file) throw new Error('Please select a file to upload.');

  const formData = new FormData();
  formData.append('file', file, file.name);
  if (password) formData.append('password', password);
  if (runId) formData.append('run_id', runId);

  // Multi-page PDFs can take minutes of AI processing (read a few pages per call, DEC-060).
  const data = await apiClient(API_ENDPOINTS.UPLOAD, { method: 'POST', body: formData, timeout: IMPORT_TIMEOUT_MS });
  const body = isRecord(data) ? data : {};
  const message = typeof body.message === 'string' && body.message ? body.message : `Processed ${file.name}`;
  const notifications = Array.isArray(body.notifications)
    ? body.notifications.map((item) => String(item))
    : [typeof body.message === 'string' && body.message ? body.message : `Successfully processed ${file.name}`];
  const pipeline = isRecord(body.pipeline) ? (body.pipeline as unknown as PipelineRun) : null;

  return {
    status: typeof body.status === 'string' && body.status ? body.status : 'success',
    message,
    notifications,
    pipeline,
  };
}

export async function fetchLatestPipelineRun(): Promise<{ run: PipelineRun | null; recent: PipelineRecentItem[] }> {
  const data = await apiClient(API_ENDPOINTS.PIPELINE_LATEST);
  const body = isRecord(data) ? data : {};
  return {
    run: isRecord(body.run) ? (body.run as unknown as PipelineRun) : null,
    recent: Array.isArray(body.recent) ? (body.recent as PipelineRecentItem[]) : [],
  };
}

export async function fetchPipelineRun(runId: string): Promise<PipelineRun | null> {
  if (!runId) return null;
  const data = await apiClient(API_ENDPOINTS.PIPELINE_RUN(runId));
  const body = isRecord(data) ? data : {};
  return isRecord(body.run) ? (body.run as unknown as PipelineRun) : null;
}
