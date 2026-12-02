import Link from "next/link";
import { PageHead, Panel, Pill, Td, Th, fmtDateTime } from "@/components/console/ui";
import { EmptyState, ErrorState, FilterBar, FilterField, Pagination, SummaryStrip, inputClass } from "@/components/console/workspace";
import { ApplicationStatus } from "@/components/console/supplier-ui";
import { requireUser } from "@/lib/trade/auth";
import { applicationsGet, toInt } from "@/lib/trade/supplier-workspace";

export const metadata = { title: "Supplier Enquiries" };

type Row = { id: string; company: string; email: string; status: string; created_at: string; duplicate_of: string | null; assigned_to: number | null; assigned_name: string | null; city: string | null; categories: string | null; vendor_id: number | null };
type Data = { items: Row[]; more: boolean; total: number; page_size: number; counts: Record<string, number>; overall: number; duplicates: number; unassigned: number; statuses: string[] };

export default async function SupplierEnquiries({ searchParams }: { searchParams: Promise<{ q?: string; page?: string; status?: string; assigned?: string }> }) {
  await requireUser("admin");
  const f = await searchParams;
  const q = typeof f.q === "string" ? f.q.slice(0, 160) : "";
  const status = typeof f.status === "string" ? f.status.slice(0, 40) : "";
  const assigned = f.assigned === "none" ? "none" : "";
  const page = toInt(f.page);
  const query = new URLSearchParams({ q, page: String(page) });
  if (status) query.set("status", status);
  if (assigned) query.set("assigned", assigned);
  const result = await applicationsGet<Data>(`/applications?${query}`);
  const keep = { q, status, assigned };
  const head = <PageHead title="Supplier Enquiries" sub="Applications submitted through the public Become a Supplier form. Review each one, then approve it so the supplier can be invited." >
    <Link href="/become-a-supplier" className="btn btn-line !h-10 text-ink" target="_blank">Open public form</Link>
  </PageHead>;
  if (!result.ok) return <>{head}<ErrorState what="Supplier enquiries" failure={result} retryHref="/console/supplier-enquiries" /></>;
  const d = result.data;
  const c = d.counts;
  const count = (...names: string[]) => names.reduce((sum, name) => sum + (c[name] ?? 0), 0);
  const filtered = Boolean(q || status || assigned);
  return <>
    {head}
    <SummaryStrip items={[
      { label: "All applications", value: d.overall, href: "/console/supplier-enquiries" },
      { label: "New", value: count("Enquiry received"), href: "?status=Enquiry%20received" },
      { label: "In review", value: count("Under initial review", "Contacted"), href: "?status=Under%20initial%20review" },
      { label: "Waiting on supplier", value: count("More information requested", "Changes requested"), href: "?status=More%20information%20requested" },
      { label: "Approved", value: count("Approved"), href: "?status=Approved" },
      { label: "Rejected", value: count("Rejected"), href: "?status=Rejected" },
    ]} />
    <p className="-mt-2 mb-4 text-[12.5px] text-stone">{d.unassigned} without a reviewer · {d.duplicates} flagged as possible duplicates</p>
    <FilterBar resetHref="/console/supplier-enquiries">
      <FilterField label="Company, email or reference"><input name="q" defaultValue={q} maxLength={160} className={`${inputClass} w-64`} /></FilterField>
      <FilterField label="Status"><select name="status" defaultValue={status} className={inputClass}><option value="">Any status</option>{d.statuses.map((s) => <option key={s}>{s}</option>)}</select></FilterField>
      <FilterField label="Reviewer"><select name="assigned" defaultValue={assigned} className={inputClass}><option value="">Anyone</option><option value="none">Unassigned</option></select></FilterField>
    </FilterBar>
    <Panel className="overflow-x-auto">
      {d.items.length === 0 ? (
        <EmptyState title={filtered ? "No applications match these filters" : "No supplier applications yet"}
          actions={filtered ? <Link className="btn btn-ink !h-9 !px-3 text-sm" href="/console/supplier-enquiries">Clear filters</Link> : <Link className="btn btn-ink !h-9 !px-3 text-sm" href="/become-a-supplier" target="_blank">Open the public form</Link>}>
          {filtered ? "Try a shorter search or a different status." : "Applications appear here as soon as a supplier submits the public Become a Supplier form. Each one gets a reference number and is checked for duplicates."}
        </EmptyState>
      ) : (
        <table className="w-full text-left">
          <thead><tr><Th>Reference</Th><Th>Company</Th><Th>Location and products</Th><Th>Received</Th><Th>Status</Th><Th>Reviewer</Th><Th>Checks</Th></tr></thead>
          <tbody>{d.items.map((row) => (
            <tr key={row.id} className="hover:bg-bone/60">
              <Td className="font-mono text-[12px]"><Link className="underline" href={`/console/supplier-enquiries/${row.id}`}>{row.id.slice(0, 8)}</Link></Td>
              <Td><Link className="font-medium hover:underline" href={`/console/supplier-enquiries/${row.id}`}>{row.company}</Link><div className="text-[12px] text-stone">{row.email}</div></Td>
              <Td className="max-w-[18rem] whitespace-normal"><div>{row.city ?? "—"}</div><div className="truncate text-[12px] text-stone">{row.categories ?? ""}</div></Td>
              <Td>{fmtDateTime(row.created_at)}</Td>
              <Td><ApplicationStatus status={row.status} /></Td>
              <Td>{row.assigned_name ?? <span className="text-stone">Unassigned</span>}</Td>
              <Td><div className="flex flex-wrap gap-1">
                {row.duplicate_of && <Link href={`/console/supplier-enquiries/${row.duplicate_of}`}><Pill tone="warn">Possible duplicate</Pill></Link>}
                {row.vendor_id && <Link href={`/console/vendors/${row.vendor_id}`}><Pill tone="good">Supplier record</Pill></Link>}
                {!row.duplicate_of && !row.vendor_id && <span className="text-[12px] text-stone">No duplicate found</span>}
              </div></Td>
            </tr>))}</tbody>
        </table>
      )}
    </Panel>
    <Pagination page={page} more={d.more} total={d.total} pageSize={d.page_size} params={keep} />
  </>;
}
