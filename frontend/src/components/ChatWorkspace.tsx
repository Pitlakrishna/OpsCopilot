import { Fragment, useEffect, useRef, useState, type FormEvent } from 'react';
import type {
  AgentStep,
  ConversationMessage,
  LokiLogEntry,
  ServiceErrorRecord,
} from '../types/api';

export interface ChatErrorState {
  kind: 'quota' | 'error';
  message: string;
}

interface ChatWorkspaceProps {
  messages: ConversationMessage[];
  streaming: boolean;
  activeStep: AgentStep | null;
  streamingSteps: AgentStep[];
  streamingText: string;
  streamingErrors: ServiceErrorRecord[];
  streamingLogs: LokiLogEntry[];
  errorState: ChatErrorState | null;
  onDismissError: () => void;
  onSendMessage: (query: string) => Promise<void>;
  onStopStreaming: () => void;
}

const SUGGESTED_QUESTIONS = [
  {
    title: 'Latest application logs',
    prompt: 'Show the latest logs for soft-drink-portal',
    icon: 'receipt_long',
  },
  {
    title: 'Recent error logs',
    prompt: 'Show recent error logs for soft-drink-portal',
    icon: 'error',
  },
  {
    title: 'Warning & timeout logs',
    prompt: 'Check warning logs for soft-drink-portal in the last 24h',
    icon: 'warning',
  },
  {
    title: 'API traffic summary',
    prompt: 'Summarize recent API request logs from Grafana Loki',
    icon: 'analytics',
  },
];

function formatTimestampShort(ts: string): string {
  if (!ts) return '—';
  if (ts.length >= 19 && ts.includes('T')) {
    return ts.slice(11, 19);
  }
  const d = new Date(ts);
  if (!Number.isNaN(d.getTime())) {
    return d.toISOString().slice(11, 19);
  }
  return ts;
}

function renderInlineFormatting(text: string, keyPrefix: string) {
  // Strip inline [n] citation markers and tokenize `code` and **bold** safely without innerHTML
  const cleaned = text.replace(/\s*\[\d+\]/g, '');
  const tokens = cleaned.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return tokens.map((tok, idx) => {
    const key = `${keyPrefix}-${idx}`;
    if (tok.startsWith('`') && tok.endsWith('`') && tok.length >= 2) {
      return (
        <code
          key={key}
          className="px-1 py-0.5 rounded bg-light-surface-container-low border border-light-outline-variant font-mono text-mono-sm break-words [overflow-wrap:anywhere]"
        >
          {tok.slice(1, -1)}
        </code>
      );
    }
    if (tok.startsWith('**') && tok.endsWith('**') && tok.length >= 4) {
      return (
        <strong key={key} className="font-semibold text-light-on-surface">
          {tok.slice(2, -2)}
        </strong>
      );
    }
    return <Fragment key={key}>{tok}</Fragment>;
  });
}

function renderMessageContent(text: string) {
  const blocks = text.split(/\n{2,}/).filter((b) => b.trim().length > 0);
  return blocks.map((block, bIdx) => {
    const lines = block.split('\n');
    const isBulletList = lines.every((l) => /^\s*[-*]\s+/.test(l));
    if (isBulletList) {
      return (
        <ul key={`b-${bIdx}`} className="list-disc pl-5 flex flex-col gap-1">
          {lines.map((line, lIdx) => (
            <li key={`li-${bIdx}-${lIdx}`} className="text-pretty break-words [overflow-wrap:anywhere]">
              {renderInlineFormatting(line.replace(/^\s*[-*]\s+/, ''), `ul-${bIdx}-${lIdx}`)}
            </li>
          ))}
        </ul>
      );
    }
    return (
      <p key={`p-${bIdx}`} className="text-pretty break-words [overflow-wrap:anywhere]">
        {lines.map((line, lIdx) => (
          <Fragment key={`ln-${bIdx}-${lIdx}`}>
            {lIdx > 0 && <br />}
            {renderInlineFormatting(line, `p-${bIdx}-${lIdx}`)}
          </Fragment>
        ))}
      </p>
    );
  });
}

function AgentProgressPills({
  activeStep,
  completedSteps,
  completed,
  fallbackReason,
}: {
  activeStep: AgentStep | null;
  completedSteps?: AgentStep[];
  completed: boolean;
  fallbackReason?: string | null;
}) {
  const steps: { key: AgentStep; label: string }[] = [
    { key: 'routing', label: 'Routing' },
    { key: 'retrieving', label: 'Retrieving' },
    { key: 'verifying', label: 'Verifying' },
  ];

  const hasExplicitSteps = Array.isArray(completedSteps) && completedSteps.length > 0;
  const activeIdx = activeStep ? steps.findIndex((s) => s.key === activeStep) : -1;

  return (
    <div className="flex items-center gap-gutter-sm flex-wrap" aria-label="Agent progress">
      {steps.map((st, idx) => {
        const isDone = completed
          ? hasExplicitSteps
            ? completedSteps.includes(st.key)
            : fallbackReason === 'rejected'
              ? st.key === 'routing'
              : true
          : hasExplicitSteps
            ? completedSteps.includes(st.key) && st.key !== activeStep
            : idx < activeIdx;
        const isCurrent = !completed && st.key === activeStep;
        return (
          <Fragment key={st.key}>
            {idx > 0 && (
              <span
                className="material-symbols-outlined text-body-sm text-light-on-surface-variant select-none"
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
              <span className="material-symbols-outlined text-body-sm select-none" aria-hidden="true">
                {isDone ? 'check_circle' : isCurrent ? 'fact_check' : 'radio_button_unchecked'}
              </span>
              <span className="font-label text-label-sm">{st.label}</span>
            </span>
          </Fragment>
        );
      })}
      {completed && fallbackReason === 'rejected' && (
        <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full border bg-warning-container text-on-warning-container border-warning font-label text-label-sm">
          Guardrail / Refused
        </span>
      )}
    </div>
  );
}

function levelBadgeClass(level: string): string {
  const lvl = (level || 'info').toLowerCase();
  if (lvl === 'critical' || lvl === 'error') {
    return 'bg-red-50 text-light-error border-red-200';
  }
  if (lvl === 'warning' || lvl === 'warn') {
    return 'bg-warning-container text-on-warning-container border-warning';
  }
  if (lvl === 'debug') {
    return 'bg-light-surface-container-high text-light-on-surface-variant border-light-outline-variant';
  }
  return 'bg-light-surface-container-low text-light-primary border-light-outline-variant';
}

function TelemetrySection({
  errors,
  logs,
}: {
  errors?: ServiceErrorRecord[];
  logs?: LokiLogEntry[];
}) {
  const hasLogs = Boolean(logs && logs.length > 0);
  const hasErrors = Boolean(errors && errors.length > 0);
  if (!hasErrors && !hasLogs) return null;

  return (
    <section
      aria-label="Logs and errors"
      className="rounded-md bg-light-surface-container-lowest border border-light-outline-variant p-gutter-md flex flex-col gap-gutter-md"
    >
      {hasLogs && logs && (
            <div className="flex flex-col gap-gutter-sm">
              <div className="flex items-center justify-between gap-gutter-sm flex-wrap">
                <h3 className="font-title text-title-md text-light-on-surface">
                  Live Loki logs ({logs.length})
                </h3>
                <span className="font-mono text-mono-sm text-light-on-surface-variant tabular-nums">
                  {logs[0].service} · Latest first
                </span>
              </div>

              <div className="rounded bg-light-surface-container-low border border-light-outline-variant overflow-x-auto max-h-96 overflow-y-auto">
                <table className="w-full text-left border-collapse">
                  <thead className="sticky top-0 z-10">
                    <tr className="border-b border-light-outline-variant bg-light-surface-container-high">
                      <th scope="col" className="px-gutter-sm py-gutter-sm font-label text-label-sm text-light-on-surface-variant whitespace-nowrap">
                        Time
                      </th>
                      <th scope="col" className="px-gutter-sm py-gutter-sm font-label text-label-sm text-light-on-surface-variant whitespace-nowrap">
                        Level
                      </th>
                      <th scope="col" className="px-gutter-sm py-gutter-sm font-label text-label-sm text-light-on-surface-variant whitespace-nowrap">
                        Service
                      </th>
                      <th scope="col" className="px-gutter-sm py-gutter-sm font-label text-label-sm text-light-on-surface-variant whitespace-nowrap">
                        Status
                      </th>
                      <th scope="col" className="px-gutter-sm py-gutter-sm font-label text-label-sm text-light-on-surface-variant">
                        Message
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-light-outline-variant bg-light-surface-container-lowest">
                    {logs.map((entry, idx) => (
                      <tr
                        key={`${entry.timestamp}-${idx}`}
                        className="hover:bg-light-surface-container-low transition-colors duration-state-change"
                      >
                        <td className="px-gutter-sm py-gutter-sm font-mono text-mono-sm text-light-on-surface-variant tabular-nums whitespace-nowrap">
                          {formatTimestampShort(entry.timestamp)}
                        </td>
                        <td className="px-gutter-sm py-gutter-sm whitespace-nowrap">
                          <span
                            className={`inline-flex items-center px-gutter-xs py-0.5 rounded border font-mono text-mono-sm uppercase ${levelBadgeClass(entry.level)}`}
                          >
                            {entry.level}
                          </span>
                        </td>
                        <td className="px-gutter-sm py-gutter-sm font-mono text-mono-sm text-light-secondary whitespace-nowrap">
                          {entry.service}
                        </td>
                        <td className="px-gutter-sm py-gutter-sm font-mono text-mono-sm text-light-on-surface-variant tabular-nums whitespace-nowrap">
                          {entry.status_code ?? '—'}
                        </td>
                        <td className="px-gutter-sm py-gutter-sm font-body text-body-sm text-light-on-surface break-words [overflow-wrap:anywhere]">
                          {entry.message}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {hasErrors && errors && (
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
                          {formatTimestampShort(err.timestamp)}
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
  );
}

export function ChatWorkspace({
  messages,
  streaming,
  activeStep,
  streamingSteps,
  streamingText,
  streamingErrors,
  streamingLogs,
  errorState,
  onDismissError,
  onSendMessage,
  onStopStreaming,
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
        <div className="flex flex-col gap-gutter-lg max-w-4xl w-full mx-auto min-h-full">
          {/* Error / Quota Banner */}
          {errorState && (
            <div
              role="alert"
              className={`rounded-md border p-gutter-md flex items-start justify-between gap-gutter-md ${
                errorState.kind === 'quota'
                  ? 'bg-warning-container border-warning text-on-warning-container'
                  : 'bg-light-error-container border-light-error text-light-on-error-container'
              }`}
            >
              <div className="flex items-start gap-gutter-sm min-w-0">
                <span className="material-symbols-outlined text-title-md shrink-0 select-none" aria-hidden="true">
                  {errorState.kind === 'quota' ? 'hourglass_top' : 'error'}
                </span>
                <div className="flex flex-col gap-gutter-xs min-w-0">
                  <span className="font-label text-label-lg">
                    {errorState.kind === 'quota' ? 'AI Quota Reached' : 'Request Failed'}
                  </span>
                  <p className="font-body text-body-sm break-words [overflow-wrap:anywhere]">
                    {errorState.message}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={onDismissError}
                aria-label="Dismiss error message"
                className="p-1 rounded hover:bg-black/5 shrink-0"
              >
                <span className="material-symbols-outlined text-title-md select-none" aria-hidden="true">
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
                <div className="rounded-md bg-light-surface-container-high border border-light-outline-variant px-gutter-md py-gutter-sm max-w-lg min-w-0">
                  <p className="font-body text-body-md text-light-on-surface text-pretty break-words [overflow-wrap:anywhere]">
                    {msg.content}
                  </p>
                </div>
              </div>
            ) : (
              <div key={msg.id} className="flex flex-col gap-gutter-sm">
                <AgentProgressPills
                  activeStep={null}
                  completedSteps={msg.steps}
                  completed
                  fallbackReason={msg.fallback_reason}
                />

                <article className="rounded-md bg-light-surface-container-lowest border border-light-outline-variant p-gutter-lg flex flex-col gap-gutter-md min-w-0">
                  <header className="flex items-center justify-between gap-gutter-sm">
                    <div className="flex items-center gap-gutter-sm">
                      <span
                        className="material-symbols-outlined text-headline-sm text-light-primary select-none"
                        aria-hidden="true"
                      >
                        smart_toy
                      </span>
                      <h2 className="font-title text-title-md text-light-on-surface">OpsCopilot</h2>
                    </div>
                    {msg.peak_badge && (
                      <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-0.5 rounded-full bg-warning-container text-on-warning-container tabular-nums">
                        <span className="material-symbols-outlined text-label-sm select-none" aria-hidden="true">
                          warning
                        </span>
                        <span className="font-label text-label-sm">{msg.peak_badge}</span>
                      </span>
                    )}
                  </header>

                  <div className="flex flex-col gap-gutter-md text-body-md text-light-on-surface min-w-0">
                    {renderMessageContent(msg.content)}
                  </div>
                </article>

                <TelemetrySection
                  errors={msg.errors}
                  logs={msg.logs}
                />
              </div>
            )
          )}

          {/* Active Streaming Turn */}
          {streaming && (
            <div className="flex flex-col gap-gutter-sm">
              <AgentProgressPills
                activeStep={activeStep}
                completedSteps={streamingSteps}
                completed={false}
              />

              <article className="rounded-md bg-light-surface-container-lowest border border-light-outline-variant p-gutter-lg flex flex-col gap-gutter-md min-w-0">
                <header className="flex items-center justify-between gap-gutter-sm">
                  <div className="flex items-center gap-gutter-sm">
                    <span
                      className="material-symbols-outlined text-headline-sm text-light-primary select-none"
                      aria-hidden="true"
                    >
                      smart_toy
                    </span>
                    <h2 className="font-title text-title-md text-light-on-surface">OpsCopilot</h2>
                  </div>
                  <span className="font-label text-label-sm text-light-on-surface-variant">
                    Thinking...
                  </span>
                </header>
                <div className="flex flex-col gap-gutter-md text-body-md text-light-on-surface min-w-0">
                  {streamingText ? (
                    renderMessageContent(streamingText)
                  ) : (
                    <p className="text-light-on-surface-variant">
                      Running multi-agent verification pipeline...
                    </p>
                  )}
                </div>
              </article>

              <TelemetrySection
                errors={streamingErrors}
                logs={streamingLogs}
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
          className="max-w-4xl w-full mx-auto rounded-md bg-light-surface-container-lowest border border-light-outline-variant p-gutter-sm flex items-center gap-gutter-sm"
        >
          <input
            id="chat-input"
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={streaming}
            placeholder="Ask about live Grafana Loki logs or runbooks..."
            className="flex-1 bg-transparent border-0 focus:ring-0 focus:outline-none text-body-md text-light-on-surface placeholder:text-light-on-surface-variant"
          />

          {streaming ? (
            <button
              type="button"
              onClick={onStopStreaming}
              aria-label="Stop generating"
              className="inline-flex items-center justify-center gap-gutter-xs px-gutter-md py-gutter-sm rounded bg-light-error-container text-light-on-error-container border border-light-error hover:opacity-90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-error transition-colors duration-state-change shrink-0"
            >
              <span className="material-symbols-outlined text-title-md select-none" aria-hidden="true">
                stop_circle
              </span>
              <span className="font-label text-label-lg">Stop</span>
            </button>
          ) : (
            <button
              type="submit"
              disabled={!input.trim()}
              className="inline-flex items-center justify-center gap-gutter-xs px-gutter-md py-gutter-sm rounded bg-light-primary text-light-on-primary hover:bg-light-primary-container focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary transition-colors duration-state-change disabled:opacity-50 shrink-0"
            >
              <span className="font-label text-label-lg">Send</span>
              <span className="material-symbols-outlined text-title-md select-none" aria-hidden="true">
                send
              </span>
            </button>
          )}
        </form>
      </div>
    </main>
  );
}