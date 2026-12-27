import type { ConversationSummary, UserSession } from '../types/api';

interface SidebarProps {
  user: UserSession;
  activeConversationId: string | null;
  conversations: ConversationSummary[];
  onNewChat: () => void;
  onSelectConversation: (id: string) => void;
  onDeleteConversation: (id: string) => void;
  deletingConversationId?: string | null;
  onLogout: () => void;
  onCloseMobile?: () => void;
}

export function Sidebar({
  user,
  activeConversationId,
  conversations,
  onNewChat,
  onSelectConversation,
  onDeleteConversation,
  deletingConversationId,
  onLogout,
  onCloseMobile,
}: SidebarProps) {
  return (
    <aside className="bg-light-surface-container-low border-r border-light-outline-variant p-gutter-md flex flex-col gap-gutter-md h-full min-h-0 overflow-hidden">
      <div className="shrink-0 flex flex-col gap-gutter-md">
        {/* Logo */}
        <div className="flex items-center justify-between gap-gutter-sm px-gutter-xs py-gutter-xs">
          <div className="flex items-center gap-gutter-sm">
            <div className="w-8 h-8 rounded bg-light-primary text-light-on-primary flex items-center justify-center shrink-0">
              <span className="material-symbols-outlined text-headline-sm select-none" aria-hidden="true">
                terminal
              </span>
            </div>
            <span className="font-headline text-headline-sm text-light-on-surface">OpsCopilot</span>
          </div>
          {onCloseMobile && (
            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Close chats sidebar"
              className="lg:hidden p-1 rounded text-light-on-surface-variant hover:text-light-on-surface hover:bg-light-surface-container"
            >
              <span className="material-symbols-outlined text-title-md select-none" aria-hidden="true">
                close
              </span>
            </button>
          )}
        </div>

        {/* New Chat Button */}
        <button
          type="button"
          onClick={onNewChat}
          className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-md py-gutter-sm rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary transition-colors duration-state-change ease-state-change"
        >
          <span className="material-symbols-outlined text-title-md select-none" aria-hidden="true">
            add
          </span>
          <span className="font-label text-label-lg">New chat</span>
        </button>
      </div>

      {/* Scrollable Chat History */}
      <div className="flex-1 min-h-0 overflow-y-auto scrollbar-none">
        {conversations.length > 0 && (
          <nav aria-label="Chat history" className="flex flex-col gap-gutter-xs pt-gutter-xs">
            <h2 className="px-gutter-sm font-label text-label-sm text-light-on-surface-variant uppercase">
              Chats
            </h2>
            {conversations.map((conv) => {
              const isActive = activeConversationId === conv.id;
              const isDeleting = deletingConversationId === conv.id;
              return (
                <div
                  key={conv.id}
                  className={`group w-full rounded-md flex items-center gap-gutter-xs pr-gutter-xs transition-colors duration-state-change ${isActive
                    ? 'bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface'
                    : 'hover:bg-light-surface-container text-light-on-surface-variant hover:text-light-on-surface'
                    }`}
                >
                  <button
                    type="button"
                    onClick={() => onSelectConversation(conv.id)}
                    className="flex-1 min-w-0 text-left px-gutter-sm py-gutter-sm flex items-center gap-gutter-sm"
                  >
                    <span
                      className={`material-symbols-outlined text-title-md shrink-0 select-none ${isActive ? 'text-light-primary' : ''
                        }`}
                      aria-hidden="true"
                    >
                      {isActive ? 'chat_bubble' : 'chat_bubble_outline'}
                    </span>
                    <span className="font-body text-body-sm truncate">{conv.title}</span>
                  </button>
                  <button
                    type="button"
                    disabled={isDeleting}
                    onClick={(e) => {
                      e.stopPropagation();
                      onDeleteConversation(conv.id);
                    }}
                    aria-label={`Delete chat ${conv.title}`}
                    title="Delete chat"
                    className={`p-1 rounded shrink-0 text-light-on-surface-variant hover:text-light-error hover:bg-red-50 transition-opacity duration-state-change disabled:opacity-40 ${isActive ? 'opacity-100' : 'opacity-0 group-hover:opacity-100 focus-visible:opacity-100'
                      }`}
                  >
                    <span className="material-symbols-outlined text-body-md select-none" aria-hidden="true">
                      delete
                    </span>
                  </button>
                </div>
              );
            })}
          </nav>
        )}
      </div>

      {/* Pinned User Avatar + Role Badge + Sign Out */}
      <div className="shrink-0 pt-gutter-md border-t border-light-outline-variant flex flex-col gap-gutter-sm">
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
          {/* <span
            role="status"
            className="inline-flex items-center px-gutter-sm py-0.5 rounded-full bg-light-surface-container-lowest text-light-primary border border-light-outline-variant shrink-0 font-label text-label-sm"
          >
            {user.role}
          </span> */}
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
