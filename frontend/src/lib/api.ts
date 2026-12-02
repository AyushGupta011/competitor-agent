function getApiUrl(): string {
  const configured = process.env.NEXT_API_URL?.trim();
  if (configured) {
    return configured.replace(/\/+$/, "");
  }
  if (typeof window !== "undefined") {
    const { protocol, hostname, port, origin } = window.location;
    if (hostname === "localhost" || hostname === "127.0.0.1" || port === "3000") {
      return `${protocol}//${hostname}:8000`;
    }
    return origin;
  }
  return "";
}

export interface HealthResponse {
  status: string;
  database: boolean;
  pgvector: boolean;
  configured_llm_providers: string[];
}

export interface Company {
  id: string;
  name: string;
  website_url: string;
  summary: string;
  industry: string;
  context_version: number;
  settings: Record<string, unknown>;
}

export interface ProfileFact {
  id: string;
  company_id: string;
  key: string;
  fact_text: string;
  fact_type: "verified" | "assumption";
  source_url: string | null;
  evidence_snippet: string | null;
  editable: boolean;
}

export interface CompanyProfileResponse {
  company: Company;
  verified_facts: ProfileFact[];
  assumptions: ProfileFact[];
}

export interface CrawledPageSummary {
  url: string;
  status_code: number;
  title: string;
  chars_extracted: number;
  blocked_reason: string | null;
  error: string | null;
}

export interface ResearchRunResponse {
  company: Company;
  verified_count: number;
  assumption_count: number;
  crawled_pages: CrawledPageSummary[];
  search_results_count: number;
  llm_provider: string;
  llm_model: string;
}

export interface InterviewTurn {
  id: string;
  company_id: string;
  turn_number: number;
  question: string;
  answer: string | null;
  skipped: boolean;
  follow_up_of: string | null;
  rationale: string;
  editable: boolean;
}

export interface InterviewState {
  company_id: string;
  turns: InterviewTurn[];
  answered_count: number;
  skipped_count: number;
  total_target: number;
  completed: boolean;
  pending_turn: InterviewTurn | null;
  llm_provider: string | null;
  llm_model: string | null;
}

export type SourceCategory = "customers" | "competitors" | "market" | "internal";

export interface SourceItem {
  id: string;
  company_id: string;
  category: SourceCategory;
  url: string;
  title: string;
  reason_for_inclusion: string;
  specificity_note: string;
  recency_note: string;
  credibility_note: string;
  status: string;
  approved: boolean;
  health_status: string;
  limitation_note: string | null;
  relevance_score: number;
  last_checked_at: string | null;
  last_changed_at: string | null;
  consecutive_failures: number;
  metadata_json: Record<string, unknown>;
  duplicate_host_warning: boolean;
}

export interface SourceListResponse {
  sources: SourceItem[];
  total: number;
  approved_count: number;
  category_counts: Record<string, number>;
  competitors_detected: string[];
}

export interface DiscoveryRunResponse {
  company_id: string;
  queries_generated: Record<string, string[]>;
  candidates_scanned: number;
  sources_saved: number;
  sources_created: number;
  restricted_count: number;
  competitors_found: string[];
  llm_provider: string;
  llm_model: string;
}

export interface SnapshotSummary {
  id: string;
  source_id: string;
  canonical_url: string;
  content_hash: string;
  fetched_at: string;
  raw_title: string;
  chars: number;
}

export interface SourceMonitorDetail {
  source_id: string;
  url: string;
  health_status: string;
  snapshots_created: number;
  duplicates_skipped: number;
  dedup_stages: Record<string, number>;
  note: string | null;
}

export interface MonitorRunResponse {
  company_id: string;
  sources_checked: number;
  snapshots_created: number;
  duplicates_skipped: number;
  blocked_or_failed: number;
  details: SourceMonitorDetail[];
}

export interface InternalUploadResponse {
  source_id: string;
  filename: string;
  chars_extracted: number;
  snapshot_created: boolean;
  dedup_stage: string;
  snapshot_id: string | null;
}

export interface SignalItem {
  id: string;
  company_id: string;
  source_id: string | null;
  snapshot_id: string | null;
  what_happened: string;
  published_at_text: string;
  discovered_at: string;
  source_url: string;
  source_name: string;
  evidence_snippet: string;
  interpretation: string;
  category: SourceCategory;
  impact_type: "opportunity" | "threat" | "neutral";
  urgency: "high" | "medium" | "low";
  affected_business_area: string;
  verified: boolean;
  scores: {
    source_reliability: number;
    evidence_strength: number;
    strategic_relevance: number;
  };
  priority_score: number;
  score_breakdown: {
    relevance_component: number;
    impact_component: number;
    urgency_component: number;
    credibility_component: number;
    recency_component: number;
    novelty_component: number;
    weights: Record<string, number>;
    explanation: string;
  };
  suggested_action: string;
  llm_provider: string;
  llm_model: string;
}

export interface AnalyzeRunResponse {
  company_id: string;
  snapshots_processed: number;
  signals_created: number;
  duplicates_skipped: number;
  llm_provider: string | null;
  llm_model: string | null;
}

export interface BriefResponse {
  id: string;
  company_id: string;
  title: string;
  period_start: string;
  period_end: string;
  executive_summary: Array<{
    signal_id: string;
    claim: string;
    verified?: boolean;
    source_url?: string;
    evidence_snippet?: string;
  }>;
  sections: Record<
    string,
    {
      items: Array<Record<string, unknown>>;
      empty_notice?: string | null;
    }
  >;
  source_appendix: Array<{
    signal_id: string;
    source_name: string;
    source_url: string;
    published_date: string;
    discovery_date: string;
    evidence_snippet: string;
    verified: boolean;
    source_reliability: number;
    evidence_strength: number;
    strategic_relevance: number;
    priority_score: number;
  }>;
  llm_provider: string;
  llm_model: string;
  created_at: string | null;
}

export interface ActionItem {
  id: string;
  company_id: string;
  brief_id: string | null;
  signal_id: string | null;
  title: string;
  reason: string;
  owner: string;
  status: "open" | "in_progress" | "done" | "dismissed";
  due_date: string | null;
}

export interface JobScheduleItem {
  id: string;
  company_id: string;
  job_type: string;
  cron_expression: string;
  timezone: string;
  enabled: boolean;
  next_run_at: string | null;
  last_run_at: string | null;
}

export interface CompanySettingsResponse {
  company_id: string;
  settings: {
    brief_day?: string;
    brief_time?: string;
    timezone?: string;
    monitoring_frequency?: string;
    source_refresh_frequency?: string;
    monthly_audit_day?: number;
  };
  schedules: JobScheduleItem[];
}

export interface JobRunItem {
  id: string;
  company_id: string | null;
  job_type: string;
  status: string;
  triggered_by: string;
  started_at: string;
  finished_at: string | null;
  error_message: string | null;
  details: Record<string, unknown>;
}

export interface AuditReportItem {
  id: string;
  company_id: string;
  dead_urls: Array<Record<string, unknown>>;
  duplicate_sources: Array<Record<string, unknown>>;
  declining_sources: Array<Record<string, unknown>>;
  recommended_additions: Array<Record<string, unknown>>;
  recommended_removals: Array<Record<string, unknown>>;
  summary: string;
  created_at: string | null;
}

export interface ContextChangeResponse {
  company_id: string;
  previous_context_version: number;
  new_context_version: number;
  summary: string;
  rescored_sources: Array<{
    source_id: string;
    title: string;
    url: string;
    old_score: number;
    new_score: number;
    old_status: string;
    new_status: string;
    flagged: boolean;
    reason: string;
  }>;
  flagged_count: number;
  new_sources_added: number;
  recommended_new_sources: Array<Record<string, unknown>>;
  llm_provider: string | null;
  llm_model: string | null;
}

const INTERNAL_LLM_ERROR_PATTERN =
  /LLMAttemptLog|All models failed|litellm\.|GeminiException|provider=|model=|:free\b/i;

function sanitizeErrorMessage(detail: string, status: number): string {
  if (INTERNAL_LLM_ERROR_PATTERN.test(detail)) {
    return "The AI service is temporarily busy or unavailable. Please try again in a moment.";
  }
  if (status >= 502 && detail === `HTTP ${status}`) {
    return "The service is temporarily unavailable. Please try again in a moment.";
  }
  return detail;
}

async function parseApiError(res: Response): Promise<Error> {
  let detail = `HTTP ${res.status}`;
  try {
    const body = (await res.json()) as { detail?: string };
    if (body.detail) detail = body.detail;
  } catch {
    // ignore non-JSON error bodies
  }
  return new Error(sanitizeErrorMessage(detail, res.status));
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${getApiUrl()}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    throw await parseApiError(res);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => request<HealthResponse>("/health"),
  listCompanies: () => request<Company[]>("/api/companies"),
  createCompany: (name: string, website_url: string) =>
    request<{ company: Company; created: boolean }>("/api/companies", {
      method: "POST",
      body: JSON.stringify({ name, website_url }),
    }),
  runResearch: (companyId: string) =>
    request<ResearchRunResponse>(`/api/companies/${companyId}/research`, {
      method: "POST",
    }),
  getProfile: (companyId: string) =>
    request<CompanyProfileResponse>(`/api/companies/${companyId}/profile`),
  updateProfileMeta: (
    companyId: string,
    payload: { name?: string; summary?: string; industry?: string }
  ) =>
    request<Company>(`/api/companies/${companyId}/profile`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  addFact: (
    companyId: string,
    payload: {
      key: string;
      fact_text: string;
      fact_type: "verified" | "assumption";
      source_url?: string | null;
      evidence_snippet?: string | null;
    }
  ) =>
    request<ProfileFact>(`/api/companies/${companyId}/profile/facts`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateFact: (
    companyId: string,
    factId: string,
    payload: {
      key?: string;
      fact_text?: string;
      fact_type?: "verified" | "assumption";
      source_url?: string | null;
      evidence_snippet?: string | null;
    }
  ) =>
    request<ProfileFact>(`/api/companies/${companyId}/profile/facts/${factId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteFact: (companyId: string, factId: string) =>
    request<{ deleted: boolean }>(`/api/companies/${companyId}/profile/facts/${factId}`, {
      method: "DELETE",
    }),
  getInterview: (companyId: string) =>
    request<InterviewState>(`/api/companies/${companyId}/interview`),
  nextInterviewQuestion: (companyId: string) =>
    request<InterviewState>(`/api/companies/${companyId}/interview/next`, {
      method: "POST",
    }),
  answerInterviewTurn: (
    companyId: string,
    turnId: string,
    payload: { answer?: string | null; skip?: boolean }
  ) =>
    request<InterviewState>(
      `/api/companies/${companyId}/interview/turns/${turnId}/answer`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  editInterviewTurn: (
    companyId: string,
    turnId: string,
    payload: { answer?: string | null; skip?: boolean }
  ) =>
    request<InterviewState>(`/api/companies/${companyId}/interview/turns/${turnId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  listSources: (
    companyId: string,
    params?: { category?: string; status?: string; approved_only?: boolean }
  ) => {
    const qs = new URLSearchParams();
    if (params?.category) qs.set("category", params.category);
    if (params?.status) qs.set("status", params.status);
    if (params?.approved_only) qs.set("approved_only", "true");
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<SourceListResponse>(`/api/companies/${companyId}/sources${suffix}`);
  },
  discoverSources: (companyId: string) =>
    request<DiscoveryRunResponse>(`/api/companies/${companyId}/sources/discover`, {
      method: "POST",
    }),
  addManualSource: (
    companyId: string,
    payload: {
      category: SourceCategory;
      url: string;
      title: string;
      reason_for_inclusion: string;
      competitor_name?: string;
      approved: boolean;
    }
  ) =>
    request<SourceItem>(`/api/companies/${companyId}/sources`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  setSourceApproval: (companyId: string, sourceId: string, approved: boolean) =>
    request<SourceItem>(`/api/companies/${companyId}/sources/${sourceId}`, {
      method: "PATCH",
      body: JSON.stringify({ approved }),
    }),
  bulkApproveSources: (companyId: string, source_ids: string[]) =>
    request<{ approved: number }>(`/api/companies/${companyId}/sources/bulk-approve`, {
      method: "POST",
      body: JSON.stringify({ source_ids }),
    }),
  deleteSource: (companyId: string, sourceId: string) =>
    request<{ deleted: boolean }>(`/api/companies/${companyId}/sources/${sourceId}`, {
      method: "DELETE",
    }),
  getSourceHistory: (companyId: string, sourceId: string) =>
    request<SnapshotSummary[]>(`/api/companies/${companyId}/sources/${sourceId}/history`),
  runMonitoring: (companyId: string) =>
    request<MonitorRunResponse>(`/api/companies/${companyId}/monitor`, {
      method: "POST",
    }),
  uploadInternalFile: async (companyId: string, file: File): Promise<InternalUploadResponse> => {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch(`${getApiUrl()}/api/companies/${companyId}/internal/upload`, {
      method: "POST",
      body: form,
    });
    if (!res.ok) {
      throw await parseApiError(res);
    }
    return (await res.json()) as InternalUploadResponse;
  },
  analyzeSnapshots: (companyId: string) =>
    request<AnalyzeRunResponse>(`/api/companies/${companyId}/signals/analyze`, {
      method: "POST",
    }),
  listSignals: (
    companyId: string,
    params?: {
      category?: string;
      impact_type?: string;
      verified?: string;
      min_relevance?: string;
      competitor?: string;
      since?: string;
    }
  ) => {
    const qs = new URLSearchParams();
    if (params?.category && params.category !== "all") qs.set("category", params.category);
    if (params?.impact_type && params.impact_type !== "all")
      qs.set("impact_type", params.impact_type);
    if (params?.verified === "true" || params?.verified === "false")
      qs.set("verified", params.verified);
    if (params?.min_relevance) qs.set("min_relevance", params.min_relevance);
    if (params?.competitor) qs.set("competitor", params.competitor);
    if (params?.since) qs.set("since", params.since);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<SignalItem[]>(`/api/companies/${companyId}/signals${suffix}`);
  },
  generateBrief: (companyId: string) =>
    request<BriefResponse>(`/api/companies/${companyId}/briefs/generate`, {
      method: "POST",
    }),
  listBriefs: (companyId: string) =>
    request<BriefResponse[]>(`/api/companies/${companyId}/briefs`),
  getBriefExportUrl: (companyId: string, briefId: string, format: "html" | "email" | "pdf") =>
    `${getApiUrl()}/api/companies/${companyId}/briefs/${briefId}/export?format=${format}`,
  listActions: (companyId: string) =>
    request<ActionItem[]>(`/api/companies/${companyId}/actions`),
  updateAction: (
    companyId: string,
    actionId: string,
    payload: { status?: ActionItem["status"]; owner?: string }
  ) =>
    request<ActionItem>(`/api/companies/${companyId}/actions/${actionId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  getSettings: (companyId: string) =>
    request<CompanySettingsResponse>(`/api/companies/${companyId}/settings`),
  updateSettings: (
    companyId: string,
    payload: {
      brief_day?: string;
      brief_time?: string;
      timezone?: string;
      monitoring_frequency?: string;
      source_refresh_frequency?: string;
      monthly_audit_day?: number;
    }
  ) =>
    request<CompanySettingsResponse>(`/api/companies/${companyId}/settings`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  runJobNow: (
    companyId: string,
    job_type: "weekly_brief" | "monthly_audit" | "monitor_sources",
    simulate_failure = false
  ) =>
    request<JobRunItem>(`/api/companies/${companyId}/jobs/run`, {
      method: "POST",
      body: JSON.stringify({ job_type, simulate_failure }),
    }),
  listJobRuns: (companyId: string) =>
    request<JobRunItem[]>(`/api/companies/${companyId}/jobs/runs`),
  runAudit: (companyId: string, discoverNew = false) =>
    request<AuditReportItem>(
      `/api/companies/${companyId}/audit?discover_new=${discoverNew ? "true" : "false"}`,
      { method: "POST" }
    ),
  listAudits: (companyId: string) =>
    request<AuditReportItem[]>(`/api/companies/${companyId}/audits`),
  triggerContextChange: (
    companyId: string,
    payload: { summary?: string; industry?: string; discover_new?: boolean }
  ) =>
    request<ContextChangeResponse>(`/api/companies/${companyId}/context-change`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
