import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { revalidatePath } from "next/cache";
import { db, json } from "@/lib/trade/db";
import { permits } from "@/lib/trade/roles";
import { requireUser } from "@/lib/trade/auth";
import { recordVersion, saveLegacy } from "@/lib/trade/legacy-actions";
import { PageHead, Panel, Pill, Td, Th, fmtDateTime, fmtInt, statusTone } from "@/components/console/ui";
import { ErrorState, StatusBadge } from "@/components/console/workspace";
import { Fact, Section, VerifiedBadge, portalLabel, sourceLabel } from "@/components/console/supplier-ui";
import { portalGet } from "@/lib/trade/supplier-workspace";

type Profile = {
  facts: { source: string; portal: string; verification: string; products: number; approved_products: number; verified_lots: number; last_confirmed: string | null; pending: number };
  application: { id: string; company: string; status: string; created_at: string } | null; lead: { id: number; company: string } | null;
  contacts: { label: string; name: string | null; email: string | null; phone: string | null }[]; categories: string[];
  catalog: { products: number; sample: { id: number; name: string }[]; jobs: Record<string, number> };
  stock: { id: number; title: string; quantity: number | null; confirmed: string | null; valid_until: string | null; decision: string | null; verified: boolean; age_days: number | null }[];
  documents: { id: number; revision_id: number; title: string; decision: string | null; file_kind: string | null; scan_status: string | null; created_at: string }[];
  activity: { action: string; detail: string; created_at: string; actor_name: string | null }[];
  duplicates: { id: number; name: string; status: string; reasons: string[] }[];
};

export const metadata = { title: "Vendor" };

async function update(id: number, version: string, fd: FormData) {
  "use server";
  await requireUser("admin");
  const field = (name: string) => String(fd.get(name) ?? "").trim() || null;
  const error = await saveLegacy(`vendors/${id}`, {
    version, name: field("name"), legal_name: field("legal_name"), city: field("city"),
    address: field("address"), website: field("website"), email: field("email"),
    status: field("status"), am_user_id: Number(fd.get("am")) || null, notes: field("notes"),
  });
  revalidatePath(`/console/vendors/${id}`);
  redirect(`/console/vendors/${id}?${error ? "saveError=" + encodeURIComponent(error) : "saved=1"}`);
}

type V = { id: number; code: string; name: string; legal_name: string | null; city: string; address: string | null; website: string | null; email: string | null; phone: string | null; business_type: string; product_lines: string; evidence: string | null; export_evidence: string | null; certifications: string | null; sources: string; confidence: string | null; status: string; am_user_id: number | null; notes: string | null };

export default async function Vendor({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ saveError?: string; saved?: string }> }) {
  const user = await requireUser("inventory");
  const id = Number((await params).id);
  const v = db().prepare("SELECT * FROM vendors WHERE id = ?").get(id) as V | undefined;
  if (!v) notFound();
  const {saveError, saved} = await searchParams;
  const version = recordVersion([v.name,v.legal_name,v.city,v.address,v.website,v.email,v.status,v.am_user_id,v.notes]);

  const users = db().prepare("SELECT id, name, initials FROM users WHERE active = 1 ORDER BY name").all() as { id: number; name: string; initials: string }[];
  const lots = db().prepare("SELECT line, choice, count(*) n, sum(qty) pcs FROM items WHERE vendor_id = ? AND status='online' GROUP BY line, choice ORDER BY line").all(id) as { line: string; choice: string; n: number; pcs: number }[];
  const uploads = db().prepare("SELECT id, status, rows_ok, rows_total, created_at FROM uploads WHERE vendor_id = ? ORDER BY id DESC").all(id) as { id: number; status: string; rows_ok: number; rows_total: number; created_at: string }[];
  const profileResult = user.role === "admin" ? await portalGet<Profile>(`/admin/vendors/${id}/profile`) : null;
  const pr = profileResult?.ok ? profileResult.data : null;
  const field = (k: string, val: React.ReactNode) => (<div className="grid grid-cols-[9rem_1fr] gap-3 border-b border-line/70 py-2.5 text-sm last:border-0"><dt className="text-stone">{k}</dt><dd className="min-w-0 break-words">{val || <span className="text-stone">—</span>}</dd></div>);
  return (
    <>
      {saveError && <p role="alert">{saveError}</p>}{saved && <p role="status">Supplier saved.</p>}
      <p className="mb-2 text-sm text-stone"><Link href="/console/vendors" className="underline">Vendors</Link> / {v.code}</p>
      <PageHead title={v.name} sub={v.legal_name ?? undefined}>
        {user.role === "admin" && <Link href={`/console/vendors/${v.id}/management`} className="btn btn-ink">Supplier management</Link>}
        <Pill tone={statusTone(v.status)}>{v.status}</Pill>
        <Link href={`/console/uploads/new?vendor=${v.id}`} className="btn btn-ink !h-10">Upload a list</Link>
        <Link href={`/console/inventory?vendor=${v.id}`} className="btn btn-line !h-10 text-ink">View stock</Link>
      </PageHead>
      {profileResult && !profileResult.ok && <div className="mb-6"><ErrorState what="The portal profile of this supplier" failure={profileResult} retryHref={`/console/vendors/${id}`} /></div>}
      {pr && <div className="mb-6 grid gap-4 lg:grid-cols-2">
        <Section title="Onboarding and verification">
          <dl>
            <Fact label="Source">{sourceLabel[pr.facts.source]}{pr.application && <> · <Link className="underline" href={`/console/supplier-enquiries/${pr.application.id}`}>application {pr.application.id.slice(0, 8)}</Link></>}{pr.lead && <> · discovery lead #{pr.lead.id}</>}</Fact>
            <Fact label="Portal account">{portalLabel[pr.facts.portal]}</Fact>
            <Fact label="Company verification"><VerifiedBadge state={pr.facts.verification} /></Fact>
            <Fact label="Products approved">{pr.facts.approved_products} of {pr.facts.products}</Fact>
            <Fact label="Waiting for review">{pr.facts.pending ? <Link className="underline" href="/console/verification">{pr.facts.pending} item(s)</Link> : "Nothing"}</Fact>
            <Fact label="Account manager">{v.am_user_id ? users.find((u) => u.id === v.am_user_id)?.name : null}</Fact>
          </dl>
          <div className="mt-4 flex flex-wrap gap-2">
            <Link className="btn !h-9 !px-3 text-sm" href={`/console/vendors/${v.id}/management`}>Supplier management</Link>
            <Link className="btn !h-9 !px-3 text-sm" href={`/console/supplier-invitations/new?vendor=${v.id}`}>Invite to portal</Link>
            <Link className="btn !h-9 !px-3 text-sm" href="/console/verification">Verification Center</Link>
          </div>
        </Section>
        <Section title="Contacts and categories">
          <ul className="grid gap-2 text-sm">{pr.contacts.map((c, i) => <li key={i}><b className="font-medium">{c.label}</b>{c.name ? ` · ${c.name}` : ""}<div className="text-stone">{[c.email, c.phone].filter(Boolean).join(" · ") || "No contact details"}</div></li>)}</ul>
          <div className="mt-3 flex flex-wrap gap-1">{pr.categories.length ? pr.categories.map((c) => <Pill key={c}>{c}</Pill>) : <span className="text-sm text-stone">No categories recorded.</span>}</div>
        </Section>
        <Section title="Catalog and stock freshness">
          <p className="mb-2 text-sm">{pr.catalog.products} published catalog product(s){Object.keys(pr.catalog.jobs).length ? ` · files: ${Object.entries(pr.catalog.jobs).map(([k, n]) => `${n} ${k}`).join(", ")}` : ""}. Verified lots: <b>{pr.facts.verified_lots}</b>{pr.facts.last_confirmed ? `, last confirmed ${pr.facts.last_confirmed}` : ""}.</p>
          {pr.stock.length === 0 ? <p className="text-sm text-stone">The supplier has not submitted any stock lot in the portal.</p> : <ul className="grid gap-1.5 text-sm">{pr.stock.map((s) => <li key={s.id} className="flex flex-wrap items-center gap-2"><Link className="underline" href={`/console/verification/${s.id}`}>{s.title}</Link><span className="text-stone">{s.quantity} pcs · confirmed {s.confirmed ?? "—"}</span><StatusBadge status={s.verified ? "verified" : s.decision ?? "pending review"} /></li>)}</ul>}
        </Section>
        <Section title="Documents">
          {pr.documents.length === 0 ? <p className="text-sm text-stone">No business documents uploaded.</p> : <ul className="grid gap-1.5 text-sm">{pr.documents.map((d) => <li key={d.id} className="flex flex-wrap items-center gap-2"><Link className="underline" href={`/console/verification/${d.id}`}>{d.title}</Link><StatusBadge status={d.decision ?? "pending review"} /><a className="text-stone underline" href={`/api/supplier-files/${d.revision_id}?admin=1`}>Download</a></li>)}</ul>}
        </Section>
        {pr.duplicates.length > 0 && <Section title="Possible duplicates" note="Open the other record instead of creating a new one.">
          <ul className="grid gap-1.5 text-sm">{pr.duplicates.map((d) => <li key={d.id}><Link className="underline" href={`/console/vendors/${d.id}`}>{d.name}</Link> <span className="text-stone">{d.reasons.join(", ")}</span></li>)}</ul>
        </Section>}
        <Section title="Activity history">
          {pr.activity.length === 0 ? <p className="text-sm text-stone">No portal activity yet.</p> : <ul className="grid gap-1.5 text-[13px]">{pr.activity.slice(0, 12).map((a, i) => <li key={i}>{a.action} <span className="text-stone">· {a.actor_name ?? "Supplier"} · {fmtDateTime(a.created_at)}</span></li>)}</ul>}
        </Section>
      </div>}
      <div className="grid gap-6 lg:grid-cols-[1.3fr_1fr]">
        <Panel className="p-5">
          <dl>
            {field("City", v.city)}{field("Address", v.address)}
            {field("Website", v.website && <a href={v.website} target="_blank" rel="noreferrer" className="underline">{v.website}</a>)}
            {field("Email", v.email && <a href={`mailto:${v.email}`} className="underline">{v.email}</a>)}{field("Phone", v.phone)}
            {field("Type", v.business_type)}
            {field("Product lines", <div className="flex flex-wrap gap-1">{json<string[]>(v.product_lines, []).map((l) => <Pill key={l}>{l}</Pill>)}</div>)}
            {permits(user.role, "supplierCosts") && field("What sources confirm", v.evidence)}{permits(user.role, "supplierCosts") && field("Export evidence", v.export_evidence)}{field("Certifications", v.certifications)}
            {field("Research confidence", v.confidence && <Pill tone={v.confidence === "high" ? "good" : v.confidence === "low" ? "warn" : "info"}>{v.confidence}</Pill>)}
            {field("Sources", <ul className="space-y-1">{json<string[]>(v.sources, []).map((s) => <li key={s}><a href={s} target="_blank" rel="noreferrer" className="break-all text-[13px] underline">{s}</a></li>)}</ul>)}
          </dl>
        </Panel>
        <div className="space-y-6">
          <Panel className="p-5">
            <p className="label-mono text-stone">Account</p>
            <form action={update.bind(null,id,version)} className="mt-3 space-y-3">
              <input type="hidden" name="id" value={v.id} />
              <div><label className="field-label">Supplier name</label><input name="name" required defaultValue={v.name} className="field" /></div>
              <div><label className="field-label">Legal name</label><input name="legal_name" defaultValue={v.legal_name ?? ""} className="field" /></div>
              <div><label className="field-label">City</label><input name="city" required defaultValue={v.city} className="field" /></div>
              <div><label className="field-label">Address</label><input name="address" defaultValue={v.address ?? ""} className="field" /></div>
              <div><label className="field-label">Website</label><input name="website" type="url" defaultValue={v.website ?? ""} className="field" /></div>
              <div><label className="field-label">Contact email</label><input name="email" type="email" defaultValue={v.email ?? ""} className="field" /></div>
              <div className="grid grid-cols-2 gap-3">
                <div><label className="field-label">Status</label><select name="status" aria-label="Supplier status" disabled={user.role !== "admin"} defaultValue={v.status} className="field">{["prospect", "onboarding", "active", ...(user.role === "admin" ? ["blocked"] : [])].map((s) => <option key={s}>{s}</option>)}</select></div>
                <div><label className="field-label">Account manager</label><select name="am" defaultValue={v.am_user_id ?? ""} className="field"><option value="">—</option>{users.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}</select></div>
              </div>
              {permits(user.role, "supplierCosts") && <div><label className="field-label">Notes</label><textarea name="notes" defaultValue={v.notes ?? ""} rows={5} className="field text-sm" readOnly={user.role !== "admin"} /></div>}
              {user.role === "admin" && <button className="btn btn-ink">Save</button>}
              {user.role === "admin" && <p className="text-[12px] text-stone">Blocking takes all of this vendor&apos;s lots offline.</p>}
            </form>
          </Panel>
          <Panel>
            <p className="label-mono border-b border-line px-4 py-3 text-stone">Online stock</p>
            <table className="w-full"><tbody>{lots.map((l) => <tr key={l.line + l.choice}><Td>{l.line}</Td><Td><Pill tone={l.choice === "1st" ? "good" : "warn"}>{l.choice}</Pill></Td><Td className="text-right tabular-nums">{l.n} lots</Td><Td className="text-right tabular-nums">{fmtInt(l.pcs)} pcs</Td></tr>)}</tbody></table>
            {!lots.length && <p className="px-4 py-6 text-sm text-stone">No stock online.</p>}
          </Panel>
          <Panel>
            <p className="label-mono border-b border-line px-4 py-3 text-stone">Uploads</p>
            <table className="w-full"><thead><tr><Th>#</Th><Th>Status</Th><Th className="text-right">Rows</Th><Th>When</Th></tr></thead><tbody>{uploads.map((u) => <tr key={u.id}><Td><Link className="font-mono text-[12px] underline" href={`/console/uploads/${u.id}`}>U-{String(u.id).padStart(4, "0")}</Link></Td><Td><Pill tone={statusTone(u.status)}>{u.status}</Pill></Td><Td className="text-right tabular-nums">{u.rows_ok}/{u.rows_total}</Td><Td className="text-stone">{fmtDateTime(u.created_at)}</Td></tr>)}</tbody></table>
          </Panel>
        </div>
      </div>
    </>
  );
}
