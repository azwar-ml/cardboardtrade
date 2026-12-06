import { randomUUID } from "node:crypto";
import type { Deal } from "@/lib/trade/deal-thread";

const statuses = ["Preparing", "Dispatched", "In transit", "Out for delivery", "Delivered", "Delayed"];

export default function CustomerDelivery({ deal, share, update }: {
  deal: Deal;
  share: (form: FormData) => Promise<void>;
  update?: (form: FormData) => Promise<void>;
}) {
  return <div className="my-4 grid gap-4 lg:grid-cols-2">
    <section className="rounded-lg border border-line bg-paper p-4">
      <h2 className="text-xl font-semibold">Shared documents</h2>
      {deal.documents.length === 0 ? <p className="my-3 text-sm">No documents shared yet.</p>
        : <ul className="my-3 grid gap-1">{deal.documents.map((document) => (
          <li key={document.id}>
            <a className="break-all underline" href={`/api/customer-documents/${deal.rfq_id}/${document.id}${update ? "?staff=1" : ""}`}>{document.name}</a>
            <span className="ml-2 text-sm text-stone">{document.sender === "staff" ? "Trade team" : "Customer"}</span>
          </li>
        ))}</ul>}
      <form action={share} className="grid gap-2">
        <input type="hidden" name="document_id" value={randomUUID()} />
        <label className="grid gap-1 text-sm">PDF document, up to 5 MB<input className="field" name="document" type="file" accept=".pdf,application/pdf" required /></label>
        <button className="btn btn-line justify-self-start">Share document</button>
      </form>
    </section>
    <section className="rounded-lg border border-line bg-paper p-4">
      <h2 className="text-xl font-semibold">Delivery updates</h2>
      {deal.delivery.length === 0 ? <p className="my-3 text-sm">No delivery updates yet.</p>
        : <ol className="my-3 grid gap-3">{deal.delivery.map((item, index) => (
          <li key={`${item.created_at}-${index}`} className="border-b border-line pb-2 text-sm">
            <strong>{item.status}</strong> <time dateTime={item.created_at}>{item.created_at.slice(0, 10)}</time>
            {item.expected_date && <p>Expected delivery {item.expected_date}</p>}
            {item.tracking_reference && <p>Tracking reference {item.tracking_reference}</p>}
            {item.note && <p className="whitespace-pre-wrap break-words">{item.note}</p>}
          </li>
        ))}</ol>}
      {update && <form action={update} className="grid gap-2">
        <label className="grid gap-1 text-sm">Delivery status<select name="status" className="field">
          {statuses.map((status) => <option key={status}>{status}</option>)}
        </select></label>
        <label className="grid gap-1 text-sm">Expected delivery date<input className="field" name="expected_date" type="date" /></label>
        <label className="grid gap-1 text-sm">Tracking reference<input className="field" name="tracking_reference" maxLength={160} /></label>
        <label className="grid gap-1 text-sm">Note for the customer<textarea className="field" name="note" maxLength={1000} /></label>
        <button className="btn btn-line justify-self-start">Post delivery update</button>
      </form>}
    </section>
  </div>;
}
