import type { Citation } from '../types/api';

interface SourcesDrawerProps {
  citations: Citation[];
  selectedCitationId: number | null;
  onSelectCitation: (id: number) => void;
  onCloseMobile?: () => void;
}

export function SourcesDrawer({
  citations,
  selectedCitationId,
  onSelectCitation,
  onCloseMobile,
}: SourcesDrawerProps) {
  const active =
    citations.find((c) => c.citation_id === selectedCitationId) ?? citations[0] ?? null;

  return (
    <aside className="bg-light-surface-container-low border-l border-light-outline-variant p-gutter-md flex flex-col gap-gutter-md h-full overflow-y-auto scrollbar-none min-w-0">
      <header className="flex items-center justify-between gap-gutter-sm pb-gutter-sm border-b border-light-outline-variant">
        <div className="flex items-center gap-gutter-sm">
          <span className="material-symbols-outlined text-title-md text-light-primary select-none" aria-hidden="true">
            menu_book
          </span>
          <h2 className="font-title text-title-md text-light-on-surface">Sources</h2>
        </div>

        <div className="flex items-center gap-gutter-xs flex-wrap justify-end">
          {citations.length === 0 ? (
            <span className="font-mono text-mono-sm text-light-on-surface-variant tabular-nums">
              0 cited
            </span>
          ) : (
            citations.map((c) => {
              const isSelected = active?.citation_id === c.citation_id;
              return (
                <button
                  key={c.citation_id}
                  type="button"
                  onClick={() => onSelectCitation(c.citation_id)}
                  className={`px-gutter-sm py-0.5 rounded-sm font-mono text-mono-sm transition-colors duration-state-change ${isSelected
                    ? 'bg-light-primary text-light-on-primary'
                    : 'bg-light-surface-container-lowest text-light-on-surface-variant border border-light-outline-variant hover:text-light-on-surface'
                    }`}
                >
                  [{c.citation_id}]
                </button>
              );
            })
          )}
          {onCloseMobile && (
            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Close sources drawer"
              className="lg:hidden p-1 rounded text-light-on-surface-variant hover:text-light-on-surface hover:bg-light-surface-container"
            >
              <span className="material-symbols-outlined text-title-md select-none" aria-hidden="true">
                close
              </span>
            </button>
          )}
        </div>
      </header>

      {!active ? (
        <div className="my-auto flex flex-col items-center justify-center text-center gap-gutter-sm p-gutter-lg">
          <span
            className="material-symbols-outlined text-headline-lg text-light-on-surface-variant"
            aria-hidden="true"
          >
            manage_search
          </span>
          <span className="font-body text-body-sm text-light-on-surface-variant">
            No sources cited yet
          </span>
        </div>
      ) : (
        <div className="rounded-md bg-light-surface-container-lowest border border-light-outline-variant p-gutter-md flex flex-col gap-gutter-md min-w-0 overflow-hidden">
          <div className="flex items-start justify-between gap-gutter-sm min-w-0">
            <div className="flex flex-col gap-gutter-xs min-w-0 flex-1">
              <span className="font-title text-title-md text-light-on-surface truncate">
                {active.filename}
              </span>
              <span className="font-mono text-mono-sm text-light-on-surface-variant break-all [overflow-wrap:anywhere]">
                {active.page}
              </span>
            </div>
            <span
              className="material-symbols-outlined text-title-md text-light-on-surface-variant shrink-0 select-none"
              aria-hidden="true"
            >
              description
            </span>
          </div>

          <div className="flex flex-col gap-gutter-xs">
            <div className="flex items-center justify-between">
              <span className="font-label text-label-sm text-light-on-surface-variant">
                Relevance Score
              </span>
              <span className="font-mono text-mono-sm text-success tabular-nums">
                {Math.round(active.score * 100)}%
              </span>
            </div>
            <div className="w-full h-2 rounded-full bg-light-surface-container-highest overflow-hidden">
              <div
                className="h-2 rounded-full bg-success transition-all duration-surface-enter"
                style={{ width: `${Math.min(100, Math.max(0, Math.round(active.score * 100)))}%` }}
              />
            </div>
          </div>

          <div className="flex flex-col gap-gutter-xs min-w-0">
            <span className="font-label text-label-sm text-light-on-surface-variant">
              Highlighted Snippet
            </span>
            <blockquote className="rounded bg-light-surface-container-low border border-light-outline-variant p-gutter-sm text-body-sm text-light-on-surface-variant leading-relaxed break-words [overflow-wrap:anywhere]">
              &ldquo;{active.snippet}&rdquo;
            </blockquote>
          </div>

          <div className="pt-gutter-xs border-t border-light-outline-variant flex items-center justify-between min-w-0">
            <span className="font-mono text-mono-sm text-light-on-surface-variant break-all [overflow-wrap:anywhere]">
              {active.chunk_id}
            </span>
          </div>
        </div>
      )}
    </aside>
  );
}
