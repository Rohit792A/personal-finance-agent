/**
 * Real-Time Logical Ingestion Pipeline View (DEC-082)
 *
 * Renders the 7-stage logical dataflow of statement extraction & RAG categorization
 * in real time during Upload and Bank Sync ("Unlock & Sync" / "Retry import"), polling
 * `GET /pipeline/runs/{run_id}` every 300 ms while active and retaining the last run.
 */

import { fetchLatestPipelineRun, fetchPipelineRun } from '../api/index.ts';

const BLUEPRINT_STAGES = [
  {
    id: 'unlock_scan',
    title: 'PDF Unlock & Page Scan',
    subtitle: 'Decrypts password-protected PDFs and filters cover/disclaimer pages',
    module: 'app/statement_agent.py · app/local_documents.py',
    status: 'pending',
    detail: 'Waiting for statement import...',
    metrics: {},
    duration_ms: null,
  },
  {
    id: 'table_parse',
    title: 'Structured Table Parser & Balance Check',
    subtitle: 'Columnar extraction + running-balance math (or compact 4→2→1 Ollama fallback)',
    module: 'app/local_statement_parser.py · app/statement_agent.py',
    status: 'pending',
    detail: 'Verifies Withdrawal/Deposit columns and prev_bal ± amt == curr_bal',
    metrics: {},
    duration_ms: null,
  },
  {
    id: 'guardrails',
    title: 'Model Armor & Financial DLP',
    subtitle: 'Prompt-injection screening and sensitive PII redaction on narrations',
    module: 'app/security/model_armor.py · app/security/dlp.py',
    status: 'pending',
    detail: 'Screens every narration before classification or storage',
    metrics: {},
    duration_ms: null,
  },
  {
    id: 'bank_and_learned_rules',
    title: 'Bank Sweeps, Interest & Learned Rules',
    subtitle: 'Matches owner_profile self-transfers, interest credits, and Supabase learned rules',
    module: 'app/owner_profile.py · app/database.py',
    status: 'pending',
    detail: 'Auto-resolves sweeps, Int.Pd: credits, and exact learned rules (99%)',
    metrics: {},
    duration_ms: null,
  },
  {
    id: 'vector_rag_knn',
    title: 'Vector RAG k-NN Categorization',
    subtitle: 'Embeds descriptions via all-minilm and votes over verified pgvector history',
    module: 'app/statement_rag.py → pfa_private.transaction_embeddings',
    status: 'pending',
    detail: 'Strong consensus auto-categorizes (85–97%); medium pre-fills review',
    metrics: {},
    duration_ms: null,
  },
  {
    id: 'rules_and_rag_ollama',
    title: 'Merchant Regex + RAG-Guided Local Ollama',
    subtitle: 'Pre-fills leftover new merchants using rules & RAG few-shot examples (review ON)',
    module: 'app/statement_rag.py → local Ollama',
    status: 'pending',
    detail: 'Direction-aware regex + 6-row RAG-few-shot Ollama batches (non-fatal)',
    metrics: {},
    duration_ms: null,
  },
  {
    id: 'ledger_and_rag_sync',
    title: 'Ledger Dedupe Save & Vector RAG Sync',
    subtitle: 'Saves batch, reconciles vs Gmail alerts, indexes PDF chunks & transaction vectors',
    module: 'app/database.py · app/statement_rag.py',
    status: 'pending',
    detail: 'Deduplicates via UTR/amount/date and updates pgvector indices',
    metrics: {},
    duration_ms: null,
  },
];

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function formatDuration(ms) {
  if (ms === null || ms === undefined || Number.isNaN(Number(ms))) return '';
  const n = Math.max(0, Number(ms));
  if (n < 1000) return `${Math.round(n)} ms`;
  return `${(n / 1000).toFixed(2)} s`;
}

function generateRunId() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `run_${crypto.randomUUID().replace(/-/g, '').slice(0, 12)}`;
  }
  return `run_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
}

function parserBadge(mode) {
  switch (mode) {
    case 'deterministic':
      return '<span class="px-2 py-0.5 rounded-full text-[11px] font-medium bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">Deterministic Table + Balance Verified</span>';
    case 'hybrid_fallback':
      return '<span class="px-2 py-0.5 rounded-full text-[11px] font-medium bg-amber-500/15 text-amber-300 border border-amber-500/30">Hybrid (Deterministic + Compact Ollama)</span>';
    case 'ollama_fallback':
      return '<span class="px-2 py-0.5 rounded-full text-[11px] font-medium bg-amber-500/15 text-amber-300 border border-amber-500/30">Compact Ollama Fallback (4→2→1)</span>';
    case 'cloud_multimodal':
      return '<span class="px-2 py-0.5 rounded-full text-[11px] font-medium bg-sky-500/15 text-sky-300 border border-sky-500/30">Vertex AI Multimodal</span>';
    case 'document_importer':
      return '<span class="px-2 py-0.5 rounded-full text-[11px] font-medium bg-indigo-500/15 text-indigo-300 border border-indigo-500/30">Document Importer</span>';
    default:
      return '<span class="px-2 py-0.5 rounded-full text-[11px] font-medium bg-slate-800 text-slate-300 border border-slate-700">Ready · Decoupled Parse + RAG</span>';
  }
}

function statusPill(status) {
  if (status === 'running') {
    return `
      <span class="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-indigo-500/20 text-indigo-200 border border-indigo-400/40">
        <span class="w-2 h-2 rounded-full bg-indigo-400 animate-ping"></span>
        LIVE · RUNNING
      </span>
    `;
  }
  if (status === 'completed') {
    return `
      <span class="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
        <span class="w-2 h-2 rounded-full bg-emerald-400"></span>
        COMPLETED
      </span>
    `;
  }
  if (status === 'failed') {
    return `
      <span class="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-rose-500/15 text-rose-300 border border-rose-500/30">
        <span class="w-2 h-2 rounded-full bg-rose-400"></span>
        FAILED
      </span>
    `;
  }
  return `
    <span class="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-slate-800 text-slate-400 border border-slate-700">
      <span class="w-2 h-2 rounded-full bg-slate-500"></span>
      STANDBY BLUEPRINT
    </span>
  `;
}

function stageNodeStyle(status) {
  switch (status) {
    case 'running':
      return {
        card: 'bg-indigo-950/50 border-indigo-400/60 shadow-lg shadow-indigo-950/50',
        dot: 'bg-indigo-500/25 border-indigo-400 text-indigo-300 ring-4 ring-indigo-500/15',
        icon: '<svg class="w-3.5 h-3.5 animate-spin" fill="none" viewBox="0 0 24 24"><circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle><path class="opacity-80" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"></path></svg>',
        title: 'text-white',
        arrow: 'text-indigo-400',
      };
    case 'done':
      return {
        card: 'bg-slate-950/70 border-emerald-500/35',
        dot: 'bg-emerald-500/20 border-emerald-400/70 text-emerald-300',
        icon: '<svg class="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="M5 13l4 4L19 7"/></svg>',
        title: 'text-emerald-100',
        arrow: 'text-emerald-500/70',
      };
    case 'error':
      return {
        card: 'bg-rose-950/35 border-rose-500/60',
        dot: 'bg-rose-500/20 border-rose-400 text-rose-300',
        icon: '<svg class="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="M6 18L18 6M6 6l12 12"/></svg>',
        title: 'text-rose-200',
        arrow: 'text-rose-500/60',
      };
    case 'skipped':
      return {
        card: 'bg-slate-950/35 border-slate-800/80 opacity-75',
        dot: 'bg-slate-800 border-slate-700 text-slate-400',
        icon: '<span class="text-[10px] font-bold">—</span>',
        title: 'text-slate-400',
        arrow: 'text-slate-700',
      };
    default:
      return {
        card: 'bg-slate-950/45 border-slate-800',
        dot: 'bg-slate-900 border-slate-700 text-slate-500',
        icon: '<span class="w-1.5 h-1.5 rounded-full bg-slate-500"></span>',
        title: 'text-slate-200',
        arrow: 'text-slate-700',
      };
  }
}

function renderMetricChips(metrics) {
  if (!metrics || typeof metrics !== 'object') return '';
  const entries = Object.entries(metrics).filter(([, v]) => v !== null && v !== undefined && v !== '');
  if (!entries.length) return '';
  return `
    <div class="flex flex-wrap gap-1.5 mt-1.5">
      ${entries
        .map(
          ([k, v]) => `
            <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-mono bg-slate-900/90 text-slate-300 border border-slate-700/70">
              <span class="text-slate-500">${escapeHtml(k.replace(/_/g, ' '))}:</span>
              <span class="text-indigo-200 font-semibold">${escapeHtml(v)}</span>
            </span>
          `,
        )
        .join('')}
    </div>
  `;
}

/**
 * Mounts a reusable live logical pipeline monitor inside `container`.
 *
 * @param {HTMLElement} container
 * @param {Object} [options]
 * @param {boolean} [options.defaultExpanded=false] - Whether to expand the blueprint before any run
 * @param {boolean} [options.autoLoadLatest=true] - Load the most recent server run on mount
 */
export function createPipelineMonitor(container, { defaultExpanded = false, autoLoadLatest = true } = {}) {
  let currentRun = null;
  let recentRuns = [];
  let expanded = Boolean(defaultExpanded);
  let pollTimer = null;
  let activeRunId = null;
  let destroyed = false;

  function stopPolling() {
    if (pollTimer !== null) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  function buildOptimisticRun(runId, fileName, source) {
    return {
      run_id: runId,
      file_name: fileName || 'statement.pdf',
      source: source || 'upload',
      runtime: 'local_ollama',
      model: 'local',
      embed_model: 'all-minilm',
      parser_mode: 'pending',
      status: 'running',
      started_at: new Date().toISOString(),
      duration_ms: 0,
      error: null,
      summary: {},
      stages: BLUEPRINT_STAGES.map((st, idx) => ({
        ...st,
        status: idx === 0 ? 'running' : 'pending',
        detail: idx === 0 ? `Opening ${fileName || 'document'}...` : '',
        metrics: {},
        duration_ms: null,
      })),
    };
  }

  function render() {
    if (destroyed || !container) return;

    const run = currentRun;
    const stages = run && Array.isArray(run.stages) && run.stages.length ? run.stages : BLUEPRINT_STAGES;
    const summary = (run && run.summary) || {};
    const status = run ? run.status : 'standby';

    const autoCatTotal =
      Number(summary.learned_rules || 0) +
      Number(summary.vector_auto || 0) +
      Number(summary.self_transfers || 0);
    const suggestedTotal =
      Number(summary.vector_suggested || 0) +
      Number(summary.rule_suggested || 0) +
      Number(summary.ollama_suggested || 0);

    const runtimeLabel =
      run && run.runtime === 'cloud_vertex'
        ? `Vertex AI · ${run.model || 'Gemini'}`
        : `Local Ollama · ${(run && run.model) || 'qwen3:1.7b'} + ${(run && run.embed_model) || 'all-minilm'}`;

    container.innerHTML = `
      <div class="rounded-2xl bg-slate-900/90 border ${
        status === 'running'
          ? 'border-indigo-500/50 shadow-lg shadow-indigo-950/40'
          : status === 'failed'
            ? 'border-rose-500/40'
            : 'border-slate-800'
      } overflow-hidden transition-all">
        <!-- Header Bar -->
        <div class="px-4 py-3 bg-slate-950/60 border-b border-slate-800/80 flex flex-wrap items-center justify-between gap-2">
          <div class="flex flex-wrap items-center gap-2 min-w-0">
            <span class="inline-flex items-center justify-center w-7 h-7 rounded-lg bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 flex-shrink-0">
              <svg class="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 17V7m0 10a2 2 0 01-2 2H5a2 2 0 01-2-2V7a2 2 0 012-2h2a2 2 0 012 2m0 10a2 2 0 002 2h2a2 2 0 002-2M9 7a2 2 0 012-2h2a2 2 0 012 2m0 10V7m0 10a2 2 0 002 2h2a2 2 0 002-2V7a2 2 0 00-2-2h-2a2 2 0 00-2 2" />
              </svg>
            </span>
            <div class="min-w-0">
              <div class="flex flex-wrap items-center gap-2">
                <h3 class="text-xs font-semibold text-white tracking-wide uppercase">Real-Time Logical Pipeline</h3>
                ${statusPill(status)}
                ${parserBadge(run ? run.parser_mode : 'pending')}
              </div>
              <p class="text-[11px] text-slate-400 truncate mt-0.5">
                ${
                  run
                    ? `<span class="text-slate-200 font-medium">${escapeHtml(run.file_name)}</span> · <span class="font-mono text-indigo-300">${escapeHtml(runtimeLabel)}</span>${
                        run.duration_ms !== null && run.duration_ms !== undefined
                          ? ` · <span class="font-mono text-slate-300">${escapeHtml(formatDuration(run.duration_ms))}</span>`
                          : ''
                      }`
                    : `7-stage decoupled architecture: Deterministic Table Parser + Balance Math → Guardrails → Rules + Vector RAG + Local Ollama`
                }
              </p>
            </div>
          </div>

          <div class="flex items-center gap-2">
            <button
              type="button"
              data-pipeline-refresh
              class="px-2.5 py-1 rounded-lg text-[11px] font-medium bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition-colors cursor-pointer"
              title="Refresh latest pipeline run"
            >
              Refresh
            </button>
            <button
              type="button"
              data-pipeline-toggle
              class="px-2.5 py-1 rounded-lg text-[11px] font-medium bg-indigo-500/15 hover:bg-indigo-500/25 text-indigo-200 border border-indigo-500/30 transition-colors cursor-pointer"
            >
              ${expanded ? 'Hide Flow' : 'Show Live Flow'}
            </button>
          </div>
        </div>

        ${
          expanded
            ? `
          <div class="p-4 space-y-3.5">
            ${
              run
                ? `
              <!-- Live KPI Ribbon -->
              <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
                <div class="rounded-xl bg-slate-950/70 border border-slate-800 px-3 py-2">
                  <div class="text-[10px] uppercase tracking-wider text-slate-500">Extracted</div>
                  <div class="text-sm font-bold font-mono text-white">${escapeHtml(summary.rows_extracted ?? 0)} <span class="text-[10px] font-normal text-slate-400">rows</span></div>
                </div>
                <div class="rounded-xl bg-slate-950/70 border border-slate-800 px-3 py-2">
                  <div class="text-[10px] uppercase tracking-wider text-slate-500">Balance Math</div>
                  <div class="text-sm font-bold font-mono ${
                    summary.balance_checks_total > 0 && summary.balance_checks_passed === summary.balance_checks_total
                      ? 'text-emerald-300'
                      : 'text-slate-200'
                  }">${escapeHtml(summary.balance_checks_passed ?? 0)}/${escapeHtml(summary.balance_checks_total ?? 0)}</div>
                </div>
                <div class="rounded-xl bg-slate-950/70 border border-slate-800 px-3 py-2">
                  <div class="text-[10px] uppercase tracking-wider text-slate-500">Auto-Matched</div>
                  <div class="text-sm font-bold font-mono text-emerald-300">${escapeHtml(autoCatTotal)}</div>
                </div>
                <div class="rounded-xl bg-slate-950/70 border border-slate-800 px-3 py-2">
                  <div class="text-[10px] uppercase tracking-wider text-slate-500">Pre-Filled</div>
                  <div class="text-sm font-bold font-mono text-indigo-300">${escapeHtml(suggestedTotal)}</div>
                </div>
                <div class="rounded-xl bg-slate-950/70 border border-slate-800 px-3 py-2">
                  <div class="text-[10px] uppercase tracking-wider text-slate-500">Review Queue</div>
                  <div class="text-sm font-bold font-mono text-amber-300">${escapeHtml(summary.flagged_review ?? 0)}</div>
                </div>
                <div class="rounded-xl bg-slate-950/70 border border-slate-800 px-3 py-2">
                  <div class="text-[10px] uppercase tracking-wider text-slate-500">Ledger / RAG</div>
                  <div class="text-sm font-bold font-mono text-sky-300">+${escapeHtml(summary.added ?? 0)} <span class="text-[10px] font-normal text-slate-400">(${escapeHtml(summary.tx_vectors_synced ?? 0)} vec)</span></div>
                </div>
              </div>
            `
                : ''
            }

            ${
              run && run.error
                ? `
              <div class="rounded-xl bg-rose-950/40 border border-rose-500/40 px-3.5 py-2.5 text-xs text-rose-200">
                <span class="font-semibold text-rose-300">Pipeline halted:</span> ${escapeHtml(run.error)}
              </div>
            `
                : ''
            }

            <!-- 7-Node Connected Logical Flowchart -->
            <div class="space-y-1">
              ${stages
                .map((stage, index) => {
                  const st = stageNodeStyle(stage.status);
                  const durLabel = formatDuration(stage.duration_ms);
                  const isLast = index === stages.length - 1;
                  return `
                    <div>
                      <div class="rounded-xl border px-3.5 py-2.5 transition-all ${st.card}">
                        <div class="flex items-start gap-3">
                          <div class="mt-0.5 w-6 h-6 rounded-full border flex items-center justify-center flex-shrink-0 ${st.dot}">
                            ${st.icon}
                          </div>
                          <div class="min-w-0 flex-1">
                            <div class="flex flex-wrap items-center justify-between gap-2">
                              <div class="flex flex-wrap items-center gap-2 min-w-0">
                                <span class="text-[10px] font-mono text-slate-500">0${index + 1}</span>
                                <span class="text-xs font-semibold ${st.title}">${escapeHtml(stage.title)}</span>
                                <span class="px-1.5 py-0.5 rounded text-[10px] font-mono bg-slate-900 text-slate-400 border border-slate-800 truncate max-w-full">${escapeHtml(stage.module)}</span>
                              </div>
                              ${
                                durLabel
                                  ? `<span class="text-[11px] font-mono tabular-nums text-slate-400">${escapeHtml(durLabel)}</span>`
                                  : ''
                              }
                            </div>
                            <p class="text-[11px] ${
                              stage.status === 'error'
                                ? 'text-rose-300 font-medium'
                                : stage.status === 'running'
                                  ? 'text-indigo-200'
                                  : 'text-slate-400'
                            } mt-1">
                              ${escapeHtml(stage.detail || stage.subtitle)}
                            </p>
                            ${renderMetricChips(stage.metrics)}
                          </div>
                        </div>
                      </div>
                      ${
                        !isLast
                          ? `<div class="flex justify-start pl-6 py-0.5 ${st.arrow}"><svg class="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 5v14m0 0l-4-4m4 4l4-4"/></svg></div>`
                          : ''
                      }
                    </div>
                  `;
                })
                .join('')}
            </div>

            ${
              recentRuns.length > 1
                ? `
              <div class="pt-2 border-t border-slate-800/80 flex flex-wrap items-center gap-1.5">
                <span class="text-[10px] uppercase tracking-wider text-slate-500 mr-1">Recent runs:</span>
                ${recentRuns
                  .map(
                    (item) => `
                      <button
                        type="button"
                        data-pipeline-select="${escapeHtml(item.run_id)}"
                        class="px-2 py-1 rounded-lg text-[11px] font-mono border transition-colors cursor-pointer ${
                          run && run.run_id === item.run_id
                            ? 'bg-indigo-500/20 border-indigo-400/50 text-indigo-200'
                            : 'bg-slate-950/70 border-slate-800 text-slate-400 hover:text-slate-200 hover:border-slate-700'
                        }"
                      >
                        ${escapeHtml(item.file_name)} (${escapeHtml(item.rows_extracted)} rows)
                      </button>
                    `,
                  )
                  .join('')}
              </div>
            `
                : ''
            }
          </div>
        `
            : ''
        }
      </div>
    `;

    const toggleBtn = container.querySelector('[data-pipeline-toggle]');
    if (toggleBtn) {
      toggleBtn.addEventListener('click', () => {
        expanded = !expanded;
        render();
      });
    }

    const refreshBtn = container.querySelector('[data-pipeline-refresh]');
    if (refreshBtn) {
      refreshBtn.addEventListener('click', () => {
        loadLatest(true);
      });
    }

    container.querySelectorAll('[data-pipeline-select]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const rid = btn.getAttribute('data-pipeline-select');
        if (!rid) return;
        const selected = await fetchPipelineRun(rid).catch(() => null);
        if (selected && !destroyed) {
          currentRun = selected;
          expanded = true;
          render();
        }
      });
    });
  }

  async function pollOnce(runId) {
    if (destroyed || !runId) return;
    try {
      const snapshot = await fetchPipelineRun(runId);
      if (snapshot && !destroyed && activeRunId === runId) {
        currentRun = snapshot;
        render();
        if (snapshot.status === 'completed' || snapshot.status === 'failed') {
          stopPolling();
        }
      }
    } catch {
      // Run may not have registered on the server yet during the first 100ms; retry next tick.
    }
  }

  async function loadLatest(forceExpand = false) {
    try {
      const res = await fetchLatestPipelineRun();
      if (destroyed) return;
      recentRuns = Array.isArray(res.recent) ? res.recent : [];
      if (res.run) {
        currentRun = res.run;
        if (forceExpand || res.run.status === 'running') {
          expanded = true;
        }
      } else if (forceExpand) {
        expanded = true;
      }
      render();
    } catch {
      if (forceExpand) {
        expanded = true;
        render();
      }
    }
  }

  function startTracking(fileName, source = 'upload') {
    stopPolling();
    const runId = generateRunId();
    activeRunId = runId;
    expanded = true;
    currentRun = buildOptimisticRun(runId, fileName, source);
    render();
    pollTimer = setInterval(() => {
      pollOnce(runId);
    }, 300);
    return runId;
  }

  async function finishTracking(finalSnapshot = null) {
    stopPolling();
    const rid = activeRunId;
    activeRunId = null;
    if (finalSnapshot) {
      currentRun = finalSnapshot;
      expanded = true;
      render();
    } else if (rid) {
      const fetched = await fetchPipelineRun(rid).catch(() => null);
      if (fetched) {
        currentRun = fetched;
        expanded = true;
        render();
      }
    }
    // Refresh recent runs switcher in background
    fetchLatestPipelineRun()
      .then((res) => {
        if (!destroyed && Array.isArray(res.recent)) {
          recentRuns = res.recent;
          render();
        }
      })
      .catch(() => {});
  }

  async function failTracking(errorMessage = '') {
    stopPolling();
    const rid = activeRunId;
    activeRunId = null;
    let fetched = null;
    if (rid) {
      fetched = await fetchPipelineRun(rid).catch(() => null);
    }
    if (fetched) {
      currentRun = fetched;
    } else if (currentRun) {
      currentRun = {
        ...currentRun,
        status: 'failed',
        error: errorMessage || 'Import failed',
        stages: currentRun.stages.map((st) =>
          st.status === 'running' ? { ...st, status: 'error', detail: errorMessage || 'Import failed' } : st,
        ),
      };
    }
    expanded = true;
    render();
  }

  function destroy() {
    destroyed = true;
    stopPolling();
  }

  render();
  if (autoLoadLatest) {
    loadLatest(false);
  }

  return {
    startTracking,
    finishTracking,
    failTracking,
    loadLatest,
    destroy,
  };
}
