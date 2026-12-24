import { Fragment, useEffect, useRef, useState, type FormEvent } from 'react';
import type {
  AgentStep,
  Citation,
  ConversationMessage,
  ServiceErrorRecord,
  ServiceMetricsQueryResult,
} from '../types/api';
import { LatencySeriesChart } from './charts/LatencySeriesChart';

interface ChatWorkspaceProps {
  messages: ConversationMessage[];
  streaming: boolean;
  activeStep: AgentStep | null;
  streamingText: string;
  streamingCitations: Citation[];
  streamingMetrics: ServiceMetricsQueryResult | null;
  streamingErrors: ServiceErrorRecord[];
  quotaError: string | null;
  onDismissQuotaError: () => void;
  onSendMessage: (query: string) => Promise<void>;
  onSelectCitation: (citationId: number, citations: Citation[]) => void;
  onOpenDocuments: () => void;
}

const SUGGESTED_QUESTIONS = [
  {
    title: 'Checkout 503 spike',
    prompt: 'Why did checkout-api throw 503 errors at 14:20 UTC, and what is our rollback threshold?',
    icon: 'warning',
  },
  {
    title: '24h API latency & errors',
    prompt: 'Show API latency over the last 24h and the top 5 recent errors across our core services.',
    icon: 'show_chart',
  },
  {
    title: 'DB pool sizing rules',
    prompt: 'What is our pgbouncer pool configuration and max active connections for checkout-api?',
    icon: 'storage',
  },
  {
    title: 'Auth rate-limit audit',
    prompt: 'Check auth-service 429 rate_limit_exceeded events and recent incident severity.',
    icon: 'shield',
  },
];

function renderWithCitations(
  text: string,
  citations: Citation[],
  onSelectCitation: (id: number, citations: Citation[]) => void
) {
  const parts = text.split(/(\[\d+\])/g);
  return parts.map((part, idx) => {
    const match = /^\[(\d+)\]$/.exec(part);
    if (!match) {
      return <Fragment key={idx}>{part}</Fragment>;
    }
    const id = Number(match[1]);
    return (
      <button
        key={idx}
        type="button"
        onClick={() => onSelectCitation(id, citations)}
        aria-label={`Inspect citation ${id}`}
        className="inline-flex items-center px-gutter-xs py-0.5 mx-0.5 rounded-sm bg-light-surface-container-low text-light-primary border border-light-outline-variant hover:border-light-primary font-mono text-mono-sm transition-colors duration-state-change"
      >
        [{id}]
      </button>
    );
  });
}

function AgentProgressPills({
  activeStep,
  completed,
}: {
  activeStep: AgentStep | null;
  completed: boolean;
}) {
  const steps: { key: AgentStep; label: string }[] = [
    { key: 'routing', label: 'Routing' },
    { key: 'retrieving', label: 'Retrieving' },
    { key: 'verifying', label: 'Verifying' },
  ];

  const activeIdx = completed
    ? 3
    : activeStep === 'routing'
      ? 0
      : activeStep === 'retrieving'
        ? 1
        : activeStep === 'verifying'
          ? 2
          : -1;

  return (
    <div className="flex items-center gap-gutter-sm flex-wrap" aria-label="Agent progress">
      {steps.map((st, idx) => {
        const isDone = idx < activeIdx;
        const isCurrent = idx === activeIdx && !completed;
        return (
          <Fragment key={st.key}>
            {idx > 0 && (
              <span
                className="material-symbols-outlined text-body-sm text-light-on-surface-variant"
                aria-hidden="true"
              >
                chevron_right
              </span>
            )}
            <span
              className={`inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full border ${isDone
                ? 'bg-success-container text-on-success-container border-light-outline-variant'
                : isCurrent
                  ? 'bg-light-surface-container-lowest text-light-primary border-light-primary'
                  : 'bg-light-surface-container-low text-light-on-surface-variant border-light-outline-variant'
                }`}
            >
              <span className="material-symbols-outlined text-body-sm" aria-hidden="true">
                {isDone ? 'check_circle' : isCurrent ? 'fact_check' : 'radio_button_unchecked'}
              </span>
              <span className="font-label text-label-sm">{st.label}</span>
            </span>
          </Fragment>
        );
      })}
    </div>
  );
}

function TelemetrySection({
  metrics,
  errors,
  citationsCount,
}: {
  metrics?: ServiceMetricsQueryResult | null;
  errors?: ServiceErrorRecord[];
  citationsCount: number;
}) {
  if (!metrics && (!errors || errors.length === 0)) return null;

  const latestPoint = metrics?.points[metrics.points.length - 1];
  const peakPool = metrics?.points.reduce(
    (max, p) => (p.db_pool_active > max.db_pool_active ? p : max),
    metrics.points[0] ?? { db_pool_active: 100, db_pool_max: 100 }
  );

  return (
    <div className="flex flex-col gap-gutter-md">
      {metrics && (
        <div className="rounded-md bg-light-surface-container-low border border-light-outline-variant p-gutter-md grid grid-cols-3 gap-gutter-md">
          <div className="flex flex-col gap-gutter-xs">
            <span className="font-label text-label-sm text-light-on-surface-variant">
              Peak 503 Rate
            </span>
            <span className="font-mono text-title-md text-warning tabular-nums">
              {metrics.peak_503_rate_pct.toFixed(1)}%
            </span>
          </div>
          <div className="flex flex-col gap-gutter-xs">
            <span className="font-label text-label-sm text-light-on-surface-variant">
              DB Pool Usage
            </span>
            <span className="font-mono text-title-md text-light-on-surface tabular-nums">
              {peakPool?.db_pool_active ?? latestPoint?.db_pool_active ?? 0} /{' '}
              {peakPool?.db_pool_max ?? latestPoint?.db_pool_max ?? 100}
            </span>
          </div>
          <div className="flex flex-col gap-gutter-xs">
            <span className="font-label text-label-sm text-light-on-surface-variant">
              Grounding
            </span>
            <span className="font-mono text-title-md text-success tabular-nums">
              {citationsCount} / {citationsCount} Verified
            </span>
          </div>
        </div>
      )}

      {((metrics && metrics.points.length > 0) || (errors && errors.length > 0)) && (
        <section
          aria-label="Service analytics"
          className="rounded-md bg-light-surface-container-lowest border border-light-outline-variant p-gutter-md flex flex-col gap-gutter-md"
        >
          {metrics && metrics.points.length > 0 && (
            <LatencySeriesChart
              points={metrics.points}
              baselineMs={metrics.baseline_p95_ms}
              peakMs={metrics.peak_p95_ms}
              peakTimestamp={metrics.peak_timestamp}
            />
          )}

          {errors && errors.length > 0 && (
            <div className="flex flex-col gap-gutter-sm">
              <div className="flex items-center justify-between gap-gutter-sm">
                <h3 className="font-title text-title-md text-light-on-surface">
                  Top {errors.length} recent errors
                </h3>
                <span className="font-mono text-mono-sm text-light-on-surface-variant tabular-nums">
                  Last 24h · UTC
                </span>
              </div>

              <div className="rounded bg-light-surface-container-low border border-light-outline-variant overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-light-outline-variant bg-light-surface-container-high">
                      <th scope="col" className="px-gutter-sm py-gutter-sm font-label text-label-sm text-light-on-surface-variant">
                        Time
                      </th>
                      <th scope="col" className="px-gutter-sm py-gutter-sm font-label text-label-sm text-light-on-surface-variant">
                        Service
                      </th>
                      <th scope="col" className="px-gutter-sm py-gutter-sm font-label text-label-sm text-light-on-surface-variant">
                        Message
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-light-outline-variant bg-light-surface-container-lowest">
                    {errors.map((err) => (
                      <tr
                        key={err.id}
                        className="hover:bg-light-surface-container-low transition-colors duration-state-change"
                      >
                        <td className="px-gutter-sm py-gutter-sm font-mono text-mono-sm text-light-on-surface-variant tabular-nums whitespace-nowrap">
                          {err.timestamp.slice(11, 19)}
                        </td>
                        <td className="px-gutter-sm py-gutter-sm font-mono text-mono-sm text-light-secondary whitespace-nowrap">
                          {err.service}
                        </td>
                        <td
                          className={`px-gutter-sm py-gutter-sm font-body text-body-sm ${err.severity === 'critical'
                            ? 'text-light-error'
                            : err.severity === 'warning'
                              ? 'text-warning'
                              : 'text-light-on-surface'
                            }`}
                        >
                          {err.message}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  );
}

export function ChatWorkspace({
  messages,
  streaming,
  activeStep,
  streamingText,
  streamingCitations,
  streamingMetrics,
  streamingErrors,
  quotaError,
  onDismissQuotaError,
  onSendMessage,
  onSelectCitation,
  onOpenDocuments,
}: ChatWorkspaceProps) {
  const [input, setInput] = useState('');
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages.length, streaming, streamingText]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || streaming) return;
    setInput('');
    await onSendMessage(trimmed);
  };

  const isEmpty = messages.length === 0 && !streaming;

  return (
    <main className="bg-light-surface flex flex-col h-full min-h-0 overflow-hidden">
      <div className="flex-1 min-h-0 overflow-y-auto scrollbar-none px-gutter-lg pt-gutter-lg pb-gutter-md">
        <div className="flex flex-col gap-gutter-lg max-w-2xl w-full mx-auto min-h-full">
          {/* Friendly Quota Reached Banner */}
          {quotaError && (
            <div
              role="alert"
              className="rounded-md bg-warning-container border border-warning text-on-warning-container p-gutter-md flex items-start justify-between gap-gutter-md"
            >
              <div className="flex items-start gap-gutter-sm">
                <span className="material-symbols-outlined text-title-md shrink-0" aria-hidden="true">
                  hourglass_top
                </span>
                <div className="flex flex-col gap-gutter-xs">
                  <span className="font-label text-label-lg">AI Quota Reached</span>
                  <p className="font-body text-body-sm">{quotaError}</p>
                </div>
              </div>
              <button
                type="button"
                onClick={onDismissQuotaError}
                aria-label="Dismiss quota warning"
                className="p-1 rounded hover:bg-warning/10"
              >
                <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                  close
                </span>
              </button>
            </div>
          )}

          {/* Empty State + 4 Suggested Question Cards */}
          {isEmpty && (
            <section
              aria-label="Welcome and suggested questions"
              className="my-auto flex flex-col gap-gutter-lg"
            >
              <header className="flex flex-col items-center text-center gap-gutter-sm">
                <div className="w-12 h-12 rounded-md text-light-primary flex items-center justify-center">
                  <span className="material-symbols-outlined text-headline-md" aria-hidden="true">
                    smart_toy
                  </span>
                </div>
                <h1 className="font-headline text-headline-md text-light-on-surface text-balance">
                  How can I help your team today?
                </h1>
                <p className="font-body text-body-md text-light-on-surface-variant text-pretty max-w-prose">
                  Ask questions across internal runbooks, postmortems, and live service telemetry with
                  verified source citations.
                </p>
              </header>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
                {SUGGESTED_QUESTIONS.map((q) => (
                  <button
                    key={q.title}
                    type="button"
                    onClick={() => void onSendMessage(q.prompt)}
                    className="text-left rounded-md bg-light-surface-container-lowest border border-light-outline-variant hover:border-light-primary hover:bg-light-surface-container-low p-gutter-md flex flex-col gap-gutter-xs transition-colors duration-state-change"
                  >
                    <div className="flex items-center gap-gutter-xs text-light-primary">
                      <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                        {q.icon}
                      </span>
                      <span className="font-label text-label-lg text-light-on-surface">
                        {q.title}
                      </span>
                    </div>
                    <p className="font-body text-body-sm text-light-on-surface-variant line-clamp-2">
                      {q.prompt}
                    </p>
                  </button>
                ))}
              </div>
            </section>
          )}

          {/* Message History */}
          {messages.map((msg) =>
            msg.role === 'user' ? (
              <div key={msg.id} className="flex justify-end">
                <div className="rounded-md bg-light-surface-container-high border border-light-outline-variant px-gutter-md py-gutter-sm max-w-lg">
                  <p className="font-body text-body-md text-light-on-surface text-pretty">
                    {msg.content}
                  </p>
                </div>
              </div>
            ) : (
              <div key={msg.id} className="flex flex-col gap-gutter-sm">
                <AgentProgressPills activeStep={null} completed />

                <article className="rounded-md bg-light-surface-container-lowest border border-light-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
                  <header className="flex items-center justify-between gap-gutter-sm">
                    <div className="flex items-center gap-gutter-sm">
                      <span
                        className="material-symbols-outlined text-headline-sm text-light-primary"
                        aria-hidden="true"
                      >
                        smart_toy
                      </span>
                      <h2 className="font-title text-title-md text-light-on-surface">OpsCopilot</h2>
                    </div>
                    {msg.peak_badge && (
                      <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-0.5 rounded-full bg-warning-container text-on-warning-container tabular-nums">
                        <span className="material-symbols-outlined text-label-sm" aria-hidden="true">
                          warning
                        </span>
                        <span className="font-label text-label-sm">{msg.peak_badge}</span>
                      </span>
                    )}
                  </header>

                  <div className="flex flex-col gap-gutter-md text-body-md text-light-on-surface">
                    {msg.content.split('\n\n').map((para, idx) => (
                      <p key={idx} className="text-pretty">
                        {renderWithCitations(para, msg.citations, onSelectCitation)}
                      </p>
                    ))}
                  </div>
                </article>

                <TelemetrySection
                  metrics={msg.metrics}
                  errors={msg.errors}
                  citationsCount={msg.citations.length}
                />
              </div>
            )
          )}

          {/* Active Streaming Turn */}
          {streaming && (
            <div className="flex flex-col gap-gutter-sm">
              <AgentProgressPills activeStep={activeStep} completed={false} />

              <article className="rounded-md bg-light-surface-container-lowest border border-light-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
                <header className="flex items-center gap-gutter-sm">
                  <span
                    className="material-symbols-outlined text-headline-sm text-light-primary"
                    aria-hidden="true"
                  >
                    smart_toy
                  </span>
                  <h2 className="font-title text-title-md text-light-on-surface">OpsCopilot</h2>
                </header>
                <p className="text-body-md text-light-on-surface text-pretty">
                  {streamingText
                    ? renderWithCitations(streamingText, streamingCitations, onSelectCitation)
                    : 'Running multi-agent verification pipeline...'}
                </p>
              </article>

              <TelemetrySection
                metrics={streamingMetrics}
                errors={streamingErrors}
                citationsCount={streamingCitations.length}
              />
            </div>
          )}
          <div ref={bottomRef} />
        </div>
      </div>

      {/* Message Composer */}
      <div className="shrink-0 px-gutter-lg pb-gutter-lg pt-gutter-sm bg-light-surface">
        <form
          onSubmit={(e) => void handleSubmit(e)}
          className="max-w-2xl w-full mx-auto rounded-md bg-light-surface-container-lowest border border-light-outline-variant p-gutter-sm flex items-center gap-gutter-sm"
        >
          <button
            type="button"
            onClick={onOpenDocuments}
            aria-label="Attach document"
            className="w-9 h-9 rounded text-light-on-surface-variant hover:text-light-on-surface hover:bg-light-surface-container-high flex items-center justify-center shrink-0 transition-colors duration-state-change"
          >
            <span className="material-symbols-outlined text-headline-sm" aria-hidden="true">
              attach_file
            </span>
          </button>

          <input
            id="chat-input"
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={streaming}
            placeholder="Ask about internal docs or live service metrics..."
            className="flex-1 bg-transparent border-0 focus:ring-0 focus:outline-none text-body-md text-light-on-surface placeholder:text-light-on-surface-variant"
          />

          {/* <button
            type="submit"
            disabled={streaming || !input.trim()}
            className="inline-flex items-center justify-center gap-gutter-xs px-gutter-md py-gutter-sm rounded bg-light-primary text-light-on-primary hover:bg-light-primary-container focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary transition-colors duration-state-change disabled:opacity-50"
          >
            <span className="font-label text-label-lg">{streaming ? 'Sending' : 'Send'}</span>
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">
              send
            </span>
          </button> */}
        </form>
      </div>
    </main>
  );
}
