import { useCallback, useEffect, useRef, useState } from 'react';
import { ChatWorkspace } from './components/ChatWorkspace';
import { DocumentLibrary } from './components/DocumentLibrary';
import { LoginScreen } from './components/LoginScreen';
import { ObservabilityDashboard } from './components/ObservabilityDashboard';
import { Sidebar, type ActiveView } from './components/Sidebar';
import { SourcesDrawer } from './components/SourcesDrawer';
import {
  fetchConversationDetail,
  fetchConversations,
  fetchCurrentUser,
  fetchDocuments,
  fetchObservabilitySummary,
  loadSampleWorkspace,
  login,
  streamChat,
  uploadDocument,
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
  DocumentListResponse,
  ObservabilitySummary,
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

  const [activeView, setActiveView] = useState<ActiveView>('chat');
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);

  const [drawerCitations, setDrawerCitations] = useState<Citation[]>([]);
  const [selectedCitationId, setSelectedCitationId] = useState<number | null>(null);

  const [streaming, setStreaming] = useState(false);
  const [activeStep, setActiveStep] = useState<AgentStep | null>(null);
  const [streamingText, setStreamingText] = useState('');
  const [streamingCitations, setStreamingCitations] = useState<Citation[]>([]);
  const [streamingMetrics, setStreamingMetrics] = useState<ServiceMetricsQueryResult | null>(null);
  const [streamingErrors, setStreamingErrors] = useState<ServiceErrorRecord[]>([]);
  const [quotaError, setQuotaError] = useState<string | null>(null);

  const [docsData, setDocsData] = useState<DocumentListResponse | null>(null);
  const [docsLoading, setDocsLoading] = useState(false);
  const [docsUploading, setDocsUploading] = useState(false);
  const [docsError, setDocsError] = useState<string | null>(null);

  const [obsSummary, setObsSummary] = useState<ObservabilitySummary | null>(null);
  const [obsLoading, setObsLoading] = useState(false);
  const [loadingSample, setLoadingSample] = useState(false);

  const abortRef = useRef<AbortController | null>(null);

  const refreshConversations = useCallback(async (tok: string) => {
    const list = await fetchConversations(tok);
    setConversations(list);
    return list;
  }, []);

  const refreshDocuments = useCallback(async (tok: string) => {
    setDocsLoading(true);
    setDocsError(null);
    try {
      const res = await fetchDocuments(tok);
      setDocsData(res);
    } catch (err) {
      setDocsError(err instanceof Error ? err.message : 'Failed to load documents');
    } finally {
      setDocsLoading(false);
    }
  }, []);

  const refreshObservability = useCallback(async (tok: string) => {
    setObsLoading(true);
    try {
      const res = await fetchObservabilitySummary(tok);
      setObsSummary(res);
    } finally {
      setObsLoading(false);
    }
  }, []);

  const handleSelectConversation = useCallback(
    async (id: string, tokOverride?: string) => {
      const tok = tokOverride ?? token;
      if (!tok) return;
      setActiveView('chat');
      setActiveConversationId(id);
      const detail = await fetchConversationDetail(tok, id);
      setMessages(detail.messages);
      const lastAssistant = [...detail.messages].reverse().find((m) => m.role === 'assistant');
      const cites = lastAssistant?.citations ?? [];
      setDrawerCitations(cites);
      setSelectedCitationId(cites[0]?.citation_id ?? null);
    },
    [token]
  );

  useEffect(() => {
    if (!token) return;
    void (async () => {
      try {
        const list = await refreshConversations(token);
        if (list.length > 0 && !activeConversationId) {
          await handleSelectConversation(list[0].id, token);
        }
      } catch {
        // Token expired or backend offline
      }
    })();
  }, [token, activeConversationId, refreshConversations, handleSelectConversation]);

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
    abortRef.current?.abort();
    void signOutFirebase();
    localStorage.removeItem(STORAGE_TOKEN_KEY);
    localStorage.removeItem(STORAGE_USER_KEY);
    setToken(null);
    setUser(null);
    setConversations([]);
    setMessages([]);
    setActiveConversationId(null);
    setDrawerCitations([]);
  };

  const handleNewChat = () => {
    setActiveView('chat');
    setActiveConversationId(null);
    setMessages([]);
    setDrawerCitations([]);
    setSelectedCitationId(null);
    setQuotaError(null);
  };

  const handleSelectView = (view: ActiveView) => {
    setActiveView(view);
    if (!token) return;
    if (view === 'documents') {
      void refreshDocuments(token);
    } else if (view === 'observability') {
      void refreshObservability(token);
    }
  };

  const handleLoadSample = async () => {
    if (!token) return;
    setLoadingSample(true);
    try {
      await loadSampleWorkspace(token);
      const list = await refreshConversations(token);
      if (list.length > 0) {
        await handleSelectConversation(list[0].id, token);
      }
      if (activeView === 'documents') {
        await refreshDocuments(token);
      } else if (activeView === 'observability') {
        await refreshObservability(token);
      }
    } finally {
      setLoadingSample(false);
    }
  };

  const handleUpload = async (file: File, roles: Role[]) => {
    if (!token) return;
    setDocsUploading(true);
    setDocsError(null);
    try {
      await uploadDocument(token, file, roles);
      await refreshDocuments(token);
    } catch (err) {
      setDocsError(err instanceof Error ? err.message : 'Upload failed');
    } finally {
      setDocsUploading(false);
    }
  };

  const handleSendMessage = async (query: string) => {
    if (!token) return;
    setQuotaError(null);
    setActiveView('chat');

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
    setStreamingText('');
    setStreamingCitations([]);
    setStreamingMetrics(null);
    setStreamingErrors([]);

    let accText = '';
    let accCitations: Citation[] = [];
    let accMetrics: ServiceMetricsQueryResult | null = null;
    let accErrors: ServiceErrorRecord[] = [];
    let finalConvId = activeConversationId;
    let finalPeakBadge: string | null = null;
    let hadError = false;

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamChat(
        token,
        { query, conversation_id: activeConversationId, hours: 24 },
        (ev) => {
          if (ev.type === 'status') {
            setActiveStep(ev.step);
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
            finalPeakBadge = ev.peak_badge;
          } else if (ev.type === 'error') {
            hadError = true;
            setQuotaError(ev.message);
          }
        },
        controller.signal
      );

      if (!hadError && accText) {
        const assistantMsg: ConversationMessage = {
          id: `local-a-${Date.now()}`,
          role: 'assistant',
          content: accText,
          created_at: new Date().toISOString(),
          citations: accCitations,
          used_tools: ['query_service_metrics', 'fetch_recent_errors'],
          peak_badge: finalPeakBadge,
          metrics: accMetrics,
          errors: accErrors,
        };
        setMessages((prev) => [...prev, assistantMsg]);
        if (finalConvId) {
          setActiveConversationId(finalConvId);
        }
        await refreshConversations(token);
      }
    } catch (err) {
      if (!hadError) {
        setQuotaError(err instanceof Error ? err.message : 'Streaming request failed');
      }
    } finally {
      setStreaming(false);
      setActiveStep(null);
      abortRef.current = null;
    }
  };

  if (!token || !user) {
    return <LoginScreen onLogin={handleLogin} loading={authLoading} error={authError} />;
  }

  return (
    <div
      className={`min-h-screen lg:h-screen lg:overflow-hidden grid grid-cols-1 ${
        activeView === 'chat'
          ? 'lg:grid-cols-[260px_minmax(0,1fr)_320px]'
          : 'lg:grid-cols-[260px_minmax(0,1fr)]'
      }`}
    >
      <Sidebar
        user={user}
        activeView={activeView}
        activeConversationId={activeConversationId}
        conversations={conversations}
        onNewChat={handleNewChat}
        onSelectView={handleSelectView}
        onSelectConversation={(id) => void handleSelectConversation(id)}
        onLoadSampleWorkspace={() => void handleLoadSample()}
        loadingSample={loadingSample}
        onLogout={handleLogout}
      />

      {activeView === 'chat' && (
        <>
          <ChatWorkspace
            messages={messages}
            streaming={streaming}
            activeStep={activeStep}
            streamingText={streamingText}
            streamingCitations={streamingCitations}
            streamingMetrics={streamingMetrics}
            streamingErrors={streamingErrors}
            quotaError={quotaError}
            onDismissQuotaError={() => setQuotaError(null)}
            onSendMessage={handleSendMessage}
            onSelectCitation={(id, cites) => {
              setDrawerCitations(cites);
              setSelectedCitationId(id);
            }}
            onOpenDocuments={() => handleSelectView('documents')}
          />
          <SourcesDrawer
            citations={drawerCitations}
            selectedCitationId={selectedCitationId}
            onSelectCitation={(id) => setSelectedCitationId(id)}
          />
        </>
      )}

      {activeView === 'documents' && (
        <DocumentLibrary
          data={docsData}
          userRole={user.role}
          loading={docsLoading}
          uploading={docsUploading}
          error={docsError}
          onUpload={handleUpload}
        />
      )}

      {activeView === 'observability' && (
        <ObservabilityDashboard
          summary={obsSummary}
          loading={obsLoading}
          onRefresh={() => void refreshObservability(token)}
        />
      )}
    </div>
  );
}

export default App;
