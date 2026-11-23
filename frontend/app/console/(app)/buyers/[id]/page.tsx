import Link from "next/link";
import { randomUUID } from "node:crypto";
import { notFound, redirect } from "next/navigation";
import { revalidatePath } from "next/cache";
import { db, json } from "@/lib/trade/db";
import { requireUser } from "@/lib/trade/auth";
import { recordVersion, saveLegacy } from "@/lib/trade/legacy-actions";
import { LINES } from "@/lib/trade/catalog";
import { lanes } from "@/lib/trade/pricing";
import { PageHead, Panel, Pill, Td, Th, fmtDate, fmtDateTime, fmtInt, statusTone } from "@/components/console/ui";

export const metadata = { title: "Buyer" };

async function save(id: number, version: string, fd: FormData) {
  "use server";
  await requireUser("admin");
  const field = (name: string) => String(fd.get(name) ?? "").trim() || null;
  const error = await saveLegacy(`buyers/${id}`, {
    version, name:field("name"), country:field("country"), city:field("city"), industry:field("industry"),
    port_code:field("port"), interests:fd.getAll("interests").map(String), choice_pref:field("choice"),
    min_order_pcs:field("min"), incoterm:field("incoterm"), status:field("status"),
    blocked_reason:field("reason"), am_user_id:field("am"), notes:field("notes"),
  });
  revalidatePath(`/console/buyers/${id}`);
  redirect(`/console/buyers/${id}?${error ? "saveError=" + encodeURIComponent(error) : "saved=1"}`);
}
async function saveContact(buyerId: number, contactId: number | null, version: string | null, fd: FormData) {
  "use server";
  await requireUser("admin");
  const field = (name: string) => String(fd.get(name) ?? "").trim() || null;
  const error = await saveLegacy(`buyers/${buyerId}/contacts${contactId ? "/" + contactId : ""}`, {
    version, name:field("name"), email:field("email"), title:field("title"),
    language:field(contactId ? "language" : "lang"), register:field("register"),
  });
  revalidatePath(`/console/buyers/${buyerId}`);
  redirect(`/console/buyers/${buyerId}?${error ? "saveError=" + encodeURIComponent(error) : "saved=1"}`);
}
async function addEvent(id: number, requestId: string, fd: FormData) {
  "use server";
  await requireUser("admin");
  const field = (name: string) => String(fd.get(name) ?? "").trim() || null;
  const error = await saveLegacy(`buyers/${id}/activity`, {request_id:requestId, kind:field("kind"),
    line:field("line"), qty:field("qty"), at:field("at") || new Date().toISOString().slice(0,10),note:field("note")});
  revalidatePath(`/console/buyers/${id}`);
  redirect(`/console/buyers/${id}?${error ? "saveError=" + encodeURIComponent(error) : "saved=1"}`);
}

type B = { id: number; name: string; country: string; city: string | null; port_code: string | null; industry: string | null; interests: string; choice_pref: string; min_order_pcs: number | null; incoterm: string; status: string; blocked_reason: string | null; am_user_id: number | null; notes: string | null; is_demo: number };

export default async function Buyer({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{saveError?: string; saved?: string}> }) {
  const user = await requireUser();
  const id = Number((await params).id);
  const b = db().prepare("SELECT * FROM buyers WHERE id = ?").get(id) as B | undefined;
  if (!b) notFound();
  const {saveError,saved} = await searchParams;
  const version = recordVersion([b.name,b.country,b.city,b.industry,b.port_code,b.interests,b.choice_pref,b.min_order_pcs,
    b.incoterm,b.status,b.blocked_reason,b.am_user_id,b.notes]);
  const contacts = db().prepare("SELECT * FROM contacts WHERE buyer_id = ? ORDER BY primary_contact DESC, id").all(id) as { id: number; name: string; title: string | null; email: string; language: string; register: string; bounce: string; primary_contact: number }[];
  const events = db().prepare("SELECT * FROM buyer_events WHERE buyer_id = ? ORDER BY at DESC").all(id) as { id: number; kind: string; line: string; qty: number | null; at: string; note: string | null }[];
  const sent = db().prepare("SELECT m.id, m.status, m.sent_at, m.subject, s.id sid, s.name FROM sendout_messages m JOIN sendouts s ON s.id = m.sendout_id WHERE m.buyer_id = ? ORDER BY m.id DESC").all(id) as { id: number; status: string; sent_at: string | null; subject: string; sid: number; name: string }[];
  const users = db().prepare("SELECT id, name FROM users WHERE active = 1").all() as { id: number; name: string }[];
  const interests = json<string[]>(b.interests, []);
  return (
    <>
      {saveError && <p role="alert">{saveError}</p>}{saved && <p role="status">Buyer saved.</p>}
      <p className="mb-2 text-sm text-stone"><Link href="/console/buyers" className="underline">Buyers</Link> / {b.name}</p>
      <PageHead title={b.name} sub={`${b.industry ?? ""} · ${b.city ? b.city + ", " : ""}${b.country}`}>{b.is_demo ? <Pill tone="muted">demo buyer</Pill> : null}<Pill tone={statusTone(b.status)}>{b.status}</Pill></PageHead>
      <div className="grid gap-6 lg:grid-cols-[1.2fr_1fr]">
        <Panel className="p-5">
          <form action={save.bind(null,id,version)} className="grid gap-3 sm:grid-cols-2">
            <input type="hidden" name="id" value={b.id} />
            <div><label className="field-label">Company</label><input name="name" required defaultValue={b.name} className="field" /></div>
            <div><label className="field-label">Country</label><input name="country" required defaultValue={b.country} className="field" /></div>
            <div><label className="field-label">City</label><input name="city" defaultValue={b.city ?? ""} className="field" /></div>
            <div><label className="field-label">Industry</label><input name="industry" defaultValue={b.industry ?? ""} className="field" /></div>
            <div><label className="field-label">Destination port</label><select name="port" defaultValue={b.port_code ?? ""} className="field">{lanes().map((l) => <option key={l.code} value={l.code}>{l.port}, {l.country}</option>)}</select></div>
            <div><label className="field-label">Incoterm</label><select name="incoterm" defaultValue={b.incoterm} className="field"><option>CFR</option><option>FOB</option></select></div>
            <div><label className="field-label">Choice</label><select name="choice" defaultValue={b.choice_pref} className="field"><option value="mixed">Any choice</option><option value="1st">1st only</option><option value="2nd">2nd only</option></select></div>
            <div><label className="field-label">Min lot (pcs)</label><input name="min" type="number" defaultValue={b.min_order_pcs ?? ""} className="field" /></div>
            <div><label className="field-label">Status</label><select name="status" defaultValue={b.status} className="field">{["active", "prospect", ...(user.role === "admin" || b.status === "blocked" ? ["blocked"] : [])].map((s) => <option key={s}>{s}</option>)}</select></div>
            <div><label className="field-label">Block reason</label><input name="reason" defaultValue={b.blocked_reason ?? ""} className="field" /></div>
            <div><label className="field-label">Account manager</label><select name="am" defaultValue={b.am_user_id ?? ""} className="field">{users.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}</select></div>
            <div><label className="field-label">Notes</label><input name="notes" defaultValue={b.notes ?? ""} className="field" /></div>
            <fieldset className="sm:col-span-2"><legend className="field-label">Buys (preference signal)</legend><div className="flex flex-wrap gap-2">{LINES.map((l) => <label key={l} className="flex items-center gap-1.5 rounded-full px-2.5 py-1 text-sm ring-1 ring-line"><input type="checkbox" name="interests" value={l} defaultChecked={interests.includes(l)} className="accent-accent" />{l}</label>)}</div></fieldset>
            <div className="sm:col-span-2">{user.role === "admin" && <button className="btn btn-ink">Save</button>}</div>
          </form>
        </Panel>
        <div className="space-y-6">
          <Panel>
            <p className="label-mono border-b border-line px-4 py-3 text-stone">Contacts</p>
            <table className="w-full"><tbody>{contacts.map((c) => <tr key={c.id}><Td>{c.title ? c.title + " " : ""}{c.name}{c.primary_contact ? <span className="ml-1"><Pill tone="muted">primary</Pill></span> : null}<span className="block text-[12px] text-stone">{c.email}</span></Td><Td>{c.language} · {c.register}</Td><Td>{c.bounce !== "none" ? <Pill tone={c.bounce === "hard" ? "bad" : "warn"}>{c.bounce} bounce</Pill> : null}</Td></tr>)}</tbody></table>
            <div className="space-y-2 border-t border-line p-4">{user.role === "admin" && contacts.map((c) => <form key={`edit-${c.id}`} action={saveContact.bind(null,b.id,c.id,recordVersion([c.name,c.email,c.language,c.register]))} className="grid grid-cols-2 gap-2 rounded border border-line p-2">
              <input type="hidden" name="contact" value={c.id} /><input type="hidden" name="buyer" value={b.id} />
              <input aria-label="Contact name" name="name" required defaultValue={c.name} className="field text-sm" /><input aria-label="Contact email" name="email" type="email" required defaultValue={c.email} className="field text-sm" />
              <select aria-label="Language" name="language" defaultValue={c.language} className="field text-sm">{["EN", "DE", "FR", "AR"].map((l) => <option key={l}>{l}</option>)}</select>
              <div className="flex gap-2"><select aria-label="Register" name="register" defaultValue={c.register} className="field text-sm"><option>Formal</option><option>Informal</option></select><button className="btn btn-line !h-9 text-sm text-ink">Save contact</button></div>
            </form>)}</div>
            {user.role === "admin" && <form action={saveContact.bind(null,b.id,null,null)} className="grid grid-cols-2 gap-2 border-t border-line p-4">
              <input type="hidden" name="id" value={b.id} />
              <input name="name" required placeholder="Name" className="field text-sm" /><input name="email" type="email" required placeholder="Email" className="field text-sm" />
              <select name="title" className="field text-sm"><option value="">Title</option><option>Mr.</option><option>Ms.</option></select>
              <div className="flex gap-2"><select name="lang" className="field text-sm">{["EN", "DE", "FR", "AR"].map((l) => <option key={l}>{l}</option>)}</select><select name="register" className="field text-sm"><option>Formal</option><option>Informal</option></select></div>
              <button className="btn btn-line col-span-2 !h-10 text-ink">Add contact</button>
            </form>}
          </Panel>
          <Panel>
            <p className="label-mono border-b border-line px-4 py-3 text-stone">Purchase & RFQ history (drives matching signals)</p>
            <table className="w-full"><tbody>{events.map((e) => <tr key={e.id}><Td><Pill tone={e.kind === "purchase" ? "good" : "info"}>{e.kind}</Pill></Td><Td>{e.line}</Td><Td className="text-right tabular-nums">{fmtInt(e.qty)} pcs</Td><Td className="text-stone">{fmtDate(e.at)}</Td></tr>)}</tbody></table>
            {user.role === "admin" && <form action={addEvent.bind(null,b.id,randomUUID())} className="grid grid-cols-2 gap-2 border-t border-line p-4">
              <input type="hidden" name="id" value={b.id} />
              <select name="kind" className="field text-sm"><option value="purchase">Purchase</option><option value="rfq">RFQ</option></select>
              <select name="line" className="field text-sm">{LINES.map((l) => <option key={l}>{l}</option>)}</select>
              <input name="qty" type="number" placeholder="Qty pcs" className="field text-sm" /><input name="at" type="date" className="field text-sm" />
              <button className="btn btn-line col-span-2 !h-10 text-ink">Log event</button>
            </form>}
          </Panel>
          <Panel>
            <p className="label-mono border-b border-line px-4 py-3 text-stone">Sendouts received</p>
            <table className="w-full"><thead><tr><Th>Sendout</Th><Th>Status</Th><Th>Sent</Th></tr></thead><tbody>{sent.map((m) => <tr key={m.id}><Td><Link href={`/console/sendouts/${m.sid}/send`} className="underline">{m.name}</Link></Td><Td><Pill tone={statusTone(m.status)}>{m.status}</Pill></Td><Td className="text-stone">{fmtDateTime(m.sent_at)}</Td></tr>)}</tbody></table>
            {!sent.length && <p className="px-4 py-5 text-sm text-stone">Nothing sent yet.</p>}
          </Panel>
        </div>
      </div>
    </>
  );
}
