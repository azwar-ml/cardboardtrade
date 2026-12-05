import Link from "next/link";
import { notFound } from "next/navigation";
import { db, json } from "@/lib/trade/db";
import { requireUser } from "@/lib/trade/auth";
import { PageHead, Panel, Pill, fmtDateTime } from "@/components/console/ui";
import { Breadcrumbs, StatusBadge } from "@/components/console/workspace";
import { enquirySelect, eligibilityOf, type EnquiryRow } from "../../buyers/data";
import CreateRfq from "../CreateRfq";

export const metadata = { title: "Enquiry" };

export default async function Enquiry({ params }: { params: Promise<{ id: string }> }) {
  const user = await requireUser("buyerWork");
  const id = decodeURIComponent((await params).id);
  const e = db().prepare(enquirySelect("WHERE e.id = ?")).get(id) as EnquiryRow | undefined;
  if (!e) notFound();
  const isAdmin = user.role === "admin";
  const buyer = e.buyer_id ? (db().prepare("SELECT id,name,country,is_demo,status FROM buyers WHERE id=?").get(e.buyer_id) as { id: number; name: string; country: string; is_demo: number; status: string }) : null;
  const market = eligibilityOf(e.country);
  const buyerElig = buyer ? eligibilityOf(buyer.country, buyer.is_demo, buyer.status) : null;
  const files = json<string[]>(e.attachments, []);
  return <>
    <Breadcrumbs items={[{ label: "Enquiries", href: "/console/enquiries" }, { label: e.company }]} />
    <PageHead title={e.company} sub={`${e.first_name} ${e.last_name} · received ${fmtDateTime(e.received_at)}`}>
      {e.rfq_id && <StatusBadge status={e.rfq_state} />}
    </PageHead>
    <div className="grid gap-6 lg:grid-cols-[1.3fr_1fr]">
      <Panel className="p-5">
        <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
          <div><dt className="label-mono text-stone">Product</dt><dd>{e.product || "Not given"}</dd></div>
          <div><dt className="label-mono text-stone">Quantity</dt><dd>{e.quantity || "Not specified"}</dd></div>
          <div><dt className="label-mono text-stone">Email</dt><dd><a className="underline" href={`mailto:${e.email}`}>{e.email}</a></dd></div>
          <div><dt className="label-mono text-stone">Phone</dt><dd>{e.phone || "Not given"}</dd></div>
          <div><dt className="label-mono text-stone">Country</dt><dd>{e.country} <Pill tone={market.allowed ? "good" : "bad"} title={market.reason}>{market.allowed ? market.label : market.kind === "outside" ? "Outside target markets: not eligible" : "Unknown: not eligible"}</Pill></dd></div>
          <div><dt className="label-mono text-stone">Reference</dt><dd className="font-mono text-[12px]">{e.id}</dd></div>
          {e.subject && <div className="sm:col-span-2"><dt className="label-mono text-stone">Subject</dt><dd>{e.subject}</dd></div>}
          <div className="sm:col-span-2"><dt className="label-mono text-stone">Message</dt><dd className="whitespace-pre-wrap">{e.message}</dd></div>
          <div className="sm:col-span-2"><dt className="label-mono text-stone">Files</dt><dd>{files.length ? files.map((f) => isAdmin
            ? <Link key={f} className="mr-3 underline" href={`/api/console/files/${f.split("/").map(encodeURIComponent).join("/")}`}>{f.split("/").at(-1)}</Link>
            : <span key={f} className="mr-3 text-stone" title="Only admins can open enquiry files">{f.split("/").at(-1)} (admin only)</span>) : "No files attached"}</dd></div>
        </dl>
      </Panel>
      <div className="space-y-6">
        <Panel className="p-5">
          <p className="label-mono mb-3 text-stone">Buyer</p>
          {buyer && buyerElig ? <div className="grid gap-2 text-sm">
            <Link href={`/console/buyers/${buyer.id}`} className="font-medium underline">{buyer.name}</Link>
            <span className="text-stone">{buyer.country || "Country not set"}</span>
            <span><Pill tone={buyerElig.allowed ? "good" : "bad"}>{buyerElig.label}</Pill></span>
            {!buyerElig.allowed && <p className="text-[12.5px] text-stone">{buyerElig.reason} This buyer cannot be linked to an RFQ.</p>}
          </div> : <p className="text-sm text-stone">No buyer on file matches this company name or contact email. Add the buyer first if they should be linked to an RFQ.{isAdmin && <> <Link href="/console/buyers?add=1" className="underline">Add a buyer</Link></>}</p>}
        </Panel>
        <Panel className="p-5">
          <p className="label-mono mb-3 text-stone">RFQ</p>
          <CreateRfq enquiryId={e.id} company={e.company} email={e.email} existingRfq={e.rfq_id} admin={isAdmin} />
        </Panel>
      </div>
    </div>
  </>;
}
