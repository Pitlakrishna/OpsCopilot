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
  steps?: AgentStep[];
  fallback_reason?: string | null;
}

export interface ConversationSummary {
  id: string;
  title: string;
  updated_at: string;
}

export interface ConversationDetail {
  id: string;
  title: string;
  messages: ConversationMessage[];
}

export type AgentStep = 'routing' | 'retrieving' | 'verifying';

export type ChatStreamEvent =
  | { type: 'status'; step: AgentStep }
  | { type: 'telemetry'; metrics: ServiceMetricsQueryResult | null; errors: ServiceErrorRecord[] }
  | { type: 'token'; text: string }
  | { type: 'citations'; citations: Citation[] }
  | {
      type: 'done';
      conversation_id: string;
      trace_id: string;
      peak_badge: string;
      total_ms: number;
      used_tools?: string[];
      steps?: AgentStep[];
      fallback_reason?: string | null;
    }
  | { type: 'error'; code: string; message: string };
