import { randomUUID } from "node:crypto";
import type { Deal, DealEvent } from "@/lib/trade/deal-thread";

export function timeLabel(value: string) {
  return new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }).format(new Date(value)) + " UTC";
}

function AppointmentBody({ item }: { item: DealEvent }) {
  return <>
    <p className="font-medium">{item.kind === "appointment_requested" ? "Appointment requested" : item.kind === "appointment_confirmed" ? "Appointment confirmed" : "Appointment cancelled"}</p>
    {item.payload.starts_at && <p>{item.payload.method === "meeting" ? "Meeting" : "Call"} · {timeLabel(item.payload.starts_at)} · {item.payload.duration} minutes</p>}
    {item.payload.note && <p className="whitespace-pre-wrap break-words">{item.payload.note}</p>}
    {item.payload.link && item.payload.link.startsWith("https://") && <a className="underline" href={item.payload.link} rel="noreferrer noopener" target="_blank">Join meeting</a>}
  </>;
}

export default function DealConversation({ deal, isStaff, message, appointment, cancel }: {
  deal: Deal; isStaff: boolean;
  message: (form: FormData) => Promise<void>;
  appointment: (form: FormData) => Promise<void>;
  cancel?: (form: FormData) => Promise<void>;
}) {
  const current = deal.appointment;
  const start = current?.payload.starts_at;
  const past = !start || new Date(start).valueOf() <= Date.now();
  const confirmed = current?.kind === "appointment_confirmed" && !past;
  return <div className="grid gap-4 lg:grid-cols-[1.3fr_1fr]">
    <section className="grid content-start gap-3 rounded-lg border border-line bg-paper p-5">
      <h2 className="font-display text-2xl">Conversation</h2>
      {deal.message && <div className="rounded bg-bone p-3"><p className="text-sm font-medium">Buyer’s original message</p><p className="whitespace-pre-wrap break-words">{deal.message}</p></div>}
      {deal.events.length > 0 && <ol className="grid gap-2" aria-label="Request history">
        {deal.events.map((item) => <li key={item.id} className="rounded border border-line p-3 text-sm">
          <p className="mb-1 text-stone">{item.sender === "staff" ? "Trade team" : "Buyer"} · {timeLabel(item.created_at)}</p>
          {item.kind === "message" ? <p className="whitespace-pre-wrap break-words">{item.payload.text}</p> : <AppointmentBody item={item} />}
        </li>)}
      </ol>}
      <form action={message} className="grid gap-2">
        <input type="hidden" name="action_key" value={randomUUID()} />
        <label className="grid gap-1 text-sm">Message<textarea name="text" className="field" rows={3} maxLength={3000} required /></label>
        <button className="btn btn-ink justify-self-start">Send message</button>
      </form>
    </section>
    <section className="grid content-start gap-3 rounded-lg border border-line bg-paper p-5">
      <h2 className="font-display text-2xl">Call or meeting</h2>
      {deal.contact !== "in_app" && <p className="text-sm">Original request: {deal.contact === "meeting" ? "Meeting" : "Call"}</p>}
      {current && <div className="rounded bg-bone p-3 text-sm"><AppointmentBody item={current} /></div>}
      {!isStaff && confirmed ? <p className="text-sm">Message the trade team to request a different time.</p>
        : <form action={appointment} className="grid gap-3">
          <input type="hidden" name="action_key" value={randomUUID()} /><input type="hidden" name="expected_id" value={current?.id ?? ""} />
          <label className="grid gap-1 text-sm">Type<select name="method" className="field" defaultValue={current?.payload.method ?? (deal.contact === "meeting" ? "meeting" : "call")}><option value="call">Call</option><option value="meeting">Meeting</option></select></label>
          <label className="grid gap-1 text-sm">Start time (UTC)<input type="datetime-local" className="field" name="starts_at" defaultValue={start && !past ? start.slice(0, 16) : ""} required /></label>
          <label className="grid gap-1 text-sm">Duration (minutes)<input type="number" className="field" name="duration" min={10} max={180} defaultValue={current?.payload.duration ?? 30} required /></label>
          <label className="grid gap-1 text-sm">Appointment note<textarea name="note" className="field" maxLength={1000} rows={2} /></label>
          {isStaff && <label className="grid gap-1 text-sm">HTTPS meeting link<input type="url" name="link" className="field" defaultValue={current?.payload.link} maxLength={500} /></label>}
          <button className="btn btn-ink justify-self-start">{isStaff ? confirmed ? "Reschedule appointment" : "Confirm appointment" : "Request appointment"}</button>
        </form>}
      {cancel && current && current.kind !== "appointment_cancelled" && <form action={cancel} className="grid gap-2 border-t border-line pt-3">
        <input type="hidden" name="action_key" value={randomUUID()} /><input type="hidden" name="expected_id" value={current.id} />
        <label className="grid gap-1 text-sm">Cancellation reason<input className="field" name="note" required maxLength={1000} /></label>
        <button className="btn btn-line justify-self-start">Cancel appointment</button>
      </form>}
    </section>
  </div>;
}
