export type Role = 'Admin' | 'Engineer' | 'Viewer';

export interface UserSession {
  uid: string;
  name: string;
  email: string;
  initials: string;
  role: Role;
  auth_mode: 'firebase' | 'demo';
}

export interface LoginRequest {
  email: string;
  password?: string;
  role: Role;
  provider: 'email' | 'google' | 'demo';
}

export interface LoginResponse {
  access_token: string;
  token_type: 'bearer';
  user: UserSession;
}

export interface Citation {
  citation_id: number;
  chunk_id: string;
  doc_id: string;
  filename: string;
  page: string;
  score: number;
  snippet: string;
}

export interface ServiceMetricPoint {
  timestamp: string;
  service: string;
  p95_latency_ms: number;
  error_rate_pct: number;
  http_503_count: number;
  db_pool_active: number;
  db_pool_max: number;
  requests_per_min: number;
}

export interface CitationMetadata {
  chunk_id: string;
  doc_id: string;
  filename: string;
  page: string;
  score: number;
  snippet: string;
}

export interface ServiceMetricsQueryResult {
  service: string;
  hours: number;
  baseline_p95_ms: number;
  peak_p95_ms: number;
  peak_timestamp: string;
  peak_503_rate_pct: number;
  points: ServiceMetricPoint[];
  citation: CitationMetadata;
}

export interface ServiceErrorRecord {
  id: number;
  timestamp: string;
  service: string;
  status_code: number;
  error_code: string;
  message: string;
  severity: string;
}

export interface DocumentRecord {
  id: string;
  name: string;
  doc_type: 'PDF' | 'MD';
  pages: number;
  uploaded_at: string;
  allowed_roles: Role[];
  status: 'Indexed' | 'Processing';
  size_bytes: number;
}

export interface DocumentListResponse {
  total: number;
  indexed_count: number;
  processing_count: number;
  documents: DocumentRecord[];
}

export interface ConversationMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  created_at: string;
  citations: Citation[];
  used_tools: string[];
  peak_badge?: string | null;
  metrics?: ServiceMetricsQueryResult | null;
  errors: ServiceErrorRecord[];
}

export interface ConversationSummary {
  id: string;
  title: string;
  group_label: 'Today' | 'Yesterday';
  updated_at: string;
}

export interface ConversationDetail {
  id: string;
  title: string;
  messages: ConversationMessage[];
}

export interface StageLatency {
  stage: string;
  mean_ms: number;
}

export interface TraceRecord {
  trace_id: string;
  query: string;
  duration_ms: number;
  status: 'Success' | 'Slow' | 'Error';
  created_at: string;
}

export interface ObservabilitySummary {
  avg_response_ms: number;
  p95_response_ms: number;
  delta_pct: number;
  tokens_used_today: number;
  requests_today: number;
  avg_tokens_per_request: number;
  quota_remaining_pct: number;
  quota_remaining_tokens: number;
  citation_accuracy_pct: number;
  citation_delta_pct: number;
  stage_latencies: StageLatency[];
  recent_traces: TraceRecord[];
}

export type AgentStep = 'routing' | 'retrieving' | 'verifying';

export type ChatStreamEvent =
  | { type: 'status'; step: AgentStep }
  | { type: 'telemetry'; metrics: ServiceMetricsQueryResult; errors: ServiceErrorRecord[] }
  | { type: 'token'; text: string }
  | { type: 'citations'; citations: Citation[] }
  | { type: 'done'; conversation_id: string; trace_id: string; peak_badge: string; total_ms: number }
  | { type: 'error'; code: string; message: string };
