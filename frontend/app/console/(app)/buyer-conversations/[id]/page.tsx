import Link from "next/link";
import { notFound } from "next/navigation";
import CustomerDelivery from "@/components/CustomerDelivery";
import DealConversation from "@/components/DealConversation";
import BuyerQuoteCard from "@/components/BuyerQuoteCard";
import { PageHead } from "@/components/console/ui";
import { requireUser } from "@/lib/trade/auth";
import { appointmentForm, type Deal, dealQuotes, formText, saveDeal, shareDocument, staffDeal, validDealId } from "@/lib/trade/deal-thread";

export const metadata = { title: "Buyer RFQ conversation" };

async function message(id: string, form: FormData) {
  "use server";
  await saveDeal("staff", id, "/messages", { action_key: formText(form, "action_key"), text: formText(form, "text") });
}
async function appointment(id: string, form: FormData) {
  "use server";
  await saveDeal("staff", id, "/appointments", appointmentForm(form));
}
async function cancel(id: string, form: FormData) {
  "use server";
  await saveDeal("staff", id, "/appointments/cancel", {
    action_key: formText(form, "action_key"), expected_id: Number(form.get("expected_id")), note: formText(form, "note"),
  });
}
async function assign(id: string, form: FormData) {
  "use server";
  await requireUser("admin");
  await saveDeal("staff", id, "/assignment", { user_id: Number(form.get("user_id")) || null });
}

async function publish(id: string, form: FormData) {
  "use server";
  await requireUser("admin");
  await saveDeal("staff", id, "/quote", { export_id: Number(form.get("export_id")) });
}

async function share(id: string, form: FormData) {
  "use server";
  await shareDocument("staff", id, form);
}

async function publishDelivery(id: string, form: FormData) {
  "use server";
  await saveDeal("staff", id, "/delivery", {
    status: formText(form, "status"), expected_date: formText(form, "expected_date") || null,
    tracking_reference: formText(form, "tracking_reference"), note: formText(form, "note"),
  });
}

export default async function StaffConversationPage({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ error?: string }> }) {
  const user = await requireUser("buyerConversation");
  const { id } = await params;
  if (!validDealId(id)) notFound();
  const [response, query] = await Promise.all([staffDeal("/" + id).catch(() => null), searchParams]);
  if (response?.status === 404) notFound();
  const deal = response?.ok ? await response.json() as Deal : null;
  return <>
    <Link className="mb-4 inline-block underline" href="/console/buyer-conversations">Back to buyer conversations</Link>
    <PageHead title={id} sub={deal ? `${deal.company} · ${deal.state}` : undefined}>
      <Link className="btn btn-line" href="/console/admin/agents/buyer-matching">Open Buyer Match Assistant</Link>
      {user.role !== "supplier_manager" && <Link className="btn btn-line" href={`/console/admin/agents/buyer-rfq?rfq=${id}`}>Open RFQ Triage</Link>}
    </PageHead>
    {query.error && <p role="alert" className="mb-3 text-red-800">{query.error.slice(0, 280)}</p>}
    {deal ? <>
      {deal.assignees && <form action={assign.bind(null, id)} className="mb-4 flex flex-wrap items-end gap-2">
        <label className="grid gap-1 text-sm">Assigned staff<select className="field" name="user_id" defaultValue={deal.staff_id ?? ""}>
          <option value="">Unassigned</option>{deal.assignees.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
        <button className="btn btn-line">Save assignment</button>
      </form>}
      {deal.can_publish_quote && <form action={publish.bind(null, id)} className="mb-4 flex flex-wrap items-end gap-2">
        <label className="grid gap-1 text-sm">Approved export quote number<input type="number" name="export_id" className="field" min={1} required /></label>
        <button className="btn btn-line">Publish quotation to buyer</button>
      </form>}
      {dealQuotes(deal).map((quote) => <div key={quote.reference} className="mb-4"><BuyerQuoteCard quote={quote} /></div>)}
      <CustomerDelivery deal={deal} share={share.bind(null, id)} update={publishDelivery.bind(null, id)} />
      <DealConversation deal={deal} isStaff message={message.bind(null, id)} appointment={appointment.bind(null, id)} cancel={cancel.bind(null, id)} />
    </> : <p role="alert">Could not load this conversation. Try again.</p>}
  </>;
}
