import type { ConversationSummary, UserSession } from '../types/api';

export type ActiveView = 'chat' | 'documents' | 'observability';

interface SidebarProps {
  user: UserSession;
  activeView: ActiveView;
  activeConversationId: string | null;
  conversations: ConversationSummary[];
  onNewChat: () => void;
  onSelectView: (view: ActiveView) => void;
  onSelectConversation: (id: string) => void;
  onLoadSampleWorkspace: () => void;
  loadingSample: boolean;
  onLogout: () => void;
}

export function Sidebar({
  user,
  activeView,
  activeConversationId,
  conversations,
  onNewChat,
  onSelectView,
  onSelectConversation,
  onLoadSampleWorkspace,
  loadingSample,
  onLogout,
}: SidebarProps) {
  const todayConvs = conversations.filter((c) => c.group_label === 'Today');
  const yesterdayConvs = conversations.filter((c) => c.group_label === 'Yesterday');

  return (
    <aside className="bg-light-surface-container-low border-r border-light-outline-variant p-gutter-md flex flex-col justify-between gap-gutter-lg lg:h-full lg:overflow-y-auto scrollbar-none">
      <div className="flex flex-col gap-gutter-md">
        {/* Logo */}
        <div className="flex items-center gap-gutter-sm px-gutter-xs py-gutter-xs">
          <div className="w-8 h-8 rounded bg-light-primary text-light-on-primary flex items-center justify-center shrink-0">
            <span className="material-symbols-outlined text-headline-sm" aria-hidden="true">
              terminal
            </span>
          </div>
          <span className="font-headline text-headline-sm text-light-on-surface">OpsCopilot</span>
        </div>

        {/* New Chat Button */}
        <button
          type="button"
          onClick={onNewChat}
          className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-md py-gutter-sm rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary transition-colors duration-state-change ease-state-change"
        >
          <span className="material-symbols-outlined text-title-md" aria-hidden="true">
            add
          </span>
          <span className="font-label text-label-lg">New chat</span>
        </button>

        {/* Workspace & Chat History Navigation */}
        <nav aria-label="Workspace and chat history" className="flex flex-col gap-gutter-md pt-gutter-xs">
          <div className="flex flex-col gap-gutter-xs">
            <h2 className="px-gutter-sm font-label text-label-sm text-light-on-surface-variant uppercase">
              Workspace
            </h2>
            <button
              type="button"
              onClick={() => onSelectView('documents')}
              className={`w-full text-left px-gutter-sm py-gutter-sm rounded-md flex items-center gap-gutter-sm transition-colors duration-state-change ${
                activeView === 'documents'
                  ? 'bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface'
                  : 'hover:bg-light-surface-container text-light-on-surface-variant hover:text-light-on-surface'
              }`}
            >
              <span
                className={`material-symbols-outlined text-title-md shrink-0 ${
                  activeView === 'documents' ? 'text-light-primary' : ''
                }`}
                aria-hidden="true"
              >
                folder_open
              </span>
              <span
                className={`truncate ${
                  activeView === 'documents'
                    ? 'font-label text-label-lg text-light-on-surface'
                    : 'font-body text-body-sm'
                }`}
              >
                Document library
              </span>
            </button>

            <button
              type="button"
              onClick={() => onSelectView('observability')}
              className={`w-full text-left px-gutter-sm py-gutter-sm rounded-md flex items-center gap-gutter-sm transition-colors duration-state-change ${
                activeView === 'observability'
                  ? 'bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface'
                  : 'hover:bg-light-surface-container text-light-on-surface-variant hover:text-light-on-surface'
              }`}
            >
              <span
                className={`material-symbols-outlined text-title-md shrink-0 ${
                  activeView === 'observability' ? 'text-light-primary' : ''
                }`}
                aria-hidden="true"
              >
                query_stats
              </span>
              <span
                className={`truncate ${
                  activeView === 'observability'
                    ? 'font-label text-label-lg text-light-on-surface'
                    : 'font-body text-body-sm'
                }`}
              >
                Observability
              </span>
            </button>

            <button
              type="button"
              disabled={loadingSample}
              onClick={onLoadSampleWorkspace}
              className="w-full text-left px-gutter-sm py-gutter-sm rounded-md hover:bg-light-surface-container text-light-primary flex items-center gap-gutter-sm transition-colors duration-state-change disabled:opacity-60"
            >
              <span className="material-symbols-outlined text-title-md shrink-0" aria-hidden="true">
                restart_alt
              </span>
              <span className="font-label text-label-sm truncate">
                {loadingSample ? 'Loading sample...' : 'Load Sample Workspace'}
              </span>
            </button>
          </div>

          {todayConvs.length > 0 && (
            <div className="flex flex-col gap-gutter-xs">
              <h2 className="px-gutter-sm font-label text-label-sm text-light-on-surface-variant uppercase">
                Today
              </h2>
              {todayConvs.map((conv) => {
                const isActive = activeView === 'chat' && activeConversationId === conv.id;
                return (
                  <button
                    key={conv.id}
                    type="button"
                    onClick={() => onSelectConversation(conv.id)}
                    className={`w-full text-left px-gutter-sm py-gutter-sm rounded-md flex items-center gap-gutter-sm transition-colors duration-state-change ${
                      isActive
                        ? 'bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface'
                        : 'hover:bg-light-surface-container text-light-on-surface-variant hover:text-light-on-surface'
                    }`}
                  >
                    <span
                      className={`material-symbols-outlined text-title-md shrink-0 ${
                        isActive ? 'text-light-primary' : ''
                      }`}
                      aria-hidden="true"
                    >
                      {isActive ? 'chat_bubble' : 'chat_bubble_outline'}
                    </span>
                    <span className="font-body text-body-sm truncate">{conv.title}</span>
                  </button>
                );
              })}
            </div>
          )}

          {yesterdayConvs.length > 0 && (
            <div className="flex flex-col gap-gutter-xs">
              <h2 className="px-gutter-sm font-label text-label-sm text-light-on-surface-variant uppercase">
                Yesterday
              </h2>
              {yesterdayConvs.map((conv) => {
                const isActive = activeView === 'chat' && activeConversationId === conv.id;
                return (
                  <button
                    key={conv.id}
                    type="button"
                    onClick={() => onSelectConversation(conv.id)}
                    className={`w-full text-left px-gutter-sm py-gutter-sm rounded-md flex items-center gap-gutter-sm transition-colors duration-state-change ${
                      isActive
                        ? 'bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface'
                        : 'hover:bg-light-surface-container text-light-on-surface-variant hover:text-light-on-surface'
                    }`}
                  >
                    <span
                      className={`material-symbols-outlined text-title-md shrink-0 ${
                        isActive ? 'text-light-primary' : ''
                      }`}
                      aria-hidden="true"
                    >
                      {isActive ? 'chat_bubble' : 'chat_bubble_outline'}
                    </span>
                    <span className="font-body text-body-sm truncate">{conv.title}</span>
                  </button>
                );
              })}
            </div>
          )}
        </nav>
      </div>

      {/* User Avatar + Role Badge + Sign Out */}
      <div className="pt-gutter-md border-t border-light-outline-variant flex flex-col gap-gutter-sm">
        <div className="flex items-center justify-between gap-gutter-sm">
          <div className="flex items-center gap-gutter-sm min-w-0">
            <div className="w-8 h-8 rounded-full bg-light-primary-container text-light-on-primary-container flex items-center justify-center shrink-0 font-label text-label-sm">
              {user.initials}
            </div>
            <div className="flex flex-col min-w-0">
              <span className="font-label text-label-lg text-light-on-surface truncate">
                {user.name}
              </span>
              <span className="font-body text-label-sm text-light-on-surface-variant truncate">
                {user.email}
              </span>
            </div>
          </div>
          <span
            role="status"
            className="inline-flex items-center px-gutter-sm py-0.5 rounded-full bg-light-surface-container-lowest text-light-primary border border-light-outline-variant shrink-0 font-label text-label-sm"
          >
            {user.role}
          </span>
        </div>

        <button
          type="button"
          onClick={onLogout}
          className="w-full text-left px-gutter-sm py-gutter-xs rounded text-light-on-surface-variant hover:text-light-on-surface hover:bg-light-surface-container flex items-center gap-gutter-xs font-label text-label-sm transition-colors duration-state-change"
        >
          <span className="material-symbols-outlined text-body-md" aria-hidden="true">
            logout
          </span>
          <span>Switch user / Sign out</span>
        </button>
      </div>
    </aside>
  );
}
