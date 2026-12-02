import Link from "next/link";
import { Panel, Pill, statusTone } from "./ui";
import RetryButton from "./RetryButton";

/*
 * Shared building blocks for console workspaces (added 2026-12-01).
 * Rules: an error is never shown as an empty list; an empty list still shows the full workspace and the next step;
 * never render placeholder or fictional records.
 */

export type LoadFailure = { status: number; detail: string; kind: "unreachable" | "signin" | "forbidden" | "setup" | "notfound" | "error" };

const failureHelp: Record<LoadFailure["kind"], string> = {
  unreachable: "The backend service is not reachable. Check that it is running, then retry.",
  signin: "Your session has ended. Sign in again.",
  forbidden: "Your role does not allow this view. Ask an admin if you need access.",
  setup: "This module needs a one-time database setup step before it can be used. An admin must run it (see deliverables/deployment/DEPLOYMENT_HANDOFF.md).",
  notfound: "The backend does not provide this view. The backend may be older than the website; restart both together.",
  error: "The backend reported an error. Retry; if it continues, check the backend log in .tmp/backend-8000.err.log.",
};

/** Error state with the real reason and a retry link. Use instead of a generic "temporarily unavailable" line. */
export function ErrorState({ what, failure }: { what: string; failure: LoadFailure; retryHref?: string }) {
  return (
    <Panel className="p-6" >
      <div role="alert" className="grid gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Pill tone="bad">{failure.status ? `Error ${failure.status}` : "Not reachable"}</Pill>
          <h2 className="text-lg font-medium">{what} could not be loaded</h2>
        </div>
        <p className="text-sm text-ink">{failure.detail}</p>
        <p className="text-sm text-stone">{failureHelp[failure.kind]}</p>
        <div className="mt-2 flex gap-2">
          <RetryButton />
          {failure.kind === "signin" && <Link href="/console/login" className="btn">Sign in</Link>}
        </div>
      </div>
    </Panel>
  );
}

/** Empty state for a working module with zero records: says why it is empty and what to do next. */
export function EmptyState({ title, children, actions }: { title: string; children?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <div className="grid justify-items-start gap-2 px-6 py-10">
      <h2 className="text-base font-medium">{title}</h2>
      {children && <div className="max-w-2xl text-sm leading-relaxed text-stone">{children}</div>}
      {actions && <div className="mt-2 flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

/** One status label, coloured consistently across the console. */
export function StatusBadge({ status, title }: { status: string | null | undefined; title?: string }) {
  const value = (status ?? "unknown").toString();
  const key = value.toLowerCase().replace(/\s+/g, "_");
  const extra: Record<string, string> = {
    approved: "good", verified: "good", accepted: "good", delivered: "good", completed: "good", available: "good", fresh: "good",
    pending: "warn", pending_review: "warn", needs_review: "warn", under_review: "warn", needs_information: "warn", stale: "warn", expiring: "warn",
    rejected: "bad", revoked: "bad", expired: "muted", bounced: "bad", complained: "bad", unavailable: "bad", error: "bad",
    unverified: "muted", estimate: "warn", unknown: "muted",
  };
  return <Pill tone={extra[key] ?? statusTone(key)} title={title}>{value.replace(/_/g, " ")}</Pill>;
}

/** A row of real counts from the backend. Pass only numbers the API returned; never invent them. */
export function SummaryStrip({ items }: { items: { label: string; value: number | string | null | undefined; href?: string }[] }) {
  return (
    <div className="mb-4 grid grid-cols-2 gap-px overflow-hidden rounded-[8px] border border-line bg-line sm:grid-cols-3 lg:grid-cols-6">
      {items.map((item) => {
        const body = <><p className="text-xl tabular-nums">{item.value ?? "—"}</p><p className="label-mono mt-0.5 text-stone">{item.label}</p></>;
        return item.href
          ? <Link key={item.label} href={item.href} className="bg-paper px-4 py-3 hover:bg-bone">{body}</Link>
          : <div key={item.label} className="bg-paper px-4 py-3">{body}</div>;
      })}
    </div>
  );
}

/** GET filter form. Fields keep their values from the URL. */
export function FilterBar({ children, resetHref }: { children: React.ReactNode; resetHref: string }) {
  return (
    <form className="mb-4 flex flex-wrap items-end gap-3 rounded-[8px] border border-line bg-paper px-4 py-3" role="search">
      {children}
      <button className="btn btn-ink" type="submit">Apply</button>
      <Link href={resetHref} className="btn" prefetch={false}>Reset</Link>
    </form>
  );
}

export function FilterField({ label, children }: { label: string; children: React.ReactNode }) {
  return <label className="grid gap-1 text-[12px] text-stone">{label}{children}</label>;
}

export const inputClass = "rounded border border-line bg-white px-3 py-2 text-[13.5px] text-ink";

/** Previous / next pagination that keeps the other query parameters. */
export function Pagination({ page, more, total, pageSize, params }: { page: number; more?: boolean; total?: number; pageSize?: number; params: Record<string, string | undefined> }) {
  const hasNext = more ?? (total != null && pageSize != null ? page * pageSize < total : false);
  const href = (value: number) => {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) if (v) q.set(k, v);
    q.set("page", String(value));
    return `?${q}`;
  };
  if (page <= 1 && !hasNext) return null;
  return (
    <nav aria-label="Pagination" className="mt-3 flex items-center gap-3 text-sm">
      {page > 1 ? <Link className="btn" href={href(page - 1)}>Previous</Link> : <span className="btn opacity-40" aria-disabled>Previous</span>}
      <span className="text-stone">Page {page}{total != null && pageSize ? ` of ${Math.max(1, Math.ceil(total / pageSize))}` : ""}</span>
      {hasNext ? <Link className="btn" href={href(page + 1)}>Next</Link> : <span className="btn opacity-40" aria-disabled>Next</span>}
    </nav>
  );
}

export function Breadcrumbs({ items }: { items: { label: string; href?: string }[] }) {
  return (
    <nav aria-label="Breadcrumb" className="mb-2 text-[12px] text-stone">
      {items.map((item, i) => <span key={item.label}>{i > 0 && <span className="mx-1.5">/</span>}{item.href ? <Link href={item.href} className="hover:text-ink">{item.label}</Link> : <span className="text-ink">{item.label}</span>}</span>)}
    </nav>
  );
}
