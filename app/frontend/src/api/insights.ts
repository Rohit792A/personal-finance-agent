/** AI CFO advisor: one-shot insights and multi-turn chat (daily-limited in the demo: HTTP 429). */
import { apiClient } from './client';
import { AI_TIMEOUT_MS, API_ENDPOINTS } from './config';

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

export async function getAiInsights(): Promise<{ insights: string }> {
  const data = await apiClient(API_ENDPOINTS.INSIGHTS, { timeout: AI_TIMEOUT_MS });
  const insights = isRecord(data) && typeof data.insights === 'string' ? data.insights : '';
  return { insights: insights || 'No insights returned from AI Advisor.' };
}

export async function sendAdvisorChatMessage(
  message: string,
  history: { role: string; content: string }[] = [],
  month?: string,
): Promise<{ reply: string }> {
  const body: Record<string, unknown> = { message, history };
  if (month && month !== 'ALL') body.month = month;
  const data = await apiClient(API_ENDPOINTS.INSIGHTS_CHAT, {
    method: 'POST',
    body,
    timeout: AI_TIMEOUT_MS,
  });
  const reply = isRecord(data) && typeof data.reply === 'string' ? data.reply : '';
  return { reply: reply || 'No response returned from AI Advisor.' };
}

export interface RagDocumentSummary {
  filename: string;
  source_type: 'statement_pdf' | 'ledger';
  chunks: number;
  pages: number;
}

export interface RagStatus {
  enabled: boolean;
  local_runtime: boolean;
  embed_model: string;
  pgvector_installed: boolean;
  table_ready: boolean;
  total_chunks: number;
  statement_pdfs: number;
  ledger_months: number;
  transaction_vectors: number;
  verified_transaction_vectors: number;
  documents: RagDocumentSummary[];
  hint?: string;
}

export type RagSourceType = 'statement_pdf' | 'ledger' | 'transaction';

export interface RagSearchExcerpt {
  reference: string;
  filename: string;
  page: number;
  source_type: RagSourceType;
  label: string;
  content: string;
  distance?: number;
  similarity?: number;
}

export interface RagSearchResponse {
  enabled: boolean;
  model: string;
  count: number;
  results: RagSearchExcerpt[];
}

export interface RagIndexLedgerResponse {
  status: string;
  months_scanned: number;
  months_indexed: number;
  months_unchanged: number;
  chunks_indexed: number;
  transactions_scanned: number;
  transactions_indexed: number;
  transactions_unchanged: number;
  verified_transactions: number;
  model: string;
}

export interface RagVectorCategoryMatch {
  category: string;
  transaction_type: string;
  confidence: number;
  auto_approve: boolean;
  top_similarity: number;
  vote_share: number;
  support_count: number;
  examples: {
    transaction_id: number;
    date: string;
    category: string;
    transaction_type: string;
    similarity: number;
    redacted_text: string;
  }[];
}

export interface RagMatchCategoryResponse {
  matched: boolean;
  model: string;
  match: RagVectorCategoryMatch | null;
}

export async function getRagStatus(): Promise<RagStatus> {
  const data = await apiClient(API_ENDPOINTS.RAG_STATUS, { timeout: 30_000 });
  if (!isRecord(data)) {
    return {
      enabled: false,
      local_runtime: false,
      embed_model: 'all-minilm',
      pgvector_installed: false,
      table_ready: false,
      total_chunks: 0,
      statement_pdfs: 0,
      ledger_months: 0,
      transaction_vectors: 0,
      verified_transaction_vectors: 0,
      documents: [],
    };
  }
  const rawDocs = Array.isArray(data.documents) ? data.documents : [];
  const documents: RagDocumentSummary[] = rawDocs.filter(isRecord).map((doc) => ({
    filename: typeof doc.filename === 'string' ? doc.filename : 'Document',
    source_type: doc.source_type === 'ledger' ? 'ledger' : 'statement_pdf',
    chunks: typeof doc.chunks === 'number' ? doc.chunks : 0,
    pages: typeof doc.pages === 'number' ? doc.pages : 0,
  }));
  return {
    enabled: data.enabled === true,
    local_runtime: data.local_runtime === true,
    embed_model: typeof data.embed_model === 'string' ? data.embed_model : 'all-minilm',
    pgvector_installed: data.pgvector_installed === true,
    table_ready: data.table_ready === true,
    total_chunks: typeof data.total_chunks === 'number' ? data.total_chunks : 0,
    statement_pdfs: typeof data.statement_pdfs === 'number' ? data.statement_pdfs : 0,
    ledger_months: typeof data.ledger_months === 'number' ? data.ledger_months : 0,
    transaction_vectors: typeof data.transaction_vectors === 'number' ? data.transaction_vectors : 0,
    verified_transaction_vectors:
      typeof data.verified_transaction_vectors === 'number' ? data.verified_transaction_vectors : 0,
    documents,
    ...(typeof data.hint === 'string' ? { hint: data.hint } : {}),
  };
}

export async function searchRagStatements(
  query: string,
  limit = 5,
  sourceType?: RagSourceType,
): Promise<RagSearchResponse> {
  const body: Record<string, unknown> = { query, limit };
  if (sourceType) body.source_type = sourceType;
  const data = await apiClient(API_ENDPOINTS.RAG_SEARCH, {
    method: 'POST',
    body,
    timeout: AI_TIMEOUT_MS,
  });
  const rawResults = isRecord(data) && Array.isArray(data.results) ? data.results : [];
  const results: RagSearchExcerpt[] = rawResults.filter(isRecord).map((item, idx) => {
    const parsedSource: RagSourceType =
      item.source_type === 'transaction'
        ? 'transaction'
        : item.source_type === 'ledger'
          ? 'ledger'
          : 'statement_pdf';
    return {
      reference: typeof item.reference === 'string' ? item.reference : `S${String(idx + 1)}`,
      filename: typeof item.filename === 'string' ? item.filename : 'Statement',
      page: typeof item.page === 'number' ? item.page : 0,
      source_type: parsedSource,
      label: typeof item.label === 'string' ? item.label : 'Excerpt',
      content: typeof item.content === 'string' ? item.content : '',
      ...(typeof item.distance === 'number' ? { distance: item.distance } : {}),
      ...(typeof item.similarity === 'number' ? { similarity: item.similarity } : {}),
    };
  });
  return {
    enabled: isRecord(data) && data.enabled === true,
    model: isRecord(data) && typeof data.model === 'string' ? data.model : 'all-minilm',
    count: results.length,
    results,
  };
}

export async function indexRagLedger(month?: string): Promise<RagIndexLedgerResponse> {
  const body: Record<string, unknown> = month && month !== 'ALL' ? { month } : {};
  const data = await apiClient(API_ENDPOINTS.RAG_INDEX_LEDGER, {
    method: 'POST',
    body,
    timeout: AI_TIMEOUT_MS,
  });
  return {
    status: isRecord(data) && typeof data.status === 'string' ? data.status : 'success',
    months_scanned: isRecord(data) && typeof data.months_scanned === 'number' ? data.months_scanned : 0,
    months_indexed: isRecord(data) && typeof data.months_indexed === 'number' ? data.months_indexed : 0,
    months_unchanged: isRecord(data) && typeof data.months_unchanged === 'number' ? data.months_unchanged : 0,
    chunks_indexed: isRecord(data) && typeof data.chunks_indexed === 'number' ? data.chunks_indexed : 0,
    transactions_scanned:
      isRecord(data) && typeof data.transactions_scanned === 'number' ? data.transactions_scanned : 0,
    transactions_indexed:
      isRecord(data) && typeof data.transactions_indexed === 'number' ? data.transactions_indexed : 0,
    transactions_unchanged:
      isRecord(data) && typeof data.transactions_unchanged === 'number' ? data.transactions_unchanged : 0,
    verified_transactions:
      isRecord(data) && typeof data.verified_transactions === 'number' ? data.verified_transactions : 0,
    model: isRecord(data) && typeof data.model === 'string' ? data.model : 'all-minilm',
  };
}

export async function matchRagCategory(
  description: string,
  transactionType = 'EXPENSE',
): Promise<RagMatchCategoryResponse> {
  const data = await apiClient(API_ENDPOINTS.RAG_MATCH_CATEGORY, {
    method: 'POST',
    body: { description, transaction_type: transactionType },
    timeout: 30_000,
  });
  const rawMatch = isRecord(data) && isRecord(data.match) ? data.match : null;
  return {
    matched: isRecord(data) && data.matched === true && rawMatch !== null,
    model: isRecord(data) && typeof data.model === 'string' ? data.model : 'all-minilm',
    match: rawMatch
      ? {
          category: typeof rawMatch.category === 'string' ? rawMatch.category : 'Other',
          transaction_type: typeof rawMatch.transaction_type === 'string' ? rawMatch.transaction_type : 'EXPENSE',
          confidence: typeof rawMatch.confidence === 'number' ? rawMatch.confidence : 0,
          auto_approve: rawMatch.auto_approve === true,
          top_similarity: typeof rawMatch.top_similarity === 'number' ? rawMatch.top_similarity : 0,
          vote_share: typeof rawMatch.vote_share === 'number' ? rawMatch.vote_share : 0,
          support_count: typeof rawMatch.support_count === 'number' ? rawMatch.support_count : 0,
          examples: Array.isArray(rawMatch.examples)
            ? rawMatch.examples.filter(isRecord).map((ex) => ({
                transaction_id: typeof ex.transaction_id === 'number' ? ex.transaction_id : 0,
                date: typeof ex.date === 'string' ? ex.date : '',
                category: typeof ex.category === 'string' ? ex.category : 'Other',
                transaction_type: typeof ex.transaction_type === 'string' ? ex.transaction_type : 'EXPENSE',
                similarity: typeof ex.similarity === 'number' ? ex.similarity : 0,
                redacted_text: typeof ex.redacted_text === 'string' ? ex.redacted_text : '',
              }))
            : [],
        }
      : null,
  };
}
