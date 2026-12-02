import Link from "next/link";
import { notFound } from "next/navigation";
import { PageHead, Pill, fmtDateTime } from "@/components/console/ui";
import { Breadcrumbs, ErrorState } from "@/components/console/workspace";
import { ApplicationStatus, Fact, Flash, Section, fieldClass, smallBtn } from "@/components/console/supplier-ui";
import { requireUser } from "@/lib/trade/auth";
import { supplierOnboarding } from "@/lib/trade/supplier-onboarding";
import { portal } from "@/lib/trade/supplier-portal";
import { applicationsGet, attempt, cleanMessage, finish } from "@/lib/trade/supplier-workspace";

export const metadata = { title: "Supplier application" };

const here = (id: string) => `/console/supplier-enquiries/${id}`;
const validId = (id: string) => /^[a-f0-9]{32}$/.test(id);
const text = (form: FormData, name: string) => String(form.get(name) ?? "").trim();

async function decide(id: string, form: FormData) {
  "use server";
  await requireUser("admin");
  if (!validId(id)) notFound();
  const action = text(form, "action");
  let reason = text(form, "reason");
  if (!reason && action === "Approved") reason = "Approved after review.";
  if (!reason) finish(here(id), { ok: false, detail: "Enter a reason. It is kept in the history." }, "");
  const outcome = await attempt(supplierOnboarding(`/applications/${id}/review`, { action, reason }));
  finish(here(id), outcome, action === "Note" ? "Note added." : `Status changed to ${action}.`);
}

async function assign(id: string, form: FormData) {
  "use server";
  await requireUser("admin");
  if (!validId(id)) notFound();
  const user = text(form, "user");
  const outcome = await attempt(supplierOnboarding(`/applications/${id}/assign`, { user_id: user ? Number(user) : null }));
  finish(here(id), outcome, user ? "Reviewer assigned." : "Reviewer removed.");
}

async function linkExisting(id: string, form: FormData) {
  "use server";
  await requireUser("admin");
  if (!validId(id)) notFound();
  const vendor = text(form, "vendor");
  if (!/^\d{1,12}$/.test(vendor)) finish(here(id), { ok: false, detail: "Enter the numeric supplier ID." }, "");
  const outcome = await attempt(portal("/admin/link", { application_id: id, vendor_id: Number(vendor) }, "admin"));
  finish(here(id), outcome, "Application linked to the existing supplier. No new record was created.");
}

const fields: [string, string][] = [
  ["representative", "Representative"], ["email", "Business email"], ["phone", "Phone"], ["whatsapp", "WhatsApp"], ["website", "Website"],
  ["address", "Address"], ["city", "City"], ["country", "Operating country"], ["business_type", "Business type"], ["categories", "Packaging categories"],
  ["registration", "Registration number"], ["manufacturing", "Manufacturing capabilities"], ["export", "Export capabilities"], ["notes", "Additional information"],
];

type Detail = {
  application: { id: string; company: string; email: string; details: string; status: string; assigned_to: number | null; assigned_name: string | null; duplicate_of: string | null; created_at: string };
  history: { id: number; actor_id: number | null; actor_name: string | null; action: string; reason: string; created_at: string }[];
  similar: { id: string; company: string; status: string; created_at: string; reasons: string[] }[];
  vendor_matches: { id: number; name: string; status: string; reasons: string[] }[];
  linked_vendor: { id: number; name: string; status: string } | null;
  invitation: { id: string; status: string; created_at: string; expires_at: string; consumed_at: string | null; revoked_at: string | null } | null;
  reviewers: { id: number; name: string }[];
};

export default async function SupplierEnquiry({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ ok?: string; err?: string }> }) {
  const me = await requireUser("admin");
  const { id } = await params;
  if (!validId(id)) notFound();
  const { ok, err } = await searchParams;
  const result = await applicationsGet<Detail>(`/applications/${id}`);
  if (!result.ok && result.status === 404) notFound();
  const crumbs = <Breadcrumbs items={[{ label: "Supplier Enquiries", href: "/console/supplier-enquiries" }, { label: id.slice(0, 8) }]} />;
  if (!result.ok) return <>{crumbs}<ErrorState what="This application" failure={result} retryHref={here(id)} /></>;
  const { application: a, history, similar, vendor_matches, linked_vendor, invitation, reviewers } = result.data;
  const details = JSON.parse(a.details) as Record<string, string>;
  const open = !["Approved", "Rejected"].includes(a.status);
  const inviteLive = invitation && !invitation.consumed_at && !invitation.revoked_at && invitation.expires_at > new Date().toISOString();
  return <>
    {crumbs}
    <PageHead title={a.company} sub={<>Reference <span className="font-mono">{a.id}</span> · received {fmtDateTime(a.created_at)}</>}>
      <ApplicationStatus status={a.status} />
      {a.duplicate_of && <Pill tone="warn">Possible duplicate</Pill>}
    </PageHead>
    <Flash ok={ok ? cleanMessage(ok) : undefined} err={err ? cleanMessage(err) : undefined} />

    <div className="grid gap-4 lg:grid-cols-[1.3fr_1fr]">
      <div className="grid content-start gap-4">
        <Section title="Application data" note="Exactly what the supplier entered on the public form.">
          <dl>
            <Fact label="Company">{a.company}</Fact>
            {fields.map(([key, label]) => <Fact key={key} label={label}>{details[key]}</Fact>)}
          </dl>
        </Section>

        <Section title="Duplicate detection" note="Compared by email, company name, phone, website and registration number.">
          {similar.length === 0 && vendor_matches.length === 0 && <p className="text-sm text-stone">No other application or existing supplier matches this one.</p>}
          {similar.length > 0 && <>
            <h3 className="mb-2 text-[13px] font-medium">Other applications</h3>
            <ul className="mb-4 grid gap-2">{similar.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center gap-2 text-sm">
                <Link className="underline" href={here(s.id)}>{s.company}</Link><ApplicationStatus status={s.status} />
                <span className="text-stone">{s.reasons.join(", ")} · {fmtDateTime(s.created_at)}</span>
              </li>))}</ul>
          </>}
          {vendor_matches.length > 0 && <>
            <h3 className="mb-2 text-[13px] font-medium">Existing suppliers</h3>
            <ul className="grid gap-2">{vendor_matches.map((v) => (
              <li key={v.id} className="flex flex-wrap items-center gap-2 text-sm">
                <Link className="underline" href={`/console/vendors/${v.id}`}>{v.name}</Link><Pill>{v.status}</Pill>
                <span className="text-stone">{v.reasons.join(", ")}</span>
                {!linked_vendor && (
                  <form action={linkExisting.bind(null, a.id)} className="ml-auto"><input type="hidden" name="vendor" value={v.id} /><button className={smallBtn}>Link to this supplier</button></form>
                )}
              </li>))}</ul>
            <p className="mt-3 text-[12.5px] text-stone">Link the application to an existing supplier instead of creating a second record.</p>
          </>}
        </Section>

        <Section title="Activity and notes" note="Status changes, contact attempts, assignments and internal notes. Newest first.">
          <ol className="grid gap-4">{history.map((item) => (
            <li key={item.id} className="border-l-2 border-line pl-4">
              <div className="flex flex-wrap items-center gap-2 text-sm"><b className="font-medium">{item.action}</b><span className="text-stone">{item.actor_id ? item.actor_name ?? `Admin #${item.actor_id}` : "Applicant"} · {fmtDateTime(item.created_at)}</span></div>
              <p className="mt-1 whitespace-pre-wrap break-words text-sm">{item.reason}</p>
            </li>))}</ol>
        </Section>
      </div>

      <div className="grid content-start gap-4">
        <Section title="Next step">
          {a.status === "Approved" ? (
            linked_vendor ? <div className="grid gap-2 text-sm">
              <p>Linked to <Link className="underline" href={`/console/vendors/${linked_vendor.id}`}>{linked_vendor.name}</Link>.</p>
              {invitation ? <p>Latest invitation: <b>{invitation.consumed_at ? "accepted" : invitation.revoked_at ? "revoked" : inviteLive ? "sent" : "expired"}</b>. <Link className="underline" href={`/console/supplier-invitations/${invitation.id}`}>View delivery history</Link></p> : <p className="text-stone">No invitation has been sent yet.</p>}
              {!invitation?.consumed_at && <Link className="btn btn-ink !h-9 !px-3 text-sm justify-self-start" href={`/console/supplier-invitations/new?application=${a.id}`}>{inviteLive ? "Resend invitation" : "Invite supplier"}</Link>}
            </div> : <div className="grid gap-2 text-sm">
              <p>This application is approved. Preview the invitation, then send it. A supplier account is opened when you send.</p>
              <Link className="btn btn-ink !h-9 !px-3 text-sm justify-self-start" href={`/console/supplier-invitations/new?application=${a.id}`}>Invite supplier</Link>
            </div>
          ) : a.status === "Rejected" ? <p className="text-sm text-stone">Rejected. Record a new decision below if this needs to be reopened.</p>
            : <p className="text-sm text-stone">Approve the application to make this supplier eligible for an invitation.</p>}
        </Section>

        <Section title="Reviewer">
          <p className="mb-3 text-sm">Assigned to: <b>{a.assigned_name ?? "nobody"}</b></p>
          <form action={assign.bind(null, a.id)} className="flex flex-wrap gap-2">
            <select name="user" defaultValue={a.assigned_to ?? ""} className={`${fieldClass} !w-auto min-w-40 flex-1`} aria-label="Reviewer">
              <option value="">Unassigned</option>{reviewers.map((r) => <option key={r.id} value={r.id}>{r.name}{r.id === me.id ? " (you)" : ""}</option>)}
            </select>
            <button className={smallBtn}>Save reviewer</button>
          </form>
        </Section>

        <Section title="Decision" note="A reason is required. It is saved in the activity history.">
          <form action={decide.bind(null, a.id)} className="grid gap-3">
            <label className="grid gap-1 text-[12px] text-stone">Reason or message to keep on record
              <textarea name="reason" rows={3} maxLength={1500} className={fieldClass} placeholder="For example: asked for the registration certificate by email." />
            </label>
            <div className="flex flex-wrap gap-2">
              <button name="action" value="More information requested" className={smallBtn}>Request more information</button>
              <button name="action" value="Under initial review" className={smallBtn}>Mark under review</button>
              <button name="action" value="Contacted" className={smallBtn}>Mark contacted</button>
              <button name="action" value="Rejected" className={`${smallBtn} !border-[#a12d16] !text-[#a12d16]`}>Reject</button>
              {open && <button name="action" value="Approved" className="btn btn-ink !h-9 !px-3 text-sm">Approve</button>}
            </div>
            <p className="text-[12px] text-stone">Approve does not verify the supplier. It only allows an invitation. Company, documents and stock are verified separately in the Verification Center.</p>
          </form>
        </Section>

        <Section title="Internal note" note="Visible to admins only. Never sent to the applicant.">
          <form action={decide.bind(null, a.id)} className="grid gap-2">
            <input type="hidden" name="action" value="Note" />
            <textarea name="reason" required rows={3} maxLength={1500} className={fieldClass} aria-label="Internal note" />
            <button className={`${smallBtn} justify-self-start`}>Add note</button>
          </form>
        </Section>

        <Section title="Link to an existing supplier" note="Use this when the duplicate check missed a match.">
          <form action={linkExisting.bind(null, a.id)} className="flex flex-wrap gap-2">
            <input name="vendor" inputMode="numeric" pattern="[0-9]+" placeholder="Supplier ID" aria-label="Supplier ID" className={`${fieldClass} !w-32`} />
            <button className={smallBtn}>Link</button>
          </form>
        </Section>
      </div>
    </div>
  </>;
}
