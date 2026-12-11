import { randomUUID } from "node:crypto";
import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { PageHead, Panel } from "@/components/console/ui";
import { financeRequest, isQuoteReference, type FinanceLedger } from "@/lib/trade/finance";
import { formText } from "@/lib/trade/deal-thread";

export const metadata = { title: "Buyer receivables" };

async function save(reference: string, path: string, body: Record<string, string>) {
  if (!isQuoteReference(reference)) notFound();
  const response = await financeRequest(`/${reference}${path}`, body);
  const back = `/console/finance/${reference}`;
  if (!response?.ok) {
    const result = await response?.json().catch(() => null);
    const message = typeof result?.detail === "string" ? result.detail : "Check the form values and try again.";
    redirect(`${back}?${new URLSearchParams({ error: message.slice(0, 280) })}`);
  }
  redirect(back);
}

async function invoice(reference: string, form: FormData) {
  "use server";
  await save(reference, "/invoice", {
    number: formText(form, "number"), issued_on: formText(form, "issued_on"), due_on: formText(form, "due_on"),
  });
}

async function payment(reference: string, actionKey: string, form: FormData) {
  "use server";
  await save(reference, "/payments", {
    action_key: actionKey, reference: formText(form, "reference"),
    amount: formText(form, "amount"), received_on: formText(form, "received_on"),
  });
}

async function reverse(reference: string, id: number, form: FormData) {
  "use server";
  await save(reference, `/payments/${id}/reverse`, { reason: formText(form, "reason") });
}

export default async function FinanceLedgerPage({ params, searchParams }: {
  params: Promise<{ reference: string }>;
  searchParams: Promise<{ error?: string }>;
}) {
  const [{ reference }, query] = await Promise.all([params, searchParams]);
  if (!isQuoteReference(reference)) notFound();
  const response = await financeRequest(`/${reference}`);
  if (response?.status === 404) notFound();
  const quote = response?.ok ? await response.json() as FinanceLedger : null;
  const recorded = quote?.invoice;

  return <>
    <Link className="mb-4 inline-block underline" href="/console/finance">Back to invoices and payments</Link>
    <PageHead title={reference} sub={quote && `${quote.company} · ${quote.product}`} />
    {typeof query.error === "string" && <p role="alert" className="mb-3 text-red-800">{query.error.slice(0, 280)}</p>}
    {!quote ? <p role="alert">Could not load this quotation. Try again.</p> : <>
      <Panel className="mb-4 max-w-3xl p-4">
        {recorded ? <>
          <h2 className="text-xl font-semibold">Invoice {recorded.number}</h2>
          <p className="mt-1 text-sm text-stone">Issued {recorded.issued_on} · Due {recorded.due_on}</p>
          <dl className="mt-4 flex flex-wrap gap-x-8 gap-y-2 tabular-nums">
            <div><dt>Invoice total</dt><dd>{recorded.currency} {recorded.total}</dd></div>
            <div><dt>Paid</dt><dd>{recorded.currency} {recorded.paid}</dd></div>
            <div><dt>Outstanding</dt><dd>{recorded.currency} {recorded.balance}</dd></div>
          </dl>
        </> : <>
          <h2 className="text-xl font-semibold">Record issued invoice</h2>
          <p className="mt-1 text-sm text-stone">Accepted total {quote.quote_currency} {quote.quote_total}. Enter the number from the issued invoice.</p>
          <form className="mt-3 grid max-w-lg gap-2" action={invoice.bind(null, reference)}>
            <label className="grid gap-1">Invoice number<input className="field" name="number" maxLength={80} required /></label>
            <label className="grid gap-1">Issue date<input className="field" name="issued_on" type="date" required /></label>
            <label className="grid gap-1">Due date<input className="field" name="due_on" type="date" required /></label>
            <button className="btn btn-ink justify-self-start">Record invoice</button>
          </form>
        </>}
      </Panel>
      {recorded && <Panel className="max-w-3xl p-4">
        <h2 className="text-xl font-semibold">Payment history</h2>
        {recorded.balance !== "0.00" && <form className="my-3 grid max-w-lg gap-2" action={payment.bind(null, reference, randomUUID())}>
          <label className="grid gap-1">Receipt reference<input className="field" name="reference" maxLength={80} required /></label>
          <label className="grid gap-1">Amount received ({recorded.currency})<input className="field" name="amount" inputMode="decimal"
            pattern="[0-9]{1,13}(\.[0-9]{1,2})?" maxLength={16} required /></label>
          <label className="grid gap-1">Receipt date<input className="field" name="received_on" type="date" required /></label>
          <button className="btn btn-ink justify-self-start">Record payment</button>
        </form>}
        {quote.payments.length === 0 ? <p className="mt-3 text-sm text-stone">No payments recorded.</p> : <ul className="mt-4 grid gap-3">
          {quote.payments.map((item) => <li className="border-t border-line py-3 text-sm" key={item.id}>
            <p className="font-medium">{item.reference} · {recorded.currency} {item.amount}</p>
            <p className="text-stone">Received {item.received_on}</p>
            {item.reversed_at ? <p className="mt-2 break-words">Entry reversed. {item.reversal_reason}</p> :
              <details className="mt-2">
                <summary className="cursor-pointer underline">Correct this payment entry</summary>
                <form action={reverse.bind(null, reference, item.id)} className="mt-2 grid max-w-lg gap-2">
                  <label className="grid gap-1">Reason for correction<input className="field" name="reason" minLength={3} maxLength={500} required /></label>
                  <button className="btn btn-line justify-self-start">Reverse entry</button>
                </form>
              </details>}
          </li>)}
        </ul>}
      </Panel>}
    </>}
  </>;
}
