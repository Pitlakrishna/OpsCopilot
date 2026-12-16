import type { ObservabilitySummary } from '../types/api';
import { StageLatencyBarChart } from './charts/StageLatencyBarChart';

interface ObservabilityDashboardProps {
  summary: ObservabilitySummary | null;
  loading: boolean;
  onRefresh: () => void;
}

function formatTokens(val: number): string {
  if (val >= 1_000_000) return `${(val / 1_000_000).toFixed(2)}M`;
  if (val >= 1_000) return `${(val / 1_000).toFixed(1)}k`;
  return String(val);
}

export function ObservabilityDashboard({
  summary,
  loading,
  onRefresh,
}: ObservabilityDashboardProps) {
  const stages = summary?.stage_latencies ?? [];
  const totalStageMs = stages.reduce((acc, s) => acc + s.mean_ms, 0);
  const llmStage = stages.find((s) => s.stage === 'LLM');
  const llmSharePct =
    totalStageMs > 0 && llmStage ? Math.round((llmStage.mean_ms / totalStageMs) * 100) : 0;

  return (
    <main className="bg-light-surface p-gutter-lg flex flex-col gap-gutter-lg lg:h-full lg:overflow-y-auto scrollbar-none">
      <div className="max-w-5xl w-full mx-auto flex flex-col gap-gutter-lg">
        <header className="flex items-center justify-between gap-gutter-md flex-wrap">
          <div className="flex flex-col gap-gutter-xs">
            <h1 className="font-headline text-headline-lg text-light-on-surface">
              Observability dashboard
            </h1>
            <p className="font-body text-body-md text-light-on-surface-variant text-pretty">
              Live agent pipeline latency, daily token usage, and citation grounding accuracy across requests.
            </p>
          </div>
          <div className="flex items-center gap-gutter-sm">
            <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-success-container text-on-success-container">
              <span className="w-2 h-2 rounded-full bg-success" aria-hidden="true" />
              <span className="font-label text-label-sm">Pipeline healthy · Last 24h</span>
            </span>
            <button
              type="button"
              onClick={onRefresh}
              disabled={loading}
              className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface hover:bg-light-surface-container-low font-label text-label-sm transition-colors duration-state-change"
            >
              <span className="material-symbols-outlined text-body-md" aria-hidden="true">
                refresh
              </span>
              <span>{loading ? 'Refreshing...' : 'Refresh'}</span>
            </button>
          </div>
        </header>

        <section
          aria-label="Key observability metrics"
          className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-gutter-md items-stretch"
        >
          <article className="rounded-md bg-light-surface-container-lowest border border-light-outline-variant p-gutter-md flex flex-col justify-between gap-gutter-sm h-full">
            <div className="flex items-center justify-between gap-gutter-sm">
              <span className="font-label text-label-sm text-light-on-surface-variant">
                Avg response time
              </span>
              <span className="material-symbols-outlined text-title-md text-light-primary" aria-hidden="true">
                speed
              </span>
            </div>
            <div className="flex items-baseline gap-gutter-sm">
              <span className="font-headline text-headline-md text-light-on-surface tabular-nums">
                {(summary?.avg_response_ms ?? 0).toLocaleString()} ms
              </span>
            </div>
            <div className="flex items-center gap-gutter-xs">
              <span className="inline-flex items-center px-gutter-xs py-0.5 rounded-sm bg-success-container text-on-success-container font-mono text-mono-sm tabular-nums">
                {summary?.delta_pct ?? 0}%
              </span>
              <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                vs 7d avg · p95 {(summary?.p95_response_ms ?? 0).toLocaleString()} ms
              </span>
            </div>
          </article>

          <article className="rounded-md bg-light-surface-container-lowest border border-light-outline-variant p-gutter-md flex flex-col justify-between gap-gutter-sm h-full">
            <div className="flex items-center justify-between gap-gutter-sm">
              <span className="font-label text-label-sm text-light-on-surface-variant">
                Tokens used today
              </span>
              <span className="material-symbols-outlined text-title-md text-light-primary" aria-hidden="true">
                token
              </span>
            </div>
            <div className="flex items-baseline gap-gutter-sm">
              <span className="font-headline text-headline-md text-light-on-surface tabular-nums">
                {formatTokens(summary?.tokens_used_today ?? 0)}
              </span>
            </div>
            <div className="flex items-center gap-gutter-xs">
              <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                {summary?.requests_today ?? 0} requests ·{' '}
                {formatTokens(summary?.avg_tokens_per_request ?? 0)} avg/req
              </span>
            </div>
          </article>

          <article className="rounded-md bg-light-surface-container-lowest border border-light-outline-variant p-gutter-md flex flex-col justify-between gap-gutter-sm h-full">
            <div className="flex items-center justify-between gap-gutter-sm">
              <span className="font-label text-label-sm text-light-on-surface-variant">
                Quota remaining
              </span>
              <span className="material-symbols-outlined text-title-md text-light-secondary" aria-hidden="true">
                data_usage
              </span>
            </div>
            <div className="flex items-baseline justify-between gap-gutter-sm">
              <span className="font-headline text-headline-md text-light-on-surface tabular-nums">
                {(summary?.quota_remaining_pct ?? 100).toFixed(1)}%
              </span>
              <span className="font-mono text-mono-sm text-light-on-surface-variant tabular-nums">
                {formatTokens(summary?.quota_remaining_tokens ?? 0)} left
              </span>
            </div>
            <div
              className="w-full h-2 rounded-full bg-light-surface-container overflow-hidden"
              role="progressbar"
              aria-valuenow={Math.round(summary?.quota_remaining_pct ?? 100)}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label="Daily token quota remaining"
            >
              <div
                className="h-full rounded-full bg-light-primary transition-all duration-surface-enter"
                style={{ width: `${Math.min(100, Math.max(0, summary?.quota_remaining_pct ?? 100))}%` }}
              />
            </div>
          </article>

          <article className="rounded-md bg-light-surface-container-lowest border border-light-outline-variant p-gutter-md flex flex-col justify-between gap-gutter-sm h-full">
            <div className="flex items-center justify-between gap-gutter-sm">
              <span className="font-label text-label-sm text-light-on-surface-variant">
                Citation accuracy %
              </span>
              <span className="material-symbols-outlined text-title-md text-success" aria-hidden="true">
                verified
              </span>
            </div>
            <div className="flex items-baseline gap-gutter-sm">
              <span className="font-headline text-headline-md text-light-on-surface tabular-nums">
                {(summary?.citation_accuracy_pct ?? 100).toFixed(1)}%
              </span>
            </div>
            <div className="flex items-center gap-gutter-xs">
              <span className="inline-flex items-center px-gutter-xs py-0.5 rounded-sm bg-success-container text-on-success-container font-mono text-mono-sm tabular-nums">
                +{summary?.citation_delta_pct ?? 0}%
              </span>
              <span className="font-body text-body-sm text-light-on-surface-variant">
                grounded in indexed docs
              </span>
            </div>
          </article>
        </section>

        <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-stretch">
          <article className="lg:col-span-5 rounded-md bg-light-surface-container-lowest border border-light-outline-variant p-gutter-md flex flex-col justify-between gap-gutter-md h-full">
            <div className="flex items-start justify-between gap-gutter-sm">
              <div className="flex flex-col gap-gutter-xs">
                <h2 className="font-title text-title-md text-light-on-surface">Latency per stage</h2>
                <p className="font-body text-body-sm text-light-on-surface-variant">
                  Mean duration across agent pipeline stages (ms)
                </p>
              </div>
              <span className="inline-flex items-center px-gutter-sm py-0.5 rounded-sm bg-light-surface-container text-light-on-surface font-mono text-mono-sm tabular-nums shrink-0">
                {totalStageMs.toLocaleString()} ms total
              </span>
            </div>

            <StageLatencyBarChart stages={stages} />

            <div className="pt-gutter-sm border-t border-light-outline-variant flex items-center justify-between gap-gutter-sm flex-wrap">
              <span className="font-body text-body-sm text-light-on-surface-variant">
                LLM generation accounts for {llmSharePct}% of end-to-end latency
              </span>
            </div>
          </article>

          <article className="lg:col-span-7 rounded-md bg-light-surface-container-lowest border border-light-outline-variant flex flex-col overflow-hidden h-full">
            <div className="px-gutter-md py-gutter-md border-b border-light-outline-variant flex items-center justify-between gap-gutter-sm flex-wrap">
              <div className="flex flex-col gap-gutter-xs">
                <h2 className="font-title text-title-md text-light-on-surface">Recent requests</h2>
                <p className="font-body text-body-sm text-light-on-surface-variant">
                  Latest agent traces with execution duration and verification status
                </p>
              </div>
              <span className="font-mono text-mono-sm text-light-on-surface-variant tabular-nums">
                {summary?.recent_traces.length ?? 0} traces
              </span>
            </div>

            <div className="overflow-x-auto flex-1">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-light-outline-variant bg-light-surface-container-low">
                    <th scope="col" className="px-gutter-md py-gutter-sm font-label text-label-sm text-light-on-surface-variant">
                      Trace ID
                    </th>
                    <th scope="col" className="px-gutter-md py-gutter-sm font-label text-label-sm text-light-on-surface-variant">
                      Query
                    </th>
                    <th scope="col" className="px-gutter-md py-gutter-sm font-label text-label-sm text-light-on-surface-variant">
                      Duration
                    </th>
                    <th scope="col" className="px-gutter-md py-gutter-sm font-label text-label-sm text-light-on-surface-variant">
                      Status
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-light-outline-variant">
                  {(summary?.recent_traces ?? []).map((tr) => (
                    <tr
                      key={tr.trace_id}
                      className="hover:bg-light-surface-container-low transition-colors duration-state-change"
                    >
                      <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm text-light-primary tabular-nums">
                        {tr.trace_id}
                      </td>
                      <td className="px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-surface">
                        {tr.query}
                      </td>
                      <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm text-light-on-surface tabular-nums">
                        {tr.duration_ms.toLocaleString()} ms
                      </td>
                      <td className="px-gutter-md py-gutter-sm">
                        {tr.status === 'Success' && (
                          <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-0.5 rounded-full bg-success-container text-on-success-container font-label text-label-sm">
                            <span className="w-1.5 h-1.5 rounded-full bg-success" aria-hidden="true" />
                            Success
                          </span>
                        )}
                        {tr.status === 'Slow' && (
                          <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-0.5 rounded-full bg-warning-container text-on-warning-container font-label text-label-sm">
                            <span className="w-1.5 h-1.5 rounded-full bg-warning" aria-hidden="true" />
                            Slow
                          </span>
                        )}
                        {tr.status === 'Error' && (
                          <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-0.5 rounded-full bg-light-error-container text-light-on-error-container font-label text-label-sm">
                            <span className="w-1.5 h-1.5 rounded-full bg-light-error" aria-hidden="true" />
                            Error
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </article>
        </section>
      </div>
    </main>
  );
}
