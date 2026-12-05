import type { BuyerQuote } from "@/lib/trade/deal-thread";

export default function BuyerQuoteCard({ quote, respond }: {
  quote: BuyerQuote;
  respond?: (form: FormData) => Promise<void>;
}) {
  const terms = quote.payload;
  return <section className="grid gap-3 rounded-lg border border-line bg-paper p-5">
    <h2 className="font-display text-2xl">Quotation {quote.reference}</h2>
    <p className="font-semibold">{terms.total} {terms.currency}</p>
    <dl className="grid gap-2 text-sm sm:grid-cols-2">
      <div><dt>Product and quantity</dt><dd>{terms.product} · {terms.quantity} {terms.unit}</dd></div>
      <div><dt>Delivery</dt><dd>{terms.incoterm} · {terms.delivery_location}</dd></div>
      <div><dt>Planned shipment</dt><dd>{terms.ship_date}</dd></div>
      <div><dt>Valid through</dt><dd>{terms.valid_until}</dd></div>
    </dl>
    {quote.response && <p role="status">{quote.response === "accepted" ? "Accepted · staff follow-up pending" : "Declined"}</p>}
    {!quote.response && respond && <form action={respond} className="flex flex-wrap gap-3">
      <button name="decision" value="accepted" className="btn btn-ink">Accept quotation</button>
      <button name="decision" value="declined" className="btn btn-line">Decline quotation</button>
    </form>}
  </section>;
}
