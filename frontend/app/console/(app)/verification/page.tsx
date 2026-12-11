import Link from "next/link";
import { PageHead, Panel, Td, Th, fmtDate } from "@/components/console/ui";
import { EmptyState, ErrorState, FilterBar, FilterField, Pagination, StatusBadge, SummaryStrip, inputClass } from "@/components/console/workspace";
import { kindHelp, kindLabel } from "@/components/console/supplier-ui";
import { requireUser } from "@/lib/trade/auth";
import { portalGet, toInt } from "@/lib/trade/supplier-workspace";

export const metadata = { title: "Verification Center" };

const kinds = ["company", "document", "product", "catalog", "stock"];
type Item = { id: number; revision_id: number; vendor_id: number; supplier: string; kind: string; title: string; status: string; created_at: string; age_days: number | null; assigned_name: string | null; facts: Record<string, string | number> };
type Data = { items: Item[]; more: boolean; total: number; page_size: number; by_kind: Record<string, number>; by_status: Record<string, number>; reviewers: { id: number; name: string }[]; assignments_enabled: boolean };

export default async function VerificationCenter({ searchParams }: { searchParams: Promise<{ kind?: string; status?: string; q?: string; assigned?: string; page?: string }> }) {
  await requireUser("supplierReview");
  const f = await searchParams;
  const kind = kinds.find((k) => k === f.kind) ?? "";
  const status = ["open", "pending", "changes_requested", "approved", "rejected", "all"].find((s) => s === f.status) ?? "open";
  const q = typeof f.q === "string" ? f.q.slice(0, 160) : "";
  const assigned = f.assigned === "none" || /^\d{1,12}$/.test(f.assigned ?? "") ? f.assigned! : "";
  const page = toInt(f.page);
  const query = new URLSearchParams({ status, q, page: String(page) });
  if (kind) query.set("kind", kind);
  if (assigned) query.set("assigned", assigned);
  const result = await portalGet<Data>(`/admin/verification?${query}`);
  const head = <PageHead title="Verification Center" sub="Every supplier claim is checked by a person before it counts as verified. Company, document, product and stock decisions are separate. AI reports are advice only and never verify anything.">
    <Link className="btn btn-line" href="/console/verification/suppliers">Manage supplier access</Link>
  </PageHead>;
  if (!result.ok) return <>{head}<ErrorState what="The verification queue" failure={result} retryHref="/console/verification" /></>;
  const d = result.data;
  const tab = (value: string) => `?${new URLSearchParams({ status, q, ...(value ? { kind: value } : {}) })}`;
  return <>
    {head}
    <SummaryStrip items={[
      { label: "Waiting for review", value: d.by_status.pending, href: "?status=pending" },
      { label: "Correction requested", value: d.by_status.changes_requested, href: "?status=changes_requested" },
      { label: "Approved", value: d.by_status.approved, href: "?status=approved" },
      { label: "Rejected", value: d.by_status.rejected, href: "?status=rejected" },
    ]} />
    <nav aria-label="Verification types" className="mb-4 flex flex-wrap gap-2">
      {[["", "All types", Object.values(d.by_kind).reduce((a, b) => a + b, 0)], ...kinds.map((k) => [k, kindLabel[k], d.by_kind[k]] as const)].map(([value, label, n]) => (
        <Link key={String(value)} href={tab(String(value))} title={value ? kindHelp[String(value)] : undefined} aria-current={kind === value ? "page" : undefined}
          className={`rounded-full px-3 py-1 text-[13px] ring-1 ${kind === value ? "bg-ink text-white ring-ink" : "bg-paper ring-line hover:bg-bone"}`}>{label} <span className="tabular-nums opacity-70">{n}</span></Link>))}
    </nav>
    <FilterBar resetHref="/console/verification">
      <input type="hidden" name="kind" value={kind} />
      <FilterField label="Supplier or item"><input name="q" defaultValue={q} maxLength={160} className={`${inputClass} w-56`} /></FilterField>
      <FilterField label="Status"><select name="status" defaultValue={status} className={inputClass}>
        <option value="open">Needs action</option><option value="pending">Waiting for review</option><option value="changes_requested">Correction requested</option><option value="approved">Approved</option><option value="rejected">Rejected</option><option value="all">All</option></select></FilterField>
      <FilterField label="Reviewer"><select name="assigned" defaultValue={assigned} className={inputClass}><option value="">Anyone</option><option value="none">Unassigned</option>{d.reviewers.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select></FilterField>
    </FilterBar>
    <Panel className="overflow-x-auto">
      {d.items.length === 0 ? (
        <EmptyState title="Nothing to review here" actions={<><Link className="btn !h-9 !px-3 text-sm" href="/console/supplier-invitations">Supplier Invitations</Link><Link className="btn !h-9 !px-3 text-sm" href="/console/supplier-enquiries">Supplier Enquiries</Link></>}>
          Items appear when an invited supplier submits their company profile, a business document PDF, a product, a catalog file or a stock lot in the Supplier Portal. Verified status is only ever set here, by a reviewer.
        </EmptyState>
      ) : (
        <table className="w-full text-left">
          <thead><tr><Th>Item</Th><Th>Supplier</Th><Th>Type</Th><Th>Submitted</Th><Th>Waiting</Th><Th>Reviewer</Th><Th>Status</Th></tr></thead>
          <tbody>{d.items.map((r) => (
            <tr key={r.id} className="hover:bg-bone/60">
              <Td><Link className="font-medium hover:underline" href={`/console/verification/${r.id}`}>{r.title}</Link></Td>
              <Td><Link className="hover:underline" href={`/console/vendors/${r.vendor_id}`}>{r.supplier}</Link></Td>
              <Td>{kindLabel[r.kind] ?? r.kind}</Td><Td>{fmtDate(r.created_at)}</Td>
              <Td>{r.age_days == null ? "—" : r.age_days === 0 ? "today" : `${r.age_days} d`}</Td>
              <Td>{r.assigned_name ?? <span className="text-stone">Unassigned</span>}</Td>
              <Td><StatusBadge status={r.status === "pending" ? "pending review" : r.status} /></Td>
            </tr>))}</tbody>
        </table>
      )}
    </Panel>
    <Pagination page={page} more={d.more} total={d.total} pageSize={d.page_size} params={{ kind, status, q, assigned }} />
    {!d.assignments_enabled && <p className="mt-3 text-[12.5px] text-stone">Reviewer assignment needs a one-time database update (python -m agents.supplier_discovery.portal_migration). Everything else works.</p>}
  </>;
}
