export type BuyerPriceEvidenceItem = {
  id: number; source_kind: string; product_description: string; specification: string; quantity: string;
  quantity_unit: string; price_minor: number; currency: string; delivery_basis: string; shipping_included: boolean;
  tax_included: boolean; observed_on: string; source_label: string; source_url: string | null;
  document_id: string | null; document_name?: string; status: "pending_review" | "approved" | "rejected";
  version: number; recorded_by_name: string; recorded_at: string; review_decision: string | null;
  review_note: string | null; reviewed_at: string | null;
};
type Doc = { id: string; name: string; created_at: string };

function price(row: BuyerPriceEvidenceItem) {
  const total = row.price_minor / 100;
  const quantity = Number(row.quantity);
  const perUnit = Number.isFinite(quantity) && quantity > 0 ? ` · ${row.currency} ${(total / quantity).toFixed(4).replace(/0+$/, "").replace(/\.$/, "")} / ${row.quantity_unit}` : "";
  return `${row.currency} ${total.toFixed(2)}${perUnit}`;
}

export default function BuyerPriceEvidence({ items, documents, record, review }: {
  items: BuyerPriceEvidenceItem[]; documents: Doc[];
  record: (form: FormData) => void | Promise<void>;
  review: (id: number, form: FormData) => void | Promise<void>;
}) {
  return <section className="mb-5 rounded-xl border border-line bg-white p-4">
    <h2 className="font-semibold">Buyer price evidence</h2>
    <p className="mt-1 text-sm text-stone">Record a buyer-provided quote or invoice, or a permitted public price reference. This is comparison context only; it never changes the quote price.</p>
    {items.length ? <div className="mt-4 grid gap-3">{items.map((row) => <article key={row.id} className="rounded-lg border border-line/70 p-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2"><strong>{row.product_description}</strong><span className="rounded-full bg-bone px-2 py-1 text-xs">{row.status.replaceAll("_", " ")}</span></div>
      <p className="mt-1">{price(row)} · {row.quantity} {row.quantity_unit} · {row.delivery_basis}{row.shipping_included ? " · shipping included" : " · shipping not included"}{row.tax_included ? " · tax included" : " · tax not included"}</p>
      {row.specification && <p className="mt-1 text-stone">{row.specification}</p>}
      <p className="mt-1 text-xs text-stone">{row.source_kind.replaceAll("_", " ")} · {row.source_label} · observed {row.observed_on} · recorded by {row.recorded_by_name}</p>
      {row.document_id && <p className="mt-1 text-xs text-stone">Buyer document: {row.document_name ?? row.document_id}</p>}
      {row.source_url && <a className="mt-1 inline-block break-all text-xs underline" href={row.source_url} target="_blank" rel="noreferrer">View source reference</a>}
      {row.review_note && <p className="mt-1 text-xs">Review: {row.review_note}</p>}
      {row.status === "pending_review" && <form action={review.bind(null, row.id)} className="mt-3 flex flex-wrap items-end gap-2">
        <input type="hidden" name="expected_version" value={row.version} />
        <label className="grid gap-1 text-xs">Review note<input className="field" name="note" minLength={3} maxLength={2000} required /></label>
        <button className="btn btn-line" name="action" value="approve">Approve evidence</button>
        <button className="btn btn-line" name="action" value="reject">Reject evidence</button>
      </form>}
    </article>)}</div> : <p className="mt-3 text-sm text-stone">No price evidence recorded for this request.</p>}
    <form action={record} className="mt-5 grid gap-3 border-t border-line pt-4 sm:grid-cols-2">
      <label className="grid gap-1 text-xs">Evidence source<select className="field" name="source_kind" defaultValue="buyer_quote"><option value="buyer_quote">Buyer-provided quote</option><option value="buyer_invoice">Buyer-provided invoice</option><option value="public_listing">Public price listing</option><option value="public_tender">Public tender</option></select></label>
      <label className="grid gap-1 text-xs">Buyer document (must be approved)<select className="field" name="document_id" defaultValue=""><option value="">Select approved buyer document</option>{documents.map((doc) => <option key={doc.id} value={doc.id}>{doc.name}</option>)}</select></label>
      <label className="grid gap-1 text-xs">Public source URL<input className="field" type="url" name="source_url" placeholder="https://..." /></label>
      <label className="grid gap-1 text-xs">Source title or reference<input className="field" name="source_label" minLength={2} maxLength={180} required /></label>
      <label className="grid gap-1 text-xs">Product description<input className="field" name="product_description" minLength={3} maxLength={240} required /></label>
      <label className="grid gap-1 text-xs">Product specification<input className="field" name="specification" maxLength={2000} placeholder="Board, grade, dimensions, print" /></label>
      <label className="grid gap-1 text-xs">Order quantity<input className="field" type="number" name="quantity" min="0.0001" step="any" required /></label>
      <label className="grid gap-1 text-xs">Quantity unit<input className="field" name="quantity_unit" maxLength={32} placeholder="pieces" required /></label>
      <label className="grid gap-1 text-xs">Total price<input className="field" type="number" name="total_price" min="0.01" step="0.01" required /></label>
      <label className="grid gap-1 text-xs">Currency<input className="field" name="currency" minLength={3} maxLength={3} pattern="[A-Z]{3}" placeholder="GBP" required /></label>
      <label className="grid gap-1 text-xs">Delivery basis<select className="field" name="delivery_basis"><option>Unknown</option><option>EXW</option><option>FOB</option><option>CFR</option><option>CIF</option><option>DAP</option><option>DDP</option></select></label>
      <label className="grid gap-1 text-xs">Price observed on<input className="field" type="date" name="observed_on" required /></label>
      <label className="flex items-center gap-2 text-xs"><input type="checkbox" name="shipping_included" />Shipping included</label>
      <label className="flex items-center gap-2 text-xs"><input type="checkbox" name="tax_included" />Tax included</label>
      <label className="flex items-center gap-2 text-xs sm:col-span-2"><input type="checkbox" name="source_terms_confirmed" />For a public source, I checked that its terms allow this commercial use and record retention.</label>
      <button className="btn btn-line justify-self-start sm:col-span-2">Record price evidence</button>
    </form>
  </section>;
}
