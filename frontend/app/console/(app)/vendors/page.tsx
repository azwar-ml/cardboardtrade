import Link from "next/link";
import { redirect } from "next/navigation";
import { db } from "@/lib/trade/db";
import { requireUser } from "@/lib/trade/auth";
import { saveLegacy } from "@/lib/trade/legacy-actions";
import { LINES, ORIGIN_CITIES } from "@/lib/trade/catalog";
import { PageHead, Panel, Pill, Td, Th, fmtInt, statusTone } from "@/components/console/ui";
import { EmptyState, ErrorState, FilterBar, FilterField, Pagination, SummaryStrip, inputClass } from "@/components/console/workspace";
import { portalLabel, sourceLabel, VerifiedBadge } from "@/components/console/supplier-ui";
import { portalGet, toInt } from "@/lib/trade/supplier-workspace";

export const metadata = { title: "Supplier Directory" };

async function addVendor(fd: FormData) {
  "use server";
  await requireUser("admin");
  const field = (name: string) => String(fd.get(name) ?? "").trim() || null;
  const error = await saveLegacy("vendors", {name:field("name"),city:field("city") || "",website:field("website"),
    email:field("email"),phone:field("phone"),business_type:field("type") || "manufacturer",
    product_lines:fd.getAll("lines").map(String),notes:field("notes")});
  redirect(`/console/vendors?${error ? "add=1&saveError=" + encodeURIComponent(error) : "saved=1"}`);
}

type Row = { id: number; code: string; name: string; city: string; status: string; am_name: string | null; source: string; portal: string; verification: string; products: number; approved_products: number; catalog_products: number; verified_lots: number; last_confirmed: string | null; duplicates: number[] };
type Dir = { items: Row[]; total: number; page_size: number; summary: { total: number; verified: number; portal_active: number; with_verified_stock: number; awaiting_review: number; possible_duplicates: number } };

export default async function Vendors({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const user = await requireUser("inventory");
  const f = await searchParams;
  const page = toInt(f.page);
  const pick = (v: string | undefined, allowed: string[]) => allowed.find((x) => x === v) ?? "";
  const q = (f.q ?? "").slice(0, 160);
  const status = pick(f.status, ["prospect", "onboarding", "active", "blocked"]);
  const source = pick(f.source, ["manual", "discovery", "application"]);
  const portalState = pick(f.portal, ["none", "account_opened", "invited", "active", "suspended"]);
  const verification = pick(f.verification, ["not_submitted", "pending", "verified", "rejected", "changes_requested"]);
  const sort = pick(f.sort, ["name", "recent", "status", "lots", "confirmed"]) || "name";
  const keep: Record<string, string> = { q, status, source, portal: portalState, verification, sort };
  const flash = <>{f.saveError && <p role="alert">{f.saveError}</p>}{f.saved && <p role="status">Record added.</p>}</>;
  const head = (sub: string) => (
    <PageHead title="Supplier Directory" sub={sub}>
      {user.role === "admin" && <Link href="?add=1" className="btn btn-ink !h-10">Add vendor</Link>}
      {user.role === "admin" && <Link href="/console/vendors/onboarding" className="btn btn-line !h-10">Open supplier onboarding</Link>}
    </PageHead>
  );
  const addForm = f.add && user.role === "admin" && (
    <Panel className="mb-4 p-5">
      <form action={addVendor} className="grid gap-3 md:grid-cols-4">
        <div className="md:col-span-2"><label className="field-label">Company name</label><input name="name" required className="field" /></div>
        <div><label className="field-label">City</label><select name="city" className="field">{ORIGIN_CITIES.map((c) => <option key={c}>{c}</option>)}</select></div>
        <div><label className="field-label">Type</label><select name="type" className="field">{["manufacturer", "converter", "mill", "trader"].map((c) => <option key={c}>{c}</option>)}</select></div>
        <div><label className="field-label">Website</label><input name="website" className="field" /></div>
        <div><label className="field-label">Email</label><input name="email" type="email" className="field" /></div>
        <div><label className="field-label">Phone / WhatsApp</label><input name="phone" className="field" /></div>
        <div><label className="field-label">Notes</label><input name="notes" className="field" /></div>
        <fieldset className="md:col-span-4"><legend className="field-label">Product lines</legend><div className="flex flex-wrap gap-2">{LINES.map((l) => <label key={l} className="flex items-center gap-1.5 rounded-full px-2.5 py-1 text-sm ring-1 ring-line"><input type="checkbox" name="lines" value={l} className="accent-accent" />{l}</label>)}</div></fieldset>
        <div className="flex gap-2 md:col-span-4"><button className="btn btn-ink">Save vendor</button><Link href="/console/vendors" className="btn btn-line text-ink">Cancel</Link></div>
      </form>
    </Panel>
  );

  if (user.role !== "admin") {
    // Sales users see the basic list only; the portal columns need admin access.
    let rows = db().prepare("SELECT v.id, v.code, v.name, v.city, v.business_type, v.status, u.initials am FROM vendors v LEFT JOIN users u ON u.id = v.am_user_id ORDER BY v.name").all() as { id: number; code: string; name: string; city: string; business_type: string; status: string; am: string | null }[];
    if (q) rows = rows.filter((r) => (r.name + r.city).toLowerCase().includes(q.toLowerCase()));
    if (status) rows = rows.filter((r) => r.status === status);
    return <>{flash}{head(`${rows.length} suppliers.`)}
      <Panel className="overflow-x-auto"><table className="w-full"><thead><tr><Th>Code</Th><Th>Supplier</Th><Th>City</Th><Th>Type</Th><Th>Status</Th><Th>AM</Th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.id}><Td className="font-mono text-[12px]">{r.code}</Td><Td><Link href={`/console/vendors/${r.id}`} className="font-medium hover:underline">{r.name}</Link></Td><Td>{r.city}</Td><Td>{r.business_type}</Td><Td><Pill tone={statusTone(r.status)}>{r.status}</Pill></Td><Td>{r.am ?? "—"}</Td></tr>)}</tbody></table></Panel></>;
  }

  const query = new URLSearchParams({ page: String(page) });
  for (const [k, v] of Object.entries(keep)) if (v) query.set(k, v);
  const result = await portalGet<Dir>(`/admin/directory?${query}`);
  if (!result.ok) return <>{flash}{head("Every supplier record, wherever it came from.")}<ErrorState what="The supplier directory" failure={result} retryHref="/console/vendors" /></>;
  const d = result.data, s = d.summary;
  const filtered = Boolean(q || status || source || portalState || verification);
  return <>
    {flash}
    {head("Every supplier record in one place, whether it was added by hand, found by discovery or came from a public application. Contact details from public sources must be verified before quoting.")}
    {addForm}
    <SummaryStrip items={[
      { label: "Suppliers", value: s.total, href: "/console/vendors" }, { label: "Verified companies", value: s.verified, href: "?verification=verified" },
      { label: "Portal accounts active", value: s.portal_active, href: "?portal=active" }, { label: "With verified stock", value: s.with_verified_stock, href: "?sort=lots" },
      { label: "Awaiting review", value: s.awaiting_review, href: "/console/verification" }, { label: "Possible duplicates", value: s.possible_duplicates },
    ]} />
    <FilterBar resetHref="/console/vendors">
      <FilterField label="Name, city, email or product line"><input name="q" defaultValue={q} maxLength={160} className={`${inputClass} w-60`} /></FilterField>
      <FilterField label="Status"><select name="status" defaultValue={status} className={inputClass}><option value="">Any</option>{["prospect", "onboarding", "active", "blocked"].map((x) => <option key={x}>{x}</option>)}</select></FilterField>
      <FilterField label="Source"><select name="source" defaultValue={source} className={inputClass}><option value="">Any</option>{Object.entries(sourceLabel).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></FilterField>
      <FilterField label="Portal"><select name="portal" defaultValue={portalState} className={inputClass}><option value="">Any</option>{Object.entries(portalLabel).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></FilterField>
      <FilterField label="Verification"><select name="verification" defaultValue={verification} className={inputClass}><option value="">Any</option><option value="verified">Verified</option><option value="pending">Pending review</option><option value="changes_requested">Changes requested</option><option value="rejected">Rejected</option><option value="not_submitted">Not submitted</option></select></FilterField>
      <FilterField label="Sort by"><select name="sort" defaultValue={sort} className={inputClass}><option value="name">Name</option><option value="recent">Newest</option><option value="status">Status</option><option value="lots">Verified lots</option><option value="confirmed">Stock last confirmed</option></select></FilterField>
    </FilterBar>
    <Panel className="overflow-x-auto">
      {d.items.length === 0 ? <EmptyState title={filtered ? "No supplier matches these filters" : "No suppliers yet"} actions={<Link className="btn btn-ink !h-9 !px-3 text-sm" href={filtered ? "/console/vendors" : "?add=1"}>{filtered ? "Clear filters" : "Add a supplier"}</Link>}>{filtered ? "Try fewer filters." : "Add a supplier by hand, run Supplier Discovery, or wait for a public application."}</EmptyState> : (
        <table className="w-full text-left">
          <thead><tr><Th>Supplier</Th><Th>City</Th><Th>Source</Th><Th>Status</Th><Th>Portal</Th><Th>Verification</Th><Th className="text-right">Products</Th><Th className="text-right">Verified lots</Th><Th>Stock confirmed</Th><Th>Manager</Th></tr></thead>
          <tbody>{d.items.map((r) => (
            <tr key={r.id} className="hover:bg-bone/60">
              <Td><Link href={`/console/vendors/${r.id}`} className="font-medium hover:underline">{r.name}</Link><div className="font-mono text-[11.5px] text-stone">{r.code}</div>
                {r.duplicates.length > 0 && <div className="text-[12px] text-[#9a4a12]">Possible duplicate of {r.duplicates.map((x) => <Link key={x} className="underline" href={`/console/vendors/${x}`}>#{x} </Link>)}</div>}</Td>
              <Td>{r.city}</Td><Td>{sourceLabel[r.source]}</Td><Td><Pill tone={statusTone(r.status)}>{r.status}</Pill></Td>
              <Td>{portalLabel[r.portal]}</Td><Td><VerifiedBadge state={r.verification} /></Td>
              <Td className="text-right tabular-nums">{r.approved_products}/{r.products}{r.catalog_products ? ` · ${r.catalog_products} cat.` : ""}</Td>
              <Td className="text-right tabular-nums">{r.verified_lots ? fmtInt(r.verified_lots) : "—"}</Td><Td>{r.last_confirmed ?? "—"}</Td><Td>{r.am_name ?? "—"}</Td>
            </tr>))}</tbody>
        </table>
      )}
    </Panel>
    <Pagination page={page} total={d.total} pageSize={d.page_size} params={keep} />
  </>;
}
