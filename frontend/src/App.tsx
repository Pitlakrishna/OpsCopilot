import { useCallback, useEffect, useRef, useState } from 'react';
import { ChatWorkspace, type ChatErrorState } from './components/ChatWorkspace';
import { LoginScreen } from './components/LoginScreen';
import { Sidebar } from './components/Sidebar';
import { SourcesDrawer } from './components/SourcesDrawer';
import {
  ApiError,
  fetchConversationDetail,
  fetchConversations,
  fetchCurrentUser,
  login,
  streamChat,
} from './lib/api';
import {
  isFirebaseConfigured,
  signInFirebaseEmail,
  signInFirebaseGoogle,
  signOutFirebase,
} from './lib/firebase';
import type {
  AgentStep,
  Citation,
  ConversationMessage,
  ConversationSummary,
  Role,
  ServiceErrorRecord,
  ServiceMetricsQueryResult,
  UserSession,
} from './types/api';

const STORAGE_TOKEN_KEY = 'opscopilot_token';
const STORAGE_USER_KEY = 'opscopilot_user';

export function App() {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem(STORAGE_TOKEN_KEY));
  const [user, setUser] = useState<UserSession | null>(() => {
    const raw = localStorage.getItem(STORAGE_USER_KEY);
    if (!raw) return null;
    try {
      return JSON.parse(raw) as UserSession;
    } catch {
      return null;
    }
  });
  const [authLoading, setAuthLoading] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);

  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);

  const [drawerCitations, setDrawerCitations] = useState<Citation[]>([]);
  const [selectedCitationId, setSelectedCitationId] = useState<number | null>(null);

  const [streaming, setStreaming] = useState(false);
  const [activeStep, setActiveStep] = useState<AgentStep | null>(null);
  const [streamingSteps, setStreamingSteps] = useState<AgentStep[]>([]);
  const [streamingText, setStreamingText] = useState('');
  const [streamingCitations, setStreamingCitations] = useState<Citation[]>([]);
  const [streamingMetrics, setStreamingMetrics] = useState<ServiceMetricsQueryResult | null>(null);
  const [streamingErrors, setStreamingErrors] = useState<ServiceErrorRecord[]>([]);
  const [errorState, setErrorState] = useState<ChatErrorState | null>(null);
  const [mobileChatsOpen, setMobileChatsOpen] = useState(false);
  const [mobileSourcesOpen, setMobileSourcesOpen] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const userAbortedRef = useRef(false);
  const selectSeqRef = useRef(0);
  const didInitRef = useRef(false);

  const refreshConversations = useCallback(async (tok: string) => {
    const list = await fetchConversations(tok);
    setConversations(list);
    return list;
  }, []);

  const clearSessionState = useCallback(() => {
    userAbortedRef.current = true;
    abortRef.current?.abort();
    abortRef.current = null;
    localStorage.removeItem(STORAGE_TOKEN_KEY);
    localStorage.removeItem(STORAGE_USER_KEY);
    setToken(null);
    setUser(null);
    setConversations([]);
    setMessages([]);
    setActiveConversationId(null);
    setDrawerCitations([]);
    setSelectedCitationId(null);
    setStreaming(false);
    setActiveStep(null);
    setStreamingSteps([]);
    setStreamingText('');
    setStreamingCitations([]);
    setStreamingMetrics(null);
    setStreamingErrors([]);
    setErrorState(null);
    setMobileChatsOpen(false);
    setMobileSourcesOpen(false);
  }, []);

  const handleSelectConversation = useCallback(
    async (id: string, tokOverride?: string) => {
      const tok = tokOverride ?? token;
      if (!tok) return;
      const seq = ++selectSeqRef.current;
      setActiveConversationId(id);
      setErrorState(null);
      setMobileChatsOpen(false);
      try {
        const detail = await fetchConversationDetail(tok, id);
        if (seq !== selectSeqRef.current) return;
        setMessages(detail.messages);
        const lastAssistant = [...detail.messages].reverse().find((m) => m.role === 'assistant');
        const cites = lastAssistant?.citations ?? [];
        setDrawerCitations(cites);
        setSelectedCitationId(cites[0]?.citation_id ?? null);
      } catch (err) {
        if (seq !== selectSeqRef.current) return;
        if (err instanceof ApiError && err.status === 401) {
          clearSessionState();
          setAuthError('Your session expired. Please sign in again.');
          return;
        }
        setErrorState({
          kind: 'error',
          message: err instanceof Error ? err.message : 'Failed to load conversation.',
        });
      }
    },
    [token, clearSessionState]
  );

  useEffect(() => {
    if (!token) {
      didInitRef.current = false;
      return;
    }
    if (didInitRef.current) return;
    didInitRef.current = true;
    void (async () => {
      try {
        const list = await refreshConversations(token);
        if (list.length > 0) {
          await handleSelectConversation(list[0].id, token);
        }
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          clearSessionState();
          setAuthError('Your session expired. Please sign in again.');
        } else {
          setErrorState({
            kind: 'error',
            message: 'Unable to reach the OpsCopilot API server. Verify the backend is running.',
          });
        }
      }
    })();
  }, [token, refreshConversations, handleSelectConversation, clearSessionState]);

  const handleLogin = async (
    email: string,
    role: Role,
    provider: 'email' | 'google' | 'demo',
    password?: string
  ) => {
    setAuthLoading(true);
    setAuthError(null);
    try {
      if (isFirebaseConfigured() && provider !== 'demo') {
        const idToken =
          provider === 'google'
            ? await signInFirebaseGoogle()
            : await signInFirebaseEmail(email, password ?? '');
        const resolvedUser = await fetchCurrentUser(idToken);
        localStorage.setItem(STORAGE_TOKEN_KEY, idToken);
        localStorage.setItem(STORAGE_USER_KEY, JSON.stringify(resolvedUser));
        setToken(idToken);
        setUser(resolvedUser);
        setActiveConversationId(null);
        return;
      }

      const res = await login({ email, role, provider });
      localStorage.setItem(STORAGE_TOKEN_KEY, res.access_token);
      localStorage.setItem(STORAGE_USER_KEY, JSON.stringify(res.user));
      setToken(res.access_token);
      setUser(res.user);
      setActiveConversationId(null);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : 'Sign-in failed');
    } finally {
      setAuthLoading(false);
    }
  };

  const handleLogout = () => {
    void signOutFirebase();
    clearSessionState();
  };

  const handleStopStreaming = () => {
    userAbortedRef.current = true;
    abortRef.current?.abort();
  };

  const handleNewChat = () => {
    userAbortedRef.current = true;
    abortRef.current?.abort();
    selectSeqRef.current += 1;
    setStreaming(false);
    setActiveStep(null);
    setStreamingSteps([]);
    setStreamingText('');
    setStreamingCitations([]);
    setStreamingMetrics(null);
    setStreamingErrors([]);
    setActiveConversationId(null);
    setMessages([]);
    setDrawerCitations([]);
    setSelectedCitationId(null);
    setErrorState(null);
    setMobileChatsOpen(false);
  };

  const handleSendMessage = async (query: string) => {
    if (!token) return;
    setErrorState(null);
    userAbortedRef.current = false;

    const userMsg: ConversationMessage = {
      id: `local-${Date.now()}`,
      role: 'user',
      content: query,
      created_at: new Date().toISOString(),
      citations: [],
      used_tools: [],
      errors: [],
    };
    setMessages((prev) => [...prev, userMsg]);
    setStreaming(true);
    setActiveStep('routing');
    setStreamingSteps(['routing']);
    setStreamingText('');
    setStreamingCitations([]);
    setStreamingMetrics(null);
    setStreamingErrors([]);

    let accText = '';
    let accCitations: Citation[] = [];
    let accMetrics: ServiceMetricsQueryResult | null = null;
    let accErrors: ServiceErrorRecord[] = [];
    let accSteps: AgentStep[] = [];
    let accUsedTools: string[] = [];
    let accFallbackReason: string | null = null;
    let finalConvId = activeConversationId;
    let finalPeakBadge: string | null = null;
    let hadError = false;

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const userTimezone = Intl.DateTimeFormat().resolvedOptions().timeZone || null;
      const tzOffsetMinutes = new Date().getTimezoneOffset();
      await streamChat(
        token,
        {
          query,
          conversation_id: activeConversationId,
          hours: 24,
          user_timezone: userTimezone,
          tz_offset_minutes: tzOffsetMinutes,
        },
        (ev) => {
          if (ev.type === 'status') {
            setActiveStep(ev.step);
            if (!accSteps.includes(ev.step)) {
              accSteps = [...accSteps, ev.step];
              setStreamingSteps(accSteps);
            }
          } else if (ev.type === 'telemetry') {
            accMetrics = ev.metrics;
            accErrors = ev.errors;
            setStreamingMetrics(ev.metrics);
            setStreamingErrors(ev.errors);
          } else if (ev.type === 'token') {
            accText += ev.text;
            setStreamingText(accText);
          } else if (ev.type === 'citations') {
            accCitations = ev.citations;
            setStreamingCitations(ev.citations);
            setDrawerCitations(ev.citations);
            setSelectedCitationId(ev.citations[0]?.citation_id ?? null);
          } else if (ev.type === 'done') {
            finalConvId = ev.conversation_id;
            finalPeakBadge = ev.peak_badge || null;
            if (ev.used_tools) accUsedTools = ev.used_tools;
            if (ev.steps && ev.steps.length > 0) accSteps = ev.steps;
            accFallbackReason = ev.fallback_reason ?? null;
          } else if (ev.type === 'error') {
            hadError = true;
            setErrorState({
              kind: ev.code === 'quota_exceeded' ? 'quota' : 'error',
              message: ev.message,
            });
          }
        },
        controller.signal
      );

      if (userAbortedRef.current) {
        return;
      }

      if (!hadError && accText) {
        const assistantMsg: ConversationMessage = {
          id: `local-a-${Date.now()}`,
          role: 'assistant',
          content: accText,
          created_at: new Date().toISOString(),
          citations: accCitations,
          used_tools: accUsedTools,
          peak_badge: finalPeakBadge,
          metrics: accMetrics,
          errors: accErrors,
          steps: accSteps,
          fallback_reason: accFallbackReason,
        };
        setMessages((prev) => [...prev, assistantMsg]);
        if (finalConvId) {
          setActiveConversationId(finalConvId);
        }
        await refreshConversations(token);
      } else if (!hadError && !accText) {
        setErrorState({
          kind: 'error',
          message: 'The assistant returned an empty response. Please try again.',
        });
      }
    } catch (err) {
      if (userAbortedRef.current || (err instanceof Error && err.name === 'AbortError')) {
        return;
      }
      if (err instanceof ApiError && err.status === 401) {
        clearSessionState();
        setAuthError('Your session expired. Please sign in again.');
        return;
      }
      if (!hadError) {
        const isQuota = err instanceof ApiError && err.status === 429;
        setErrorState({
          kind: isQuota ? 'quota' : 'error',
          message: err instanceof Error ? err.message : 'Streaming request failed',
        });
      }
    } finally {
      setStreaming(false);
      setActiveStep(null);
      setStreamingSteps([]);
      abortRef.current = null;
    }
  };

  if (!token || !user) {
    return <LoginScreen onLogin={handleLogin} loading={authLoading} error={authError} />;
  }

  return (
    <div className="h-screen overflow-hidden flex flex-col lg:grid lg:grid-cols-[260px_minmax(0,1fr)_320px]">
      {/* Mobile Header Bar */}
      <header className="lg:hidden shrink-0 flex items-center justify-between gap-gutter-sm px-gutter-md py-gutter-sm bg-light-surface-container-low border-b border-light-outline-variant">
        <button
          type="button"
          onClick={() => setMobileChatsOpen(true)}
          aria-label="Open chats"
          className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface font-label text-label-sm"
        >
          <span className="material-symbols-outlined text-title-md select-none" aria-hidden="true">
            menu
          </span>
          <span>Chats</span>
        </button>

        <span className="font-headline text-title-md text-light-on-surface">OpsCopilot</span>

        <button
          type="button"
          onClick={() => setMobileSourcesOpen(true)}
          aria-label="Open sources"
          className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface font-label text-label-sm tabular-nums"
        >
          <span className="material-symbols-outlined text-title-md select-none" aria-hidden="true">
            menu_book
          </span>
          <span>{drawerCitations.length}</span>
        </button>
      </header>

      {/* Desktop Sidebar */}
      <div className="hidden lg:block lg:h-full lg:min-h-0">
        <Sidebar
          user={user}
          activeConversationId={activeConversationId}
          conversations={conversations}
          onNewChat={handleNewChat}
          onSelectConversation={(id) => void handleSelectConversation(id)}
          onLogout={handleLogout}
        />
      </div>

      {/* Mobile Sidebar Slide-Over */}
      {mobileChatsOpen && (
        <div className="lg:hidden fixed inset-0 z-40 flex">
          <button
            type="button"
            aria-label="Close chats backdrop"
            className="fixed inset-0 bg-black/30"
            onClick={() => setMobileChatsOpen(false)}
          />
          <div className="relative z-50 w-72 max-w-[85vw] h-full shadow-lg">
            <Sidebar
              user={user}
              activeConversationId={activeConversationId}
              conversations={conversations}
              onNewChat={handleNewChat}
              onSelectConversation={(id) => void handleSelectConversation(id)}
              onLogout={handleLogout}
              onCloseMobile={() => setMobileChatsOpen(false)}
            />
          </div>
        </div>
      )}

      <div className="flex-1 min-h-0 overflow-hidden">
        <ChatWorkspace
          messages={messages}
          streaming={streaming}
          activeStep={activeStep}
          streamingSteps={streamingSteps}
          streamingText={streamingText}
          streamingCitations={streamingCitations}
          streamingMetrics={streamingMetrics}
          streamingErrors={streamingErrors}
          errorState={errorState}
          onDismissError={() => setErrorState(null)}
          onSendMessage={handleSendMessage}
          onStopStreaming={handleStopStreaming}
          onSelectCitation={(id, cites) => {
            setDrawerCitations(cites);
            setSelectedCitationId(id);
            if (window.innerWidth < 1024) {
              setMobileSourcesOpen(true);
            }
          }}
        />
      </div>

      {/* Desktop Sources Drawer */}
      <div className="hidden lg:block lg:h-full lg:min-h-0">
        <SourcesDrawer
          citations={drawerCitations}
          selectedCitationId={selectedCitationId}
          onSelectCitation={(id) => setSelectedCitationId(id)}
        />
      </div>

      {/* Mobile Sources Slide-Over */}
      {mobileSourcesOpen && (
        <div className="lg:hidden fixed inset-0 z-40 flex justify-end">
          <button
            type="button"
            aria-label="Close sources backdrop"
            className="fixed inset-0 bg-black/30"
            onClick={() => setMobileSourcesOpen(false)}
          />
          <div className="relative z-50 w-80 max-w-[90vw] h-full shadow-lg">
            <SourcesDrawer
              citations={drawerCitations}
              selectedCitationId={selectedCitationId}
              onSelectCitation={(id) => setSelectedCitationId(id)}
              onCloseMobile={() => setMobileSourcesOpen(false)}
            />
          </div>
        </div>
      )}
    </div>
  );
}

export default App;
