import { fetchEventSource } from '@microsoft/fetch-event-source';
import type {
  ChatStreamEvent,
  ConversationDetail,
  ConversationSummary,
  LoginRequest,
  LoginResponse,
} from '../types/api';

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '';

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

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
    throw new ApiError(message, res.status);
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

export function deleteConversation(
  token: string,
  conversationId: string
): Promise<{ status: string; id: string }> {
  return requestJson<{ status: string; id: string }>(
    `/api/v1/conversations/${conversationId}`,
    token,
    { method: 'DELETE' }
  );
}

export async function streamChat(
  token: string,
  payload: {
    query: string;
    conversation_id?: string | null;
    service?: string | null;
    hours?: number;
    user_timezone?: string | null;
    tz_offset_minutes?: number;
  },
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
        throw new ApiError(message, 429);
      }
      let message = `Stream failed with HTTP ${response.status}`;
      try {
        const data = (await response.json()) as { detail?: string; message?: string };
        message = data.message ?? data.detail ?? message;
      } catch {
        // ignore
      }
      throw new ApiError(message, response.status);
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
