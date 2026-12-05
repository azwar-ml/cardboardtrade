import Link from "next/link";
import { notFound } from "next/navigation";
import { PageHead, Panel, Td, Th, fmtDateTime } from "@/components/console/ui";
import { Breadcrumbs, ErrorState, StatusBadge } from "@/components/console/workspace";
import { Fact, Section } from "@/components/console/supplier-ui";
import { requireUser } from "@/lib/trade/auth";
import { BuyerListingControls } from "@/components/console/BuyerListingControls";
import { cleanMessage, portalGet } from "@/lib/trade/supplier-workspace";

export const metadata = { title: "Verified lot" };

type Rec = { id: number; title: string; status: string; payload: Record<string, string | number | null> };
type Detail = {
  record: Rec & { kind: string; vendor_id: number }; vendor: { id: number; name: string }; verified: boolean;
  checks: { label: string; ok: boolean }[] | null;
  revisions: { id: number; payload: Record<string, string | number>; created_at: string; decision: string | null; reason: string | null }[];
  reviews: { id: number; decision: string; reason: string; created_at: string; actor_name: string | null; revision_id: number }[];
  related: { company: Rec | null; parent: Rec | null; documents: Rec[] };
};

export default async function VerifiedLot({ params, searchParams }: {
  params: Promise<{ id: string }>; searchParams: Promise<{ ok?: string; err?: string }>;
}) {
  await requireUser("admin");
  const { id } = await params;
  if (!/^\d{1,12}$/.test(id)) notFound();
  const [result, query] = await Promise.all([
    portalGet<Detail>(`/admin/records/${id}`),
    searchParams,
  ]);
  if (!result.ok && result.status === 404) notFound();
  const crumbs = <Breadcrumbs items={[{ label: "Verified Virtual Inventory", href: "/console/verified-inventory" }, { label: `Lot ${id}` }]} />;
  if (!result.ok) return <>{crumbs}<ErrorState what="This stock lot" failure={result} retryHref={`/console/verified-inventory/${id}`} /></>;
  const d = result.data;
  if (d.record.kind !== "stock") notFound();
  const p = d.record.payload;
  const volume = Number(p.length_mm) * Number(p.width_mm) * Number(p.height_mm) * Number(p.quantity) / 1e9;
  return <>
    {crumbs}
    <PageHead title={d.record.title} sub={<>Supplier <Link className="underline" href={`/console/vendors/${d.vendor.id}`}>{d.vendor.name}</Link></>}>
      <StatusBadge status={d.verified ? "verified" : "unverified"} />
      <Link className="btn btn-line !h-9 !px-3 text-sm text-ink" href={`/console/verification/${id}`}>Open in Verification Center</Link>
    </PageHead>
    {!d.verified && <p role="status" className="mb-4 rounded-[8px] border border-[#f3cfb2] bg-[#fdf1e7] px-4 py-3 text-sm text-[#9a4a12]">This lot is not currently verified inventory. See the checks below for the reason.</p>}
    {query.ok && <p role="status" className="mb-4 text-sm">{cleanMessage(query.ok)}</p>}
    {query.err && <p role="alert" className="mb-4 text-sm text-red-800">{cleanMessage(query.err)}</p>}
    <BuyerListingControls id={id} returnTo={`/console/verified-inventory/${id}`} />
    <div className="grid gap-4 lg:grid-cols-2">
      <Section title="Lot details">
        <dl>
          <Fact label="Availability">{String(p.availability ?? "")}</Fact><Fact label="Quantity">{String(p.quantity ?? "")}</Fact><Fact label="MOQ">{String(p.moq ?? "")}</Fact>
          <Fact label="Unit price">{p.price ? `${p.price} ${p.currency}` : null}</Fact><Fact label="Price valid until">{String(p.valid_until ?? "")}</Fact><Fact label="Last confirmed">{String(p.confirmed ?? "")}</Fact>
          <Fact label="Dimensions">{`${p.length_mm} × ${p.width_mm} × ${p.height_mm} mm`}</Fact><Fact label="Volume of the lot">{Number.isFinite(volume) ? `${volume.toFixed(2)} m³ (from the dimensions and quantity)` : null}</Fact>
          <Fact label="Location">{String(p.warehouse ?? "")}</Fact><Fact label="Lead time">{p.lead_days != null ? `${p.lead_days} days` : null}</Fact>
          <Fact label="Confirmation evidence">{String(p.evidence ?? "")}</Fact>
          {d.related.parent && <Fact label="Product"><Link className="underline" href={`/console/verification/${d.related.parent.id}`}>{d.related.parent.title}</Link>{d.related.parent.payload.category ? ` · ${d.related.parent.payload.category}` : ""}{d.related.parent.payload.material ? ` · ${d.related.parent.payload.material}` : ""}{d.related.parent.payload.gsm ? ` · ${d.related.parent.payload.gsm} gsm` : ""}{d.related.parent.payload.ply ? ` · ${d.related.parent.payload.ply}-ply` : ""}</Fact>}
        </dl>
      </Section>
      <Section title="Verification evidence" note="Each item was approved by a reviewer. All must be current.">
        {d.checks && <ul className="mb-4 grid gap-1.5 text-sm">{d.checks.map((c) => <li key={c.label} className="flex gap-2"><span className={c.ok ? "text-[#1f6b3a]" : "text-[#a12d16]"}>{c.ok ? "Pass" : "Fail"}</span><span>{c.label}</span></li>)}</ul>}
        <ul className="grid gap-1.5 border-t border-line pt-3 text-sm">
          {d.related.company && <li>Company: <Link className="underline" href={`/console/verification/${d.related.company.id}`}>{d.related.company.title}</Link> <StatusBadge status={d.related.company.status} /></li>}
          {d.related.documents.map((x) => <li key={x.id}>Document: <Link className="underline" href={`/console/verification/${x.id}`}>{x.title}</Link> <StatusBadge status={x.status} /></li>)}
        </ul>
      </Section>
    </div>
    <Section title="Stock update history" note="Every quantity, price or date the supplier submitted, newest first." className="mt-4">
      <Panel className="overflow-x-auto"><table className="w-full text-left"><thead><tr><Th>Version</Th><Th>Submitted</Th><Th>Quantity</Th><Th>Price</Th><Th>Confirmed</Th><Th>Valid until</Th><Th>Decision</Th></tr></thead>
        <tbody>{d.revisions.map((v) => <tr key={v.id}><Td>#{v.id}</Td><Td>{fmtDateTime(v.created_at)}</Td><Td>{v.payload.quantity}</Td><Td>{v.payload.price} {v.payload.currency}</Td><Td>{v.payload.confirmed}</Td><Td>{v.payload.valid_until}</Td><Td>{v.decision ?? "Pending"}</Td></tr>)}</tbody></table></Panel>
      {d.reviews.length > 0 && <ul className="mt-3 grid gap-1 text-sm text-stone">{d.reviews.map((r) => <li key={r.id}>{r.decision} on #{r.revision_id} by {r.actor_name ?? "Admin"} · {fmtDateTime(r.created_at)}</li>)}</ul>}
    </Section>
  </>;
}
