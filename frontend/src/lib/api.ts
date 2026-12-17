import { fetchEventSource } from '@microsoft/fetch-event-source';
import type {
  ChatStreamEvent,
  ConversationDetail,
  ConversationSummary,
  DocumentListResponse,
  DocumentRecord,
  LoginRequest,
  LoginResponse,
  ObservabilitySummary,
  Role,
} from '../types/api';

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '';

async function requestJson<T>(
  path: string,
  token: string | null,
  init: RequestInit = {}
): Promise<T> {
  const headers = new Headers(init.headers);
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (!headers.has('Content-Type') && !(init.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json');
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
  });

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const errBody = (await res.json()) as { detail?: string; message?: string };
      message = errBody.message ?? errBody.detail ?? message;
    } catch {
      // Ignore parse failure
    }
    throw new Error(message);
  }

  return (await res.json()) as T;
}

export function login(payload: LoginRequest): Promise<LoginResponse> {
  return requestJson<LoginResponse>('/api/v1/auth/login', null, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function fetchCurrentUser(token: string): Promise<LoginResponse['user']> {
  return requestJson<LoginResponse['user']>('/api/v1/auth/me', token);
}

export function fetchConversations(token: string): Promise<ConversationSummary[]> {
  return requestJson<ConversationSummary[]>('/api/v1/conversations', token);
}

export function fetchConversationDetail(
  token: string,
  conversationId: string
): Promise<ConversationDetail> {
  return requestJson<ConversationDetail>(`/api/v1/conversations/${conversationId}`, token);
}

export function fetchDocuments(token: string): Promise<DocumentListResponse> {
  return requestJson<DocumentListResponse>('/api/v1/documents', token);
}

export function uploadDocument(
  token: string,
  file: File,
  allowedRoles: Role[]
): Promise<DocumentRecord> {
  const form = new FormData();
  form.append('file', file);
  form.append('allowed_roles', allowedRoles.join(','));
  return requestJson<DocumentRecord>('/api/v1/documents/upload', token, {
    method: 'POST',
    body: form,
  });
}

export function loadSampleWorkspace(token: string): Promise<{ status: string; message: string }> {
  return requestJson<{ status: string; message: string }>('/api/v1/workspace/load-sample', token, {
    method: 'POST',
  });
}

export function fetchObservabilitySummary(token: string): Promise<ObservabilitySummary> {
  return requestJson<ObservabilitySummary>('/api/v1/observability/summary', token);
}

export async function streamChat(
  token: string,
  payload: { query: string; conversation_id?: string | null; service?: string | null; hours?: number },
  onEvent: (event: ChatStreamEvent) => void,
  signal: AbortSignal
): Promise<void> {
  await fetchEventSource(`${API_BASE}/api/v1/chat/stream`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(payload),
    signal,
    openWhenHidden: true,
    async onopen(response) {
      if (response.ok) return;
      if (response.status === 429) {
        let message = 'Daily AI quota reached. Please wait a moment and try again.';
        try {
          const data = (await response.json()) as { message?: string };
          if (data.message) message = data.message;
        } catch {
          // ignore
        }
        onEvent({ type: 'error', code: 'quota_exceeded', message });
        throw new Error(message);
      }
      throw new Error(`Stream failed with HTTP ${response.status}`);
    },
    onmessage(msg) {
      if (!msg.data) return;
      try {
        const parsed = JSON.parse(msg.data) as ChatStreamEvent;
        onEvent(parsed);
      } catch {
        // ignore malformed heartbeat
      }
    },
    onerror(err) {
      throw err;
    },
  });
}
