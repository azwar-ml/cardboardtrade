import Link from "next/link";
import { PageHead, Panel, Pill, Td, Th, fmtDateTime } from "@/components/console/ui";
import { EmptyState, ErrorState, FilterBar, FilterField, Pagination, StatusBadge, SummaryStrip, inputClass } from "@/components/console/workspace";
import { Flash, Section, smallBtn } from "@/components/console/supplier-ui";
import { requireUser } from "@/lib/trade/auth";
import { portal } from "@/lib/trade/supplier-portal";
import { attempt, cleanMessage, finish, portalGet, toInt } from "@/lib/trade/supplier-workspace";

export const metadata = { title: "Supplier Invitations" };

type Row = { id: string; vendor_id: number; supplier: string; email: string; state: string; channel: string; created_at: string; expires_at: string };
type List = { items: Row[]; more: boolean; page_size: number; counts: Record<string, number>; states: string[]; total: number; mode: string };
type Eligible = { items: { kind: string; application_id: string | null; vendor_id: number | null; company: string; email: string; basis: string; blocker: string | null }[] };

async function resend(vendorId: string, form: FormData) {
  "use server";
  await requireUser("admin");
  if (!/^\d{1,12}$/.test(vendorId)) return;
  const outcome = await attempt(portal(`/admin/vendors/${vendorId}/invite`, { resend: true, authorization: String(form.get("authorization") ?? "") }, "admin"));
  finish("/console/supplier-invitations", outcome, "A new invitation was sent. The previous link no longer works.");
}

async function revoke(vendorId: string, form: FormData) {
  "use server";
  await requireUser("admin");
  const id = String(form.get("identifier") ?? "");
  if (!/^\d{1,12}$/.test(vendorId) || !/^[a-f0-9]{32}$/.test(id)) return;
  const outcome = await attempt(portal(`/admin/vendors/${vendorId}/invitations/${id}/revoke`, {}, "admin"));
  finish("/console/supplier-invitations", outcome, "Invitation revoked. The link can no longer be used.");
}

export default async function SupplierInvitations({ searchParams }: { searchParams: Promise<{ page?: string; q?: string; state?: string; ok?: string; err?: string }> }) {
  await requireUser("admin");
  const f = await searchParams;
  const q = typeof f.q === "string" ? f.q.slice(0, 160) : "";
  const state = typeof f.state === "string" ? f.state.slice(0, 20) : "";
  const page = toInt(f.page);
  const query = new URLSearchParams({ q, page: String(page) });
  if (state) query.set("state", state);
  const [list, eligible] = await Promise.all([portalGet<List>(`/admin/invitations?${query}`), portalGet<Eligible>("/admin/invitations/eligible")]);
  const head = <PageHead title="Supplier Invitations" sub="Send a secure, expiring activation link to an approved supplier and follow what happens to it.">
    <Link href="/console/admin/email-operations" className="btn btn-line !h-10 text-ink">Email Operations</Link>
  </PageHead>;
  if (!list.ok) return <>{head}<ErrorState what="Supplier invitations" failure={list} retryHref="/console/supplier-invitations" /></>;
  const d = list.data;
  const n = (...k: string[]) => k.reduce((s, x) => s + (d.counts[x] ?? 0), 0);
  const live = d.mode === "resend";
  const ready = eligible.ok ? eligible.data.items : [];
  return <>
    {head}
    <Flash ok={f.ok ? cleanMessage(f.ok) : undefined} err={f.err ? cleanMessage(f.err) : undefined} />
    <p className="mb-4 rounded-[8px] border border-line bg-bone px-4 py-2.5 text-[13px]">
      Delivery mode: <b>{d.mode === "mock" || d.mode === "test" ? "mock (no real email is sent; messages are written to the local outbox folder)" : d.mode === "resend" ? "live provider (each send needs the SEND LIVE confirmation)" : "disabled (invitations cannot be sent)"}</b>
    </p>
    <SummaryStrip items={[
      { label: "All invitations", value: d.total, href: "/console/supplier-invitations" },
      { label: "Pending", value: n("pending"), href: "?state=pending" },
      { label: "Sent or delivered", value: n("sent", "delivered", "delayed"), href: "?state=sent" },
      { label: "Accepted", value: n("accepted"), href: "?state=accepted" },
      { label: "Expired", value: n("expired"), href: "?state=expired" },
      { label: "Revoked or failed", value: n("revoked", "failed"), href: "?state=revoked" },
    ]} />

    <Section title="Ready to invite" note="Suppliers with an approved application, or an active supplier record with an email, that have not activated a portal account." className="mb-4">
      {!eligible.ok ? <p className="text-sm text-[#a12d16]">Could not load eligible suppliers: {eligible.detail}</p> : ready.length === 0 ? (
        <EmptyState title="No supplier is ready to invite">
          A supplier becomes eligible in one of two ways. Approve their application in <Link className="underline" href="/console/supplier-enquiries">Supplier Enquiries</Link>, or set an existing supplier to active in the <Link className="underline" href="/console/vendors">Supplier Directory</Link> with a valid email address.
        </EmptyState>
      ) : (
        <ul className="grid gap-2">{ready.map((r) => (
          <li key={(r.application_id ?? "") + r.vendor_id} className="flex flex-wrap items-center gap-3 text-sm">
            <b className="font-medium">{r.company}</b><span className="text-stone">{r.email}</span><Pill>{r.basis}</Pill>
            {r.blocker ? <span className="text-[12.5px] text-stone">{r.blocker}</span>
              : <Link className={`${smallBtn} ml-auto`} href={`/console/supplier-invitations/new?${r.application_id ? `application=${r.application_id}` : `vendor=${r.vendor_id}`}`}>Preview and send</Link>}
          </li>))}</ul>
      )}
    </Section>

    <FilterBar resetHref="/console/supplier-invitations">
      <FilterField label="Supplier or email"><input name="q" defaultValue={q} maxLength={160} className={`${inputClass} w-64`} /></FilterField>
      <FilterField label="State"><select name="state" defaultValue={state} className={inputClass}><option value="">Any state</option>{d.states.map((s) => <option key={s}>{s}</option>)}</select></FilterField>
    </FilterBar>
    <Panel className="overflow-x-auto">
      {d.items.length === 0 ? <EmptyState title={q || state ? "No invitations match these filters" : "No invitations sent yet"}>Sent invitations and their delivery history are listed here.</EmptyState> : (
        <table className="w-full text-left">
          <thead><tr><Th>Supplier</Th><Th>Recipient</Th><Th>State</Th><Th>Channel</Th><Th>Sent</Th><Th>Expires</Th><Th>Actions</Th></tr></thead>
          <tbody>{d.items.map((r) => {
            const active = ["pending", "sent", "delivered", "delayed", "failed", "expired"].includes(r.state);
            const canRevoke = ["pending", "sent", "delivered", "delayed"].includes(r.state);
            return <tr key={r.id} className="hover:bg-bone/60">
              <Td><Link className="font-medium hover:underline" href={`/console/vendors/${r.vendor_id}`}>{r.supplier}</Link></Td>
              <Td>{r.email}</Td><Td><StatusBadge status={r.state} /></Td><Td>{r.channel}</Td>
              <Td>{fmtDateTime(r.created_at)}</Td><Td>{fmtDateTime(r.expires_at)}</Td>
              <Td><div className="flex flex-wrap items-center gap-2">
                <Link className="underline" href={`/console/supplier-invitations/${r.id}`}>History</Link>
                {active && <form action={resend.bind(null, String(r.vendor_id))} className="flex gap-1">
                  {live && <input name="authorization" placeholder="SEND LIVE" aria-label="Live confirmation" className="w-24 rounded border border-line px-2 text-xs" />}
                  <button className="underline">Resend</button></form>}
                {canRevoke && <form action={revoke.bind(null, String(r.vendor_id))}><input type="hidden" name="identifier" value={r.id} /><button className="text-[#a12d16] underline">Revoke</button></form>}
              </div></Td>
            </tr>;
          })}</tbody>
        </table>
      )}
    </Panel>
    <Pagination page={page} more={d.more} params={{ q, state }} />
  </>;
}
