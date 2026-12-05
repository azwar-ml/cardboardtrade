import Link from "next/link";
import { notFound } from "next/navigation";
import { PageHead, Panel, Td, Th, fmtDateTime } from "@/components/console/ui";
import { Breadcrumbs, ErrorState, StatusBadge } from "@/components/console/workspace";
import { Fact, Flash, Section, fieldClass, kindLabel, smallBtn } from "@/components/console/supplier-ui";
import { BuyerListingControls } from "@/components/console/BuyerListingControls";
import { requireUser } from "@/lib/trade/auth";
import { portal } from "@/lib/trade/supplier-portal";
import { attempt, cleanMessage, finish, portalGet } from "@/lib/trade/supplier-workspace";

export const metadata = { title: "Verification item" };

const here = (id: string) => `/console/verification/${id}`;

async function decide(id: string, form: FormData) {
  "use server";
  await requireUser("supplierReview");
  if (!/^\d{1,12}$/.test(id)) notFound();
  const vendor = String(form.get("vendor"));
  const decision = String(form.get("decision"));
  const reason = String(form.get("reason") ?? "").trim() || (decision === "Approved" ? "Reviewed and approved." : "");
  if (!reason) finish(here(id), { ok: false, detail: "A reason is required for this decision. The supplier can see it." }, "");
  const outcome = await attempt(portal(`/admin/vendors/${vendor}/review`, { revision_id: Number(form.get("revision")), decision, reason }, "admin"));
  finish(here(id), outcome, decision === "Approved" ? "Approved. This item is now verified." : decision === "Rejected" ? "Rejected." : "Correction requested. The supplier sees your reason in the portal.");
}

async function assign(id: string, form: FormData) {
  "use server";
  await requireUser("admin");
  if (!/^\d{1,12}$/.test(id)) notFound();
  const user = String(form.get("user") ?? "");
  const outcome = await attempt(portal(`/admin/records/${id}/assign`, { user_id: user ? Number(user) : null }, "admin"));
  finish(here(id), outcome, user ? "Reviewer assigned." : "Reviewer removed.");
}

async function activateSupplier(id: string, vendor: number, revision: number) {
  "use server";
  await requireUser("supplierReview");
  const outcome = await attempt(portal(`/admin/vendors/${vendor}/activate`, { revision_id: revision }, "admin"));
  finish(here(id), outcome, "Supplier activated.");
}

type Rec = { id: number; kind: string; vendor_id: number; revision_id: number; payload: Record<string, string | number | null>; decision: string | null; reason: string | null; created_at: string; status: string; title: string };
type Detail = {
  record: Rec; vendor: { id: number; name: string; email: string | null; status: string };
  reviews: { id: number; revision_id: number; decision: string; reason: string; created_at: string; actor_name: string | null }[];
  revisions: { id: number; payload: Record<string, string | number>; created_at: string; decision: string | null; reason: string | null }[];
  assignment: { user_id: number; assigned_name: string; assigned_at: string } | null; reviewers: { id: number; name: string }[];
  related: { company: Rec | null; parent: Rec | null; documents: Rec[] };
  checks: { label: string; ok: boolean }[] | null; verified: boolean;
  activity: { action: string; detail: string; created_at: string; actor_name: string | null }[];
  preview: string[][] | null; advisory: { status: string; review_status: string; report: string | null } | null;
};

const hidden = new Set(["title", "sha256", "key"]);

export default async function VerificationItem({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ ok?: string; err?: string }> }) {
  const user = await requireUser("supplierReview");
  const { id } = await params;
  if (!/^\d{1,12}$/.test(id)) notFound();
  const f = await searchParams;
  const result = await portalGet<Detail>(`/admin/records/${id}`);
  if (!result.ok && result.status === 404) notFound();
  const crumbs = <Breadcrumbs items={[{ label: "Verification Center", href: "/console/verification" }, { label: `Item ${id}` }]} />;
  if (!result.ok) return <>{crumbs}<ErrorState what="This item" failure={result} retryHref={here(id)} /></>;
  const d = result.data;
  const r = d.record;
  const isFile = Boolean(r.payload.sha256);
  const isPdf = r.payload.file_kind === "pdf";
  return <>
    {crumbs}
    <PageHead title={r.title} sub={<>{kindLabel[r.kind] ?? r.kind} from <Link className="underline" href={`/console/vendors/${d.vendor.id}`}>{d.vendor.name}</Link> · submitted {fmtDateTime(r.created_at)}</>}>
      <StatusBadge status={r.status === "pending" ? "pending review" : r.status} />
      {r.kind === "stock" && <StatusBadge status={d.verified ? "verified" : "unverified"} title="Whether this lot currently counts as verified virtual inventory" />}
    </PageHead>
    <Flash ok={f.ok ? cleanMessage(f.ok) : undefined} err={f.err ? cleanMessage(f.err) : undefined} />
    {r.kind === "stock" && <BuyerListingControls id={id} returnTo={here(id)} />}
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1.3fr_1fr]">
      <div className="grid min-w-0 grid-cols-1 content-start gap-4">
        <Section title="Submitted evidence" note="The latest version from the supplier. Earlier versions are listed below.">
          <dl>{Object.entries(r.payload).filter(([k, v]) => !hidden.has(k) && v !== "" && v != null).map(([k, v]) => <Fact key={k} label={k.replaceAll("_", " ")}>{String(v)}</Fact>)}</dl>
          {isFile && <div className="mt-4 grid gap-3">
            <div className="flex gap-2"><a className={smallBtn} href={`/api/supplier-files/${r.revision_id}?admin=1`}>Download file</a>
              {r.payload.scan_status && <span className="self-center text-[12.5px] text-stone">Malware scan: {String(r.payload.scan_status)}</span>}</div>
            {isPdf && <iframe title="Document preview" src={`/api/supplier-files/${r.revision_id}?admin=1&inline=1`} className="h-[28rem] w-full rounded border border-line bg-white" sandbox="" />}
            {d.preview && <div className="overflow-x-auto"><table className="w-full text-left text-[12.5px]"><tbody>{d.preview.map((row, i) => <tr key={i}>{row.map((c, j) => <td key={j} className="border border-line px-2 py-1">{c}</td>)}</tr>)}</tbody></table><p className="mt-1 text-[12px] text-stone">First rows of the file. Extraction and publishing happen in Catalog Intake.</p></div>}
            {!isPdf && !d.preview && <p className="text-[12.5px] text-stone">No in-page preview for this file type. Download it to check.</p>}
          </div>}
        </Section>

        {d.checks && <Section title="Why this lot is or is not verified inventory" note="All checks must pass at the same time.">
          <ul className="grid gap-1.5 text-sm">{d.checks.map((c) => <li key={c.label} className="flex gap-2"><span className={c.ok ? "text-[#1f6b3a]" : "text-[#a12d16]"}>{c.ok ? "Pass" : "Fail"}</span><span>{c.label}</span></li>)}</ul>
          {user.role === "admin" && <p className="mt-3 text-[12.5px]"><Link className="underline" href={`/console/verified-inventory/${r.id}`}>Open lot and buyer visibility</Link></p>}
        </Section>}

        <Section title="Related records">
          <ul className="grid gap-1.5 text-sm">
            {d.related.company && <li>Company profile: <Link className="underline" href={`/console/verification/${d.related.company.id}`}>{d.related.company.title}</Link> <StatusBadge status={d.related.company.status} /></li>}
            {d.related.parent && <li>Product: <Link className="underline" href={`/console/verification/${d.related.parent.id}`}>{d.related.parent.title}</Link> <StatusBadge status={d.related.parent.status} /></li>}
            {d.related.documents.filter((x) => x.id !== r.id).map((x) => <li key={x.id}>Document: <Link className="underline" href={`/console/verification/${x.id}`}>{x.title}</Link> <StatusBadge status={x.status} /></li>)}
            {!d.related.company && !d.related.parent && d.related.documents.length === 0 && <li className="text-stone">No related records.</li>}
          </ul>
        </Section>

        <Section title="Version history" note="Every change the supplier makes is a new version. A changed version needs a new review.">
          <Panel className="overflow-x-auto"><table className="w-full text-left"><thead><tr><Th>Version</Th><Th>Submitted</Th><Th>Decision</Th><Th>Reason</Th></tr></thead>
            <tbody>{d.revisions.map((v) => <tr key={v.id}><Td>#{v.id}{v.id === r.revision_id ? " (current)" : ""}</Td><Td>{fmtDateTime(v.created_at)}</Td><Td>{v.decision ?? "Pending"}</Td><Td className="max-w-xs whitespace-normal">{v.reason ?? "—"}</Td></tr>)}</tbody></table></Panel>
        </Section>
      </div>

      <div className="grid min-w-0 grid-cols-1 content-start gap-4">
        <Section title="Decision" note="Approving makes this version count as verified. It does not verify anything else from this supplier.">
          <p className="mb-3 text-sm">Current status: <StatusBadge status={r.status === "pending" ? "pending review" : r.status} />{r.reason && <span className="mt-1 block text-stone">Last reason: {r.reason}</span>}</p>
          <form action={decide.bind(null, id)} className="grid gap-3">
            <input type="hidden" name="vendor" value={r.vendor_id} /><input type="hidden" name="revision" value={r.revision_id} />
            <label className="grid gap-1 text-[12px] text-stone">Reason (required to reject or request a correction; shown to the supplier)
              <textarea name="reason" rows={3} maxLength={1500} className={fieldClass} /></label>
            <div className="flex flex-wrap gap-2">
              <button name="decision" value="Approved" className="btn btn-ink !h-9 !px-3 text-sm">Approve</button>
              <button name="decision" value="Changes requested" className={smallBtn}>Request correction</button>
              <button name="decision" value="Rejected" className={`${smallBtn} !border-[#a12d16] !text-[#a12d16]`}>Reject</button>
            </div>
          </form>
        </Section>
        {r.kind === "company" && r.decision === "Approved" && d.vendor.status === "onboarding" && <Section title="Supplier activation" note="Activate after reviewing the current company profile and required documents.">
          <form action={activateSupplier.bind(null, id, r.vendor_id, r.revision_id)}><button className={smallBtn}>Activate verified supplier</button></form>
        </Section>}
        <Section title="Reviewer">
          <p className="mb-3 text-sm">Assigned to: <b>{d.assignment?.assigned_name ?? "nobody"}</b></p>
          {user.role === "admin" && <form action={assign.bind(null, id)} className="flex flex-wrap gap-2">
            <select name="user" defaultValue={d.assignment?.user_id ?? ""} aria-label="Reviewer" className={`${fieldClass} !w-auto min-w-40 flex-1`}><option value="">Unassigned</option>{d.reviewers.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}</select>
            <button className={smallBtn}>Save reviewer</button>
          </form>}
        </Section>
        {d.advisory && <Section title="AI qualification report (advice only)" note="This report never verifies a supplier. A person decides above.">
          <p className="text-sm">{d.advisory.status} · {d.advisory.review_status}</p>
          {d.advisory.report && <details className="mt-2"><summary className="cursor-pointer text-sm">Read the report</summary><pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-words text-xs">{d.advisory.report}</pre></details>}
        </Section>}
        <Section title="Reviews of this item">
          {d.reviews.length === 0 ? <p className="text-sm text-stone">No reviews yet.</p> : <ol className="grid gap-3">{d.reviews.map((x) => <li key={x.id} className="text-sm"><b className="font-medium">{x.decision}</b> on version #{x.revision_id}<div className="text-stone">{x.actor_name ?? "Admin"} · {fmtDateTime(x.created_at)}</div><p className="whitespace-pre-wrap break-words">{x.reason}</p></li>)}</ol>}
        </Section>
        <Section title="Supplier activity"><ul className="grid gap-1.5 text-[13px]">{d.activity.slice(0, 12).map((a, i) => <li key={i}>{a.action} <span className="text-stone">· {a.actor_name ?? "Supplier"} · {fmtDateTime(a.created_at)}</span></li>)}</ul></Section>
      </div>
    </div>
  </>;
}
