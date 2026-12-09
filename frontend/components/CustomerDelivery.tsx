import { randomUUID } from "node:crypto";
import type { Deal } from "@/lib/trade/deal-thread";

const statuses = ["Preparing", "Dispatched", "In transit", "Out for delivery", "Delivered", "Delayed"];
const decisions = { approved: "Approved", changes_requested: "Changes requested" };

export default function CustomerDelivery({ deal, share, update, review }: {
  deal: Deal;
  share: (form: FormData) => Promise<void>;
  update?: (form: FormData) => Promise<void>;
  review?: (form: FormData) => Promise<void>;
}) {
  const staffDocuments = deal.documents.filter((document) => document.sender === "staff");
  const documentUrl = (id: string) => `/api/customer-documents/${deal.rfq_id}/${id}${update ? "?staff=1" : ""}`;

  return <div className="my-4 grid gap-4 lg:grid-cols-2">
    <section className="rounded-lg border border-line bg-paper p-4">
      <h2 className="text-xl font-semibold">Shared documents</h2>
      {deal.documents.length === 0 ? <p className="my-3 text-sm">No documents shared yet.</p>
        : <ul className="my-3 grid gap-3">{deal.documents.map((document) => (
          <li key={document.id} className="border-b border-line pb-3">
            <a className="break-all underline" href={documentUrl(document.id)}>{document.name}</a>
            <span className="ml-2 text-sm text-stone">{document.sender === "staff" ? "Trade team" : "Customer"}</span>
            {document.sender === "buyer" && <div className="mt-1 text-sm">
              <p className="font-medium">{document.decision ? decisions[document.decision] : "Pending review"}</p>
              {document.review_note && <p className="whitespace-pre-wrap break-words">{document.review_note}</p>}
              {document.reviewed_at && <time className="text-stone" dateTime={document.reviewed_at}>{document.reviewed_at.slice(0, 10)}</time>}
              {review && <form action={review} className="mt-2 grid gap-2">
                <input type="hidden" name="document_id" value={document.id} />
                <input type="hidden" name="review_id" value={document.review_id ?? ""} />
                <label className="grid gap-1">Decision<select name="decision" className="field" defaultValue="" required>
                  <option value="" disabled>Choose a decision</option>
                  {Object.entries(decisions).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
                </select></label>
                <label className="grid gap-1">Note for the buyer<textarea className="field" name="note" maxLength={1000} /></label>
                <button className="btn btn-line justify-self-start">Save document review</button>
              </form>}
            </div>}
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
            {item.shipment_reference && <p>Shipment for {item.shipment_reference}</p>}
            {item.expected_date && <p>Expected delivery {item.expected_date}</p>}
            {item.tracking_reference && <p>Tracking reference {item.tracking_reference}</p>}
            {item.note && <p className="whitespace-pre-wrap break-words">{item.note}</p>}
            {item.proof_document_id && <p>Proof of delivery{" "}
              <a className="break-all underline" href={documentUrl(item.proof_document_id)}>{item.proof_document_name}</a>
            </p>}
          </li>
        ))}</ol>}
      {update && !deal.shipments?.length && <form action={update} className="grid gap-2">
        <label className="grid gap-1 text-sm">Delivery status<select name="status" className="field">
          {statuses.map((status) => <option key={status}>{status}</option>)}
        </select></label>
        <label className="grid gap-1 text-sm">Expected delivery date<input className="field" name="expected_date" type="date" /></label>
        <label className="grid gap-1 text-sm">Tracking reference<input className="field" name="tracking_reference" maxLength={160} /></label>
        <label className="grid gap-1 text-sm">Note for the customer<textarea className="field" name="note" maxLength={1000} /></label>
        <div className="grid gap-1 text-sm">
          <label htmlFor="delivery-proof">Proof of delivery</label>
          <select id="delivery-proof" name="proof_document_id" className="field" aria-describedby="delivery-proof-help" defaultValue="" disabled={staffDocuments.length === 0}>
            <option value="">Choose a staff PDF</option>
            {staffDocuments.map((document) => <option key={document.id} value={document.id}>{document.name}</option>)}
          </select>
          <p id="delivery-proof-help" className="text-stone">To mark Delivered, share the signed PDF under Shared documents and select it here.</p>
        </div>
        <button className="btn btn-line justify-self-start">Post delivery update</button>
      </form>}
    </section>
  </div>;
}
