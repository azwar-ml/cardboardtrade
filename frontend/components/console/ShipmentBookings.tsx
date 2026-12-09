import { dealQuotes, type Deal } from "@/lib/trade/deal-thread";
import { Panel } from "./ui";

export default function ShipmentBookings({ deal, book, update }: {
  deal: Deal;
  book: (reference: string, form: FormData) => Promise<void>;
  update: (form: FormData) => Promise<void>;
}) {
  const bookings = deal.shipments ?? [];
  const openQuotes = dealQuotes(deal).filter((quote) => quote.response === "accepted" &&
    !bookings.some((booking) => booking.quote_reference === quote.reference));
  const staffDocuments = deal.documents.filter((document) => document.sender === "staff");
  if (!openQuotes.length && !bookings.length) return null;

  return <section className="my-4" aria-label="Shipment bookings">
    <h2 className="mb-3 text-xl font-semibold">Shipment bookings</h2>
    <div className="grid gap-4 lg:grid-cols-2">
      {openQuotes.map((quote) => <Panel className="p-4" key={quote.reference}>
        <h3 className="font-semibold">Record confirmed booking for {quote.reference}</h3>
        <p className="mt-1 text-sm text-stone">{quote.payload.incoterm} {quote.payload.delivery_location}</p>
        <form className="mt-3 grid gap-2 text-sm" action={book.bind(null, quote.reference)}>
          <label className="grid gap-1">Carrier booking number<input className="field" name="booking_number" maxLength={160} required /></label>
          <label className="grid gap-1">Karachi export hub<select className="field" name="origin_hub" defaultValue="" required>
            <option value="" disabled>Choose the export hub</option>
            <option>Karachi Port</option><option>Port Qasim</option><option>Karachi airport</option>
          </select></label>
          <label className="grid gap-1">Confirmed on<input className="field" type="date" name="confirmed_on" required /></label>
          <label className="grid gap-1">Internal booking evidence reference<input className="field" name="evidence_reference" maxLength={240} required /></label>
          <button className="btn btn-ink justify-self-start">Record booking</button>
        </form>
      </Panel>)}
      {bookings.map((booking) => <Panel className="p-4" key={booking.quote_reference}>
        <h3 className="font-semibold">{booking.quote_reference} · {booking.stage}</h3>
        <p className="mt-1 break-words text-sm">{booking.origin_hub} → {booking.destination}</p>
        <p className="mt-1 break-words text-sm text-stone">{booking.provider_name} · {booking.booking_number} · {booking.confirmed_on}</p>
        <p className="mt-1 break-words text-sm text-stone">Booking evidence {booking.evidence_reference}</p>
        {booking.next_stage && <form action={update} className="mt-3 grid gap-2 text-sm">
          <input type="hidden" name="shipment_reference" value={booking.quote_reference} />
          <label className="grid gap-1">Shipment milestone<select name="status" className="field" defaultValue={booking.next_stage}>
            <option>{booking.next_stage}</option><option>Delayed</option>
          </select></label>
          {booking.next_stage !== "Delivered" && <label className="grid gap-1">
            {booking.next_stage === "Released at destination" ? "Customs clearance reference" : "Internal handoff evidence reference"}
            <input name="handoff_reference" className="field" maxLength={240} />
          </label>}
          {booking.next_stage === "Released at destination" && <label className="grid gap-1">Carrier release reference
            <input name="carrier_release_reference" className="field" maxLength={240} />
          </label>}
          {booking.next_stage === "Delivered" && <>
            <label htmlFor={`proof-${booking.quote_reference}`}>Shipment proof of delivery</label>
            <select id={`proof-${booking.quote_reference}`} name="proof_document_id" className="field" defaultValue="">
              <option value="">Choose a staff PDF</option>
              {staffDocuments.map((document) => <option key={document.id} value={document.id}>{document.name}</option>)}
            </select>
            <p className="text-stone">To mark Delivered, share the signed PDF below and select it here.</p>
          </>}
          <label className="grid gap-1">Expected at the door<input className="field" name="expected_date" type="date" /></label>
          <label className="grid gap-1">Customer tracking reference<input className="field" name="tracking_reference" maxLength={160} /></label>
          <label className="grid gap-1">Customer update<textarea className="field" name="note" maxLength={1000} /></label>
          <button className="btn btn-line justify-self-start">Post shipment milestone</button>
        </form>}
        {booking.handoffs.some((handoff) => handoff.evidence_reference) && <details className="mt-3 border-t border-line pt-3 text-sm">
          <summary className="cursor-pointer underline">View internal handoff references</summary>
          <ul className="mt-2 grid gap-2 break-words">
            {booking.handoffs.filter((handoff) => handoff.evidence_reference).map((handoff) => (
              <li key={`${handoff.status}-${handoff.created_at}`}>{handoff.status} · {handoff.evidence_reference}
                {handoff.carrier_release_reference && ` · Carrier release ${handoff.carrier_release_reference}`}</li>
            ))}
          </ul>
        </details>}
      </Panel>)}
    </div>
  </section>;
}
