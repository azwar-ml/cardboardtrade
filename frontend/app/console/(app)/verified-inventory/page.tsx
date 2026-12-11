import Link from "next/link";
import { PageHead, Panel, Td, Th, fmtInt } from "@/components/console/ui";
import { EmptyState, ErrorState, FilterBar, FilterField, Pagination, StatusBadge, SummaryStrip, inputClass } from "@/components/console/workspace";
import { requireUser } from "@/lib/trade/auth";
import { portalGet, toInt } from "@/lib/trade/supplier-workspace";

export const metadata = { title: "Verified Virtual Inventory" };

type Lot = {
  id: number; vendor_id: number; supplier: string; product: string; category: string; material: string; gsm: number | null; ply: number | null;
  length_mm: number; width_mm: number; height_mm: number; quantity: number; moq: number; price: string; currency: string; warehouse: string;
  lead_days?: number; confirmed: string; valid_until: string; freshness: string; confirmed_age_days: number | null; price_days_left: number | null;
};
type Data = {
  items: Lot[]; total: number; page_size: number; suppliers: { id: number; name: string }[]; categories: string[];
  summary: { lots: number; pieces: number; suppliers: number; expiring: number; cbm: number; approved_not_current: number; awaiting_review: number };
};

export default async function VerifiedInventory({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const user = await requireUser("supplierCosts");
  const f = await searchParams;
  const page = toInt(f.page);
  const q = (f.q ?? "").slice(0, 160), category = (f.category ?? "").slice(0, 120);
  const freshness = ["fresh", "aging", "expiring"].find((x) => x === f.freshness) ?? "";
  const sort = ["confirmed", "quantity", "price", "supplier"].find((x) => x === f.sort) ?? "confirmed";
  const currency = ["PKR", "USD", "EUR", "GBP", "AED"].find((x) => x === f.currency) ?? "";
  const vendor = /^\d{1,12}$/.test(f.vendor_id ?? "") ? f.vendor_id! : "";
  const minQty = /^\d{1,12}$/.test(f.min_qty ?? "") ? f.min_qty! : "";
  const filters: Record<string, string> = { q, category, freshness, sort, currency, vendor_id: vendor, min_qty: minQty };
  const query = new URLSearchParams({ page: String(page) });
  for (const [k, v] of Object.entries(filters)) if (v) query.set(k, v);
  const result = await portalGet<Data>(`/admin/inventory?${query}`);
  const head = <PageHead title="Verified Virtual Inventory" sub="Ready stock that is currently verified: company, document, product and stock approved by a reviewer, confirmed in the last 7 days, price still valid. Nothing else appears here." />;
  if (!result.ok) return <>{head}<ErrorState what="Verified inventory" failure={result} retryHref="/console/verified-inventory" /></>;
  const d = result.data, s = d.summary;
  const filtered = Object.values(filters).some((v, i) => v && i !== 3);
  return <>
    {head}
    <SummaryStrip items={[
      { label: "Verified lots", value: s.lots }, { label: "Pieces", value: fmtInt(s.pieces) }, { label: "Suppliers", value: s.suppliers },
      { label: "Price expiring (14 d)", value: s.expiring, href: "?freshness=expiring" },
      { label: "Approved, no longer current", value: s.approved_not_current }, { label: "Awaiting review", value: s.awaiting_review, href: "/console/verification?kind=stock" },
    ]} />
    <FilterBar resetHref="/console/verified-inventory">
      <FilterField label="Product, supplier or location"><input name="q" defaultValue={q} maxLength={160} className={`${inputClass} w-56`} /></FilterField>
      <FilterField label="Supplier"><select name="vendor_id" defaultValue={vendor} className={inputClass}><option value="">All suppliers</option>{d.suppliers.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></FilterField>
      <FilterField label="Category or material"><input name="category" list="cats" defaultValue={category} className={`${inputClass} w-40`} /></FilterField>
      <datalist id="cats">{d.categories.map((c) => <option key={c} value={c} />)}</datalist>
      <FilterField label="Freshness"><select name="freshness" defaultValue={freshness} className={inputClass}><option value="">Any</option><option value="fresh">Confirmed in last 2 days</option><option value="aging">Older confirmation</option><option value="expiring">Price expires within 14 days</option></select></FilterField>
      <FilterField label="Minimum pieces available"><input name="min_qty" type="number" min={0} defaultValue={minQty} className={`${inputClass} w-32`} /></FilterField>
      <FilterField label="Currency"><select name="currency" defaultValue={currency} className={inputClass}><option value="">Any</option>{["PKR", "USD", "EUR", "GBP", "AED"].map((c) => <option key={c}>{c}</option>)}</select></FilterField>
      <FilterField label="Sort by"><select name="sort" defaultValue={sort} className={inputClass}><option value="confirmed">Last confirmed</option><option value="quantity">Quantity</option><option value="price">Unit price</option><option value="supplier">Supplier</option></select></FilterField>
    </FilterBar>
    <Panel className="overflow-x-auto">
      {d.items.length === 0 ? (
        <EmptyState title={filtered ? "No verified lot matches these filters" : "No verified stock yet"}
          actions={<><Link className="btn btn-ink !h-9 !px-3 text-sm" href="/console/verification?kind=stock">Verification Center</Link><Link className="btn !h-9 !px-3 text-sm" href="/console/uploads">Catalog and list uploads</Link><Link className="btn !h-9 !px-3 text-sm" href="/console/admin/agents/supplier-stock">Stock Monitor</Link></>}>
          {filtered ? "Clear a filter to see more." : <>A stock lot becomes verified when a reviewer approves the supplier&apos;s company profile, a business document, the product and the stock lot, the supplier confirmed the quantity in the last 7 days, and the price is still valid. {s.awaiting_review > 0 && <>{s.awaiting_review} stock lot(s) are waiting for review now. </>}{s.approved_not_current > 0 && <>{s.approved_not_current} approved lot(s) are no longer current because they went stale or expired; ask the supplier to reconfirm.</>}</>}
        </EmptyState>
      ) : (
        <table className="w-full text-left">
          <thead><tr><Th>Product</Th><Th>Supplier</Th><Th>Category / material</Th><Th>Size (mm) · GSM · ply</Th><Th className="text-right">Available</Th><Th className="text-right">MOQ</Th><Th className="text-right">Unit price</Th><Th>Location</Th><Th>Lead time</Th><Th>Last confirmed</Th><Th>Status</Th></tr></thead>
          <tbody>{d.items.map((l) => (
            <tr key={l.id} className="hover:bg-bone/60">
              <Td>{user.role === "admin" ? <Link className="font-medium hover:underline" href={`/console/verified-inventory/${l.id}`}>{l.product}</Link> : l.product}</Td>
              <Td><Link className="hover:underline" href={`/console/vendors/${l.vendor_id}`}>{l.supplier}</Link></Td>
              <Td>{[l.category, l.material].filter(Boolean).join(" · ") || "—"}</Td>
              <Td>{l.length_mm} × {l.width_mm} × {l.height_mm}{l.gsm ? ` · ${l.gsm} gsm` : ""}{l.ply ? ` · ${l.ply}-ply` : ""}</Td>
              <Td className="text-right tabular-nums">{fmtInt(l.quantity)}</Td><Td className="text-right tabular-nums">{fmtInt(l.moq)}</Td>
              <Td className="text-right tabular-nums">{l.price} {l.currency}</Td><Td>{l.warehouse}</Td><Td>{l.lead_days != null ? `${l.lead_days} d` : "—"}</Td>
              <Td>{l.confirmed}<div className="text-[12px] text-stone">{l.confirmed_age_days === 0 ? "today" : `${l.confirmed_age_days} d ago`}</div></Td>
              <Td><StatusBadge status={l.freshness === "expiring" ? "expiring" : l.freshness === "fresh" ? "fresh" : "stale"} title={`Price valid until ${l.valid_until}`} /></Td>
            </tr>))}</tbody>
        </table>
      )}
    </Panel>
    <Pagination page={page} total={d.total} pageSize={d.page_size} params={filters} />
  </>;
}
