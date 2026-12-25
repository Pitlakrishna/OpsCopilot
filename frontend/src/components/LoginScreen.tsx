import { useState, type FormEvent } from 'react';
import { isDemoAuthAllowed, isFirebaseConfigured } from '../lib/firebase';
import type { Role } from '../types/api';

interface LoginScreenProps {
  onLogin: (
    email: string,
    role: Role,
    provider: 'email' | 'google' | 'demo',
    password?: string
  ) => Promise<void>;
  loading: boolean;
  error: string | null;
}

export function LoginScreen({ onLogin, loading, error }: LoginScreenProps) {
  const firebaseEnabled = isFirebaseConfigured();
  const demoAllowed = isDemoAuthAllowed();
  const isDemoPrimary = demoAllowed && !firebaseEnabled;
  const [email, setEmail] = useState(isDemoPrimary ? 'alex@opscopilot.dev' : '');
  const [password, setPassword] = useState(isDemoPrimary ? 'opscopilot-demo' : '');
  const [showPassword, setShowPassword] = useState(false);
  const [selectedRole, setSelectedRole] = useState<Role>('Engineer');

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    await onLogin(email, selectedRole, firebaseEnabled ? 'email' : 'demo', password);
  };

  return (
    <main className="min-h-screen flex items-center justify-center p-gutter-lg bg-gradient-to-br from-light-background via-light-surface-container-low to-light-surface-container">
      <section
        aria-label="Sign in to OpsCopilot"
        className="w-full max-w-md rounded-md bg-light-surface-container-lowest border border-light-outline-variant p-gutter-xl flex flex-col gap-gutter-lg"
      >
        <header className="flex flex-col items-center text-center gap-gutter-sm">
          <div className="flex items-center gap-gutter-sm">
            <div className="w-9 h-9 rounded bg-light-primary text-light-on-primary flex items-center justify-center shrink-0">
              <span className="material-symbols-outlined text-headline-sm" aria-hidden="true">
                terminal
              </span>
            </div>
            <h1 className="font-headline text-headline-md text-light-on-surface">OpsCopilot</h1>
          </div>
          <p className="font-body text-body-md text-light-on-surface-variant text-pretty">
            AI knowledge and operations assistant for engineering teams.
          </p>
        </header>

        {error && (
          <div
            role="alert"
            className="rounded-md bg-light-error-container text-light-on-error-container px-gutter-md py-gutter-sm text-body-sm"
          >
            {error}
          </div>
        )}

        <button
          type="button"
          disabled={loading}
          onClick={() => void onLogin(email, selectedRole, 'google')}
          className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-md py-gutter-sm rounded bg-light-surface-container-lowest border border-light-outline-variant hover:bg-light-surface-container-low text-light-on-surface focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary transition-colors duration-state-change ease-state-change disabled:opacity-60"
        >
          <svg className="w-4 h-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
            <path
              fill="#4285F4"
              d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z"
            />
            <path
              fill="#34A853"
              d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z"
            />
            <path
              fill="#FBBC05"
              d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z"
            />
            <path
              fill="#EA4335"
              d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z"
            />
          </svg>
          <span className="font-label text-label-lg text-light-on-surface">Sign in with Google</span>
        </button>

        <div className="flex items-center gap-gutter-sm">
          <div className="flex-1 border-t border-light-outline-variant" />
          <span className="font-label text-label-sm text-light-on-surface-variant">
            or continue with email
          </span>
          <div className="flex-1 border-t border-light-outline-variant" />
        </div>

        <form className="flex flex-col gap-gutter-md" onSubmit={handleSubmit}>
          <div className="flex flex-col gap-gutter-xs">
            <label htmlFor="login-email" className="font-label text-label-sm text-light-on-surface">
              Work email
            </label>
            <input
              id="login-email"
              name="email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="alex@opscopilot.dev"
              className="w-full px-gutter-md py-gutter-sm rounded bg-light-surface-container-lowest border border-light-outline-variant text-body-md text-light-on-surface placeholder:text-light-on-surface-variant focus:border-light-primary focus:ring-1 focus:ring-light-primary"
            />
          </div>

          <div className="flex flex-col gap-gutter-xs">
            <div className="flex items-center justify-between gap-gutter-sm">
              <label
                htmlFor="login-password"
                className="font-label text-label-sm text-light-on-surface"
              >
                Password
              </label>
              {isDemoPrimary && (
                <span className="font-label text-label-sm text-light-primary">
                  Demo RBAC mode
                </span>
              )}
            </div>
            <div className="relative">
              <input
                id="login-password"
                name="password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter your password"
                className="w-full pl-gutter-md pr-10 py-gutter-sm rounded bg-light-surface-container-lowest border border-light-outline-variant text-body-md text-light-on-surface placeholder:text-light-on-surface-variant focus:border-light-primary focus:ring-1 focus:ring-light-primary"
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label="Toggle password visibility"
                className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 rounded text-light-on-surface-variant hover:text-light-on-surface focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary"
              >
                <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                  {showPassword ? 'visibility_off' : 'visibility'}
                </span>
              </button>
            </div>
          </div>

          {demoAllowed && (
            <div className="flex flex-col gap-gutter-xs">
              <span className="font-label text-label-sm text-light-on-surface">
                Demo workspace role
              </span>
              <div className="grid grid-cols-3 gap-gutter-xs">
                {(['Admin', 'Engineer', 'Viewer'] as Role[]).map((role) => {
                  const active = selectedRole === role;
                  return (
                    <button
                      key={role}
                      type="button"
                      onClick={() => setSelectedRole(role)}
                      className={`px-gutter-sm py-gutter-xs rounded border font-label text-label-sm transition-colors duration-state-change ${
                        active
                          ? 'bg-light-primary text-light-on-primary border-light-primary'
                          : 'bg-light-surface-container-low text-light-on-surface-variant border-light-outline-variant hover:text-light-on-surface'
                      }`}
                    >
                      {role}
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-md py-gutter-sm rounded bg-light-primary text-light-on-primary hover:bg-light-primary-container focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary transition-colors duration-state-change ease-state-change disabled:opacity-60"
          >
            <span className="font-label text-label-lg">
              {loading ? 'Signing in...' : 'Sign in'}
            </span>
          </button>

          {firebaseEnabled && demoAllowed && (
            <button
              type="button"
              disabled={loading}
              onClick={() => void onLogin(email, selectedRole, 'demo')}
              className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-md py-gutter-xs rounded border border-light-outline-variant bg-light-surface-container-low text-light-on-surface hover:bg-light-surface-container font-label text-label-sm"
            >
              Continue in Demo Mode ({selectedRole})
            </button>
          )}
        </form>

        <p className="text-center font-body text-body-sm text-light-on-surface-variant">
          Protected by workspace RBAC · SSO enforced for organization domains
        </p>
      </section>
    </main>
  );
}
