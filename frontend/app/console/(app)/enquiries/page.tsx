import Link from "next/link";
import { db } from "@/lib/trade/db";
import { requireUser } from "@/lib/trade/auth";
import { PageHead, Panel, Pill, Td, Th, fmtDateTime } from "@/components/console/ui";
import { EmptyState, FilterBar, FilterField, Pagination, StatusBadge, SummaryStrip, inputClass } from "@/components/console/workspace";
import { enquirySelect, eligibilityOf, type EnquiryRow } from "../buyers/data";

export const metadata = { title: "Enquiries" };
const PAGE = 25;
type Params = { q?: string; country?: string; rfq?: string; page?: string };

export default async function Enquiries({ searchParams }: { searchParams: Promise<Params> }) {
  await requireUser("buyerWork");
  const f = await searchParams;
  const all = db().prepare(enquirySelect("", "ORDER BY e.received_at DESC")).all() as EnquiryRow[];
  const countries = [...new Set(all.map((r) => r.country).filter(Boolean))].sort();
  const q = (f.q ?? "").trim().toLowerCase();
  const rows = all.filter((r) =>
    (!q || [r.company, r.first_name, r.last_name, r.email, r.product, r.subject, r.id].join(" ").toLowerCase().includes(q)) &&
    (!f.country || r.country === f.country) &&
    (!f.rfq || (f.rfq === "yes" ? !!r.rfq_id : !r.rfq_id)));
  const page = Math.max(1, Number(f.page) || 1);
  const view = rows.slice((page - 1) * PAGE, page * PAGE);
  const keep = { q: f.q, country: f.country, rfq: f.rfq };
  return <>
    <PageHead title="Enquiries" sub="Website enquiries saved for operator follow-up. Open one to see the buyer, create an RFQ and read the message." />
    <SummaryStrip items={[
      { label: "Enquiries", value: all.length },
      { label: "With an RFQ", value: all.filter((r) => r.rfq_id).length, href: "?rfq=yes" },
      { label: "No RFQ yet", value: all.filter((r) => !r.rfq_id).length, href: "?rfq=no" },
      { label: "Known buyer", value: all.filter((r) => r.buyer_id).length },
      { label: "With files", value: all.filter((r) => r.attachments && r.attachments !== "[]").length },
    ]} />
    <FilterBar resetHref="/console/enquiries">
      <FilterField label="Search"><input name="q" defaultValue={f.q} placeholder="Company, name, email, product" className={inputClass + " w-64"} /></FilterField>
      <FilterField label="Country"><select name="country" defaultValue={f.country ?? ""} className={inputClass}><option value="">All countries</option>{countries.map((c) => <option key={c}>{c}</option>)}</select></FilterField>
      <FilterField label="RFQ"><select name="rfq" defaultValue={f.rfq ?? ""} className={inputClass}><option value="">All</option><option value="yes">RFQ created</option><option value="no">No RFQ yet</option></select></FilterField>
    </FilterBar>
    <Panel className="overflow-x-auto">
      <table className="w-full text-left"><thead><tr><Th>Received</Th><Th>Company</Th><Th>Request</Th><Th>Market</Th><Th>RFQ</Th><Th>Files</Th></tr></thead>
        <tbody>{view.map((r) => {
          const files = (() => { try { return JSON.parse(r.attachments) as string[]; } catch { return []; } })();
          const market = eligibilityOf(r.country);
          return <tr key={r.id} className="hover:bg-bone/60">
            <Td className="whitespace-nowrap"><Link href={`/console/enquiries/${encodeURIComponent(r.id)}`} className="font-medium underline">{fmtDateTime(r.received_at)}</Link><span className="block font-mono text-[10px] text-stone">{r.id}</span></Td>
            <Td>{r.company}<span className="block text-xs text-stone">{r.first_name} {r.last_name} · {r.email}</span></Td>
            <Td>{r.product || "—"}<span className="block text-xs text-stone">{r.quantity || "Quantity not specified"}</span></Td>
            <Td>{r.country}<span className="block"><Pill tone={market.allowed ? "good" : "bad"} title={market.reason}>{market.allowed ? "Target market" : market.kind === "outside" ? "Outside target" : "Unknown"}</Pill></span></Td>
            <Td>{r.rfq_id ? <><StatusBadge status={r.rfq_state} /><span className="block font-mono text-[10px] text-stone">{r.rfq_id}</span></> : <Pill tone="muted">none</Pill>}</Td>
            <Td>{files.length ? `${files.length} file${files.length > 1 ? "s" : ""}` : "—"}</Td>
          </tr>;
        })}</tbody></table>
      {!view.length && <EmptyState title={all.length ? "No enquiries match these filters" : "No website enquiries yet"} actions={all.length ? <Link href="/console/enquiries" className="btn">Reset filters</Link> : undefined}>{all.length ? `${all.length} enquiries exist. Reset the filters to see them.` : "When a buyer submits the website enquiry form it appears here."}</EmptyState>}
    </Panel>
    <Pagination page={page} total={rows.length} pageSize={PAGE} params={keep} />
  </>;
}
