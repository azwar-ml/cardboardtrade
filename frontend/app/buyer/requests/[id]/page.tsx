import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import CustomerDelivery from "@/components/CustomerDelivery";
import DealConversation from "@/components/DealConversation";
import BuyerQuoteCard from "@/components/BuyerQuoteCard";
import { appointmentForm, buyerDeal, type Deal, dealQuotes, formText, saveDeal, shareDocument, validDealId } from "@/lib/trade/deal-thread";

export const metadata = { title: "Your request · Cardboard Package", robots: { index: false, follow: false } };

async function message(id: string, form: FormData) {
  "use server";
  await saveDeal("buyer", id, "/messages", { action_key: formText(form, "action_key"), text: formText(form, "text") });
}

async function appointment(id: string, form: FormData) {
  "use server";
  await saveDeal("buyer", id, "/appointments", appointmentForm(form));
}

async function respond(id: string, reference: string, form: FormData) {
  "use server";
  if (!/^QUOTE-[A-F0-9]{16}$/.test(reference)) notFound();
  await saveDeal("buyer", id, `/quote/${reference}/reply`, { response: formText(form, "decision") });
}

async function share(id: string, form: FormData) {
  "use server";
  await shareDocument("buyer", id, form);
}

export default async function BuyerRequestPage({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ error?: string }> }) {
  const { id } = await params;
  if (!validDealId(id)) notFound();
  const [response, query] = await Promise.all([buyerDeal("/" + id).catch(() => null), searchParams]);
  if (response?.status === 401) redirect("/login?account=buyer");
  if (response?.status === 404) notFound();
  const deal = response?.ok ? await response.json() as Deal : null;
  return <main id="main" className="wrap grid gap-4 py-12">
      <Link className="underline" href="/buyer">Back to your requests</Link>
      <h1 className="font-display text-4xl font-semibold">{id}</h1>
      {query.error && <p role="alert" className="text-red-800">{query.error.slice(0, 280)}</p>}
      {deal ? <><p>{deal.state}</p>
        {dealQuotes(deal).map((quote) => <BuyerQuoteCard key={quote.reference} quote={quote} respond={respond.bind(null, id, quote.reference)} />)}
        <CustomerDelivery deal={deal} share={share.bind(null, id)} />
        <DealConversation deal={deal} isStaff={false}
        message={message.bind(null, id)} appointment={appointment.bind(null, id)} /></>
        : <p role="alert">Could not load this conversation. Try again.</p>}
    </main>;
}
