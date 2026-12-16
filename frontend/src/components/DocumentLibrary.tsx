import { useState, type DragEvent } from 'react';
import type { DocumentListResponse, Role } from '../types/api';

interface DocumentLibraryProps {
  data: DocumentListResponse | null;
  userRole: Role;
  loading: boolean;
  uploading: boolean;
  error: string | null;
  onUpload: (file: File, roles: Role[]) => Promise<void>;
}

const ALL_ROLES: Role[] = ['Admin', 'Engineer', 'Viewer'];

export function DocumentLibrary({
  data,
  userRole,
  loading,
  uploading,
  error,
  onUpload,
}: DocumentLibraryProps) {
  const [search, setSearch] = useState('');
  const [dragOver, setDragOver] = useState(false);
  const [selectedRoles, setSelectedRoles] = useState<Role[]>(['Admin', 'Engineer']);

  const canUpload = userRole === 'Admin' || userRole === 'Engineer';
  const docs = data?.documents ?? [];
  const query = search.trim().toLowerCase();
  const filtered = docs.filter((d) => {
    if (!query) return true;
    const hay = `${d.name} ${d.doc_type} ${d.allowed_roles.join(' ')}`.toLowerCase();
    return hay.includes(query);
  });

  const toggleRole = (role: Role) => {
    setSelectedRoles((prev) => {
      if (prev.includes(role)) {
        return prev.length > 1 ? prev.filter((r) => r !== role) : prev;
      }
      return [...prev, role];
    });
  };

  const handleDrop = async (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragOver(false);
    if (!canUpload) return;
    const file = e.dataTransfer.files?.[0];
    if (file) {
      await onUpload(file, selectedRoles);
    }
  };

  return (
    <main className="bg-light-surface p-gutter-lg flex flex-col gap-gutter-lg lg:h-full lg:overflow-y-auto scrollbar-none">
      <div className="max-w-5xl w-full mx-auto flex flex-col gap-gutter-lg">
        <header className="flex items-center justify-between gap-gutter-md flex-wrap">
          <div className="flex flex-col gap-gutter-xs">
            <h1 className="font-headline text-headline-lg text-light-on-surface">
              Document library
            </h1>
            <p className="font-body text-body-md text-light-on-surface-variant">
              Manage internal runbooks, postmortems, and architecture docs indexed for RAG retrieval.
            </p>
          </div>
          <div className="flex items-center gap-gutter-sm">
            <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-success-container text-on-success-container tabular-nums">
              <span className="w-2 h-2 rounded-full bg-success" aria-hidden="true" />
              <span className="font-label text-label-sm">
                {data?.indexed_count ?? 0} Indexed · {data?.processing_count ?? 0} Processing
              </span>
            </span>
          </div>
        </header>

        {error && (
          <div
            role="alert"
            className="rounded-md bg-light-error-container text-light-on-error-container px-gutter-md py-gutter-sm text-body-sm"
          >
            {error}
          </div>
        )}

        <section aria-label="Upload documents">
          <div
            onDragOver={(e) => {
              e.preventDefault();
              if (canUpload) setDragOver(true);
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={(e) => void handleDrop(e)}
            className={`rounded-md border-2 border-dashed transition-colors duration-state-change p-gutter-lg flex flex-col gap-gutter-md ${
              dragOver
                ? 'border-light-primary bg-light-surface-container-low'
                : 'border-light-outline-variant bg-light-surface-container-lowest hover:border-light-primary'
            }`}
          >
            <div className="flex items-center justify-between gap-gutter-md flex-wrap">
              <div className="flex items-center gap-gutter-md">
                <div className="w-12 h-12 rounded-md bg-light-surface-container-low border border-light-outline-variant text-light-primary flex items-center justify-center shrink-0">
                  <span className="material-symbols-outlined text-headline-md" aria-hidden="true">
                    cloud_upload
                  </span>
                </div>
                <div className="flex flex-col gap-gutter-xs">
                  <span className="font-title text-title-md text-light-on-surface">
                    {canUpload
                      ? 'Drag and drop PDF or Markdown files here'
                      : 'Viewer role: read-only document access'}
                  </span>
                  <span className="font-body text-body-sm text-light-on-surface-variant">
                    Files are split into 400-token chunks with RBAC role metadata · Max 25 MB per file
                  </span>
                </div>
              </div>

              {canUpload && (
                <label className="cursor-pointer inline-flex items-center justify-center gap-gutter-sm px-gutter-md py-gutter-sm rounded bg-light-primary text-light-on-primary hover:bg-light-primary-container transition-colors duration-state-change shrink-0">
                  <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                    upload_file
                  </span>
                  <span className="font-label text-label-lg">
                    {uploading ? 'Uploading...' : 'Browse files'}
                  </span>
                  <input
                    type="file"
                    accept=".pdf,.md"
                    disabled={uploading}
                    className="sr-only"
                    onChange={(e) => {
                      const file = e.target.files?.[0];
                      if (file) void onUpload(file, selectedRoles);
                      e.target.value = '';
                    }}
                  />
                </label>
              )}
            </div>

            {canUpload && (
              <div className="flex items-center gap-gutter-sm flex-wrap pt-gutter-xs border-t border-light-outline-variant">
                <span className="font-label text-label-sm text-light-on-surface-variant">
                  Allowed roles on upload:
                </span>
                {ALL_ROLES.map((role) => {
                  const checked = selectedRoles.includes(role);
                  return (
                    <button
                      key={role}
                      type="button"
                      onClick={() => toggleRole(role)}
                      className={`inline-flex items-center gap-gutter-xs px-gutter-sm py-0.5 rounded-full border font-label text-label-sm transition-colors duration-state-change ${
                        checked
                          ? 'bg-light-primary text-light-on-primary border-light-primary'
                          : 'bg-light-surface-container-low text-light-on-surface-variant border-light-outline-variant'
                      }`}
                    >
                      {role}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </section>

        <section className="flex flex-col gap-gutter-md">
          <div className="flex items-center justify-between gap-gutter-md flex-wrap">
            <div className="relative flex-1 min-w-[260px] max-w-md">
              <span
                className="material-symbols-outlined text-title-md text-light-on-surface-variant absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                aria-hidden="true"
              >
                search
              </span>
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search by document name, type, or role..."
                aria-label="Search uploaded documents"
                className="w-full pl-10 pr-gutter-md py-gutter-sm rounded-md bg-light-surface-container-lowest border border-light-outline-variant text-body-md text-light-on-surface placeholder:text-light-on-surface-variant focus:border-light-primary focus:ring-1 focus:ring-light-primary"
              />
            </div>

            <span className="font-mono text-mono-sm text-light-on-surface-variant tabular-nums">
              {loading
                ? 'Loading documents...'
                : `Showing ${filtered.length} of ${docs.length} documents`}
            </span>
          </div>

          <div className="rounded-md bg-light-surface-container-lowest border border-light-outline-variant overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-light-outline-variant bg-light-surface-container-low">
                  <th scope="col" className="px-gutter-md py-gutter-sm font-label text-label-sm text-light-on-surface-variant">
                    Name
                  </th>
                  <th scope="col" className="px-gutter-md py-gutter-sm font-label text-label-sm text-light-on-surface-variant">
                    Type
                  </th>
                  <th scope="col" className="px-gutter-md py-gutter-sm font-label text-label-sm text-light-on-surface-variant">
                    Pages
                  </th>
                  <th scope="col" className="px-gutter-md py-gutter-sm font-label text-label-sm text-light-on-surface-variant">
                    Uploaded date
                  </th>
                  <th scope="col" className="px-gutter-md py-gutter-sm font-label text-label-sm text-light-on-surface-variant">
                    Access roles
                  </th>
                  <th scope="col" className="px-gutter-md py-gutter-sm font-label text-label-sm text-light-on-surface-variant">
                    Status
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-light-outline-variant">
                {filtered.map((doc) => (
                  <tr
                    key={doc.id}
                    className="hover:bg-light-surface-container-low transition-colors duration-state-change"
                  >
                    <td className="px-gutter-md py-gutter-sm">
                      <div className="flex items-center gap-gutter-sm">
                        <span
                          className={`material-symbols-outlined text-title-md shrink-0 ${
                            doc.doc_type === 'PDF' ? 'text-light-primary' : 'text-light-secondary'
                          }`}
                          aria-hidden="true"
                        >
                          {doc.doc_type === 'PDF' ? 'picture_as_pdf' : 'article'}
                        </span>
                        <span className="font-label text-label-lg text-light-on-surface">
                          {doc.name}
                        </span>
                      </div>
                    </td>
                    <td className="px-gutter-md py-gutter-sm">
                      <span className="inline-flex items-center px-gutter-sm py-0.5 rounded-sm bg-light-surface-container text-light-on-surface font-mono text-mono-sm">
                        {doc.doc_type}
                      </span>
                    </td>
                    <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm text-light-on-surface tabular-nums">
                      {doc.pages}
                    </td>
                    <td className="px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-surface-variant tabular-nums">
                      {doc.uploaded_at}
                    </td>
                    <td className="px-gutter-md py-gutter-sm">
                      <div className="flex items-center gap-gutter-xs flex-wrap">
                        {doc.allowed_roles.map((r) => (
                          <span
                            key={r}
                            className={`inline-flex items-center px-gutter-sm py-0.5 rounded-full bg-light-surface-container-low border border-light-outline-variant font-label text-label-sm ${
                              r === 'Admin'
                                ? 'text-light-primary'
                                : r === 'Engineer'
                                  ? 'text-light-on-surface'
                                  : 'text-light-on-surface-variant'
                            }`}
                          >
                            {r}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="px-gutter-md py-gutter-sm">
                      {doc.status === 'Indexed' ? (
                        <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-0.5 rounded-full bg-success-container text-on-success-container font-label text-label-sm">
                          <span className="w-1.5 h-1.5 rounded-full bg-success" aria-hidden="true" />
                          Indexed
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-0.5 rounded-full bg-warning-container text-on-warning-container font-label text-label-sm">
                          <span className="w-1.5 h-1.5 rounded-full bg-warning" aria-hidden="true" />
                          Processing
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </main>
  );
}
