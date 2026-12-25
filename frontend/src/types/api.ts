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

export interface ServiceErrorRecord {
  id: number;
  timestamp: string;
  service: string;
  status_code: number;
  error_code: string;
  message: string;
  severity: string;
}

export interface LokiLogEntry {
  timestamp: string;
  service: string;
  level: string;
  message: string;
  status_code?: number | null;
  error_code?: string | null;
  labels?: Record<string, string>;
}

export interface ConversationMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  created_at: string;
  used_tools: string[];
  peak_badge?: string | null;
  errors: ServiceErrorRecord[];
  logs?: LokiLogEntry[];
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
  | { type: 'telemetry'; errors: ServiceErrorRecord[]; logs?: LokiLogEntry[] }
  | { type: 'token'; text: string }
  | { type: 'citations' }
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
