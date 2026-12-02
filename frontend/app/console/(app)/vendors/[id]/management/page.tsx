import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { requireUser } from "@/lib/trade/auth";
import { portal } from "@/lib/trade/supplier-portal";
import { PageHead, Panel } from "@/components/console/ui";

async function mutate(id: string, form: FormData) {
  "use server";
  await requireUser("admin");
  if (!/^\d{1,12}$/.test(id)) notFound();
  const action = form.get("action");
  const base = `/admin/vendors/${id}`;
  let path: string;
  let body: unknown;
  if (action === "link") {
    path = "/admin/link";
    body = { vendor_id: Number(id), email: form.get("email") };
  } else if (action === "invite") {
    path = base + "/invite";
    body = { resend: form.has("resend"), authorization: form.get("authorization") };
  } else if (action === "review") {
    path = base + "/review";
    body = { revision_id: Number(form.get("revision_id")), decision: form.get("decision"), reason: form.get("reason") };
  } else if (action === "suspension") {
    path = base + "/suspension";
    body = { suspended: form.get("suspended") === "1", reason: form.get("reason") };
  } else if (action === "revoke") {
    const identifier = String(form.get("identifier"));
    if (!/^[a-f0-9]{32}$/.test(identifier)) notFound();
    path = base + `/invitations/${identifier}/revoke`;
    body = {};
  } else if (action === "message") {
    path = base + "/messages";
    body = { title: form.get("title"), details: form.get("details") };
  } else if (action === "queueCatalog") {
    const revision = String(form.get("revision_id"));
    if (!/^\d{1,12}$/.test(revision)) notFound();
    path = base + `/catalogs/${revision}/queue`;
    body = {};
  } else if (action === "commercialLink") {
    const stock = String(form.get("stock_id"));
    if (!/^\d{1,12}$/.test(stock)) notFound();
    path = base + `/stock/${stock}/commercial-link`;
    body = { catalog_id: Number(form.get("catalog_id")) };
  } else {
    notFound();
  }
  const response = await portal(path, body, "admin").catch(() => null);
  redirect(`/console/vendors/${id}/management?${response?.ok ? "saved" : "error"}=1`);
}

const input = "w-full min-w-0 rounded border border-line bg-paper px-3 py-2";
const button = "btn btn-ink justify-self-start";
type Workspace = {
  vendor: { id: number; name: string; email: string | null; status: string };
  profile: { email: string; email_verified_at: string | null; suspended: number } | null;
  records: { id: number; revision_id: number; kind: string; decision: string | null; reason: string | null; payload: Record<string, string | number> }[];
  invitations: { id: string; email: string; state: string; expires_at: string }[];
  activity: { action: string; detail: string; actor_id: number | null; created_at: string }[];
  qualification: { id: number; status: string; review_status: string; report: string | null } | null;
  catalog_products: { id: number; name: string }[];
};

export default async function VendorManagement({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ saved?: string; error?: string }> }) {
  await requireUser("admin");
  const { id } = await params;
  if (!/^\d{1,12}$/.test(id)) notFound();
  const response = await portal(`/admin/vendors/${id}`, undefined, "admin").catch(() => null);
  if (response?.status === 404) notFound();
  if (!response?.ok) return <p role="alert">Supplier management is unavailable. Check the backend and supplier portal schema.</p>;
  const { vendor, profile, records, invitations, activity, qualification, catalog_products } = await response.json() as Workspace;
  const { saved, error } = await searchParams;
  const action = mutate.bind(null, id);
  return <>
    <Link href={`/console/vendors/${id}`} className="underline">Supplier overview</Link>
    <PageHead title={vendor.name} sub="Supplier account, submissions and verification history" />
    {saved && <p role="status" className="mb-4">Action saved.</p>}
    {error && <p role="alert" className="mb-4 text-red-800">The action could not be completed. Review the account and invitation history before retrying.</p>}
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <Panel className="min-w-0 p-5"><h2 className="mb-3 font-semibold">Supplier account</h2>
        {profile ? <>
          <p className="break-all">{profile.email} · {profile.suspended ? "Suspended" : profile.email_verified_at ? "Registered" : "Awaiting registration"}</p>
          <form action={action} className="mt-3 grid gap-2">
            <input type="hidden" name="action" value="suspension" /><input type="hidden" name="suspended" value={profile.suspended ? "0" : "1"} />
            <label className="grid gap-1">Reason<input className={input} name="reason" required maxLength={1000} /></label>
            <button className={button}>{profile.suspended ? "Reactivate account" : "Suspend account"}</button>
          </form>
        </> : <form action={action} className="grid gap-2">
          <input type="hidden" name="action" value="link" />
          <label className="grid gap-1">Account email<input className={input} name="email" type="email" defaultValue={vendor.email ?? ""} required maxLength={254} /></label>
          <button className={button}>Open onboarding</button>
        </form>}
      </Panel>
      <Panel className="min-w-0 p-5"><h2 className="mb-3 font-semibold">Invitation history</h2>
        {profile && !profile.suspended && !profile.email_verified_at && <form action={action} className="grid gap-2">
          <input type="hidden" name="action" value="invite" />
          <label className="grid gap-1">For live delivery, enter SEND LIVE<input className={input} name="authorization" maxLength={20} /></label>
          <label><input type="checkbox" name="resend" /> Replace existing invitation</label>
          <button className={button}>Send invitation</button>
        </form>}
        <ul className="mt-3 grid gap-3">{invitations.map((item) => <li key={item.id} className="border-t border-line pt-3">
          <div className="break-all">{item.state} · {item.email}</div><div className="text-sm text-stone">Expires {item.expires_at.slice(0, 10)}</div>
          {!["Expired", "Accepted", "Revoked"].includes(item.state) && <form action={action}>
            <input type="hidden" name="action" value="revoke" /><input type="hidden" name="identifier" value={item.id} />
            <button className="underline">Revoke invitation</button>
          </form>}
        </li>)}</ul>
        {!invitations.length && <p className="mt-2 text-sm text-stone">No invitations recorded.</p>}
      </Panel>
    </div>
    <Panel className="mt-4 p-5">
      <h2 className="mb-3 font-semibold">Supplier Qualification</h2>
      {qualification ? <>
        <p>{qualification.status} · {qualification.review_status}</p>
        {qualification.report && <details className="mt-2"><summary>View agent report</summary>
          <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-words text-xs">{qualification.report}</pre>
        </details>}
      </> : <p>No linked qualification report.</p>}
      <Link href="/console/admin/agents/supplier-qualification" className="mt-2 inline-block underline">Open Supplier Qualification</Link>
    </Panel>
    {profile && <Panel className="mt-4 p-5">
      <h2 className="mb-3 font-semibold">Send a portal message</h2>
      <form action={action} className="grid gap-2">
        <input type="hidden" name="action" value="message" />
        <label className="grid gap-1">Subject<input name="title" required maxLength={160} className={input} /></label>
        <label className="grid gap-1">Message<textarea name="details" required maxLength={4000} className={input} /></label>
        <button className={button}>Send to Supplier Portal</button>
      </form>
    </Panel>}
    <h2 className="mb-3 mt-6 font-semibold">Supplier submissions</h2>
    {!records.length && <p>No supplier submissions.</p>}
    <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">{records.map((row) => <Panel key={row.id} className="min-w-0 p-5">
      <h3 id={`submission-${row.id}`} className="scroll-mt-24 font-semibold">{row.payload.title}</h3>
      <p className="text-sm text-stone">{row.kind} · {row.kind === "message" ? "Recorded" : row.decision ?? "Pending review"}</p>
      <dl className="my-2 text-sm">{Object.entries(row.payload).filter(([key, value]) => !["title", "sha256"].includes(key) && value !== "").map(([key, value]) => <div key={key} className="flex flex-wrap gap-2"><dt className="capitalize text-stone">{key.replaceAll("_", " ")}</dt><dd className="whitespace-pre-wrap break-words">{value}</dd></div>)}</dl>
      {row.payload.sha256 && <a className="underline" href={`/api/supplier-files/${row.revision_id}?admin=1`}>Download file</a>}
      {row.kind === "catalog" && <form action={action} className="mt-2">
        <input type="hidden" name="action" value="queueCatalog" /><input type="hidden" name="revision_id" value={row.revision_id} />
        <button className={button}>Queue catalog extraction</button>
      </form>}
      {row.kind === "stock" && row.decision === "Approved" && catalog_products.length > 0 && <form action={action} className="mt-3 grid gap-2">
        <input type="hidden" name="action" value="commercialLink" /><input type="hidden" name="stock_id" value={row.id} />
        <label className="grid gap-1">Published catalog product<select className={input} name="catalog_id" required>
          <option value="">Select the matching product</option>
          {catalog_products.map((product) => <option key={product.id} value={product.id}>{product.name} · #{product.id}</option>)}
        </select></label>
        <button className={button}>Link to commercial catalog</button>
      </form>}
      {row.reason && <p className="mt-2 text-sm">{row.reason}</p>}
      {row.kind !== "message" && <form action={action} className="mt-3 grid gap-2">
        <input type="hidden" name="action" value="review" /><input type="hidden" name="revision_id" value={row.revision_id} />
        <label className="grid gap-1">Decision<select className={input} name="decision" defaultValue="Changes requested"><option>Changes requested</option><option>Approved</option><option>Rejected</option></select></label>
        <label className="grid gap-1">Review reason<input className={input} name="reason" required maxLength={1500} /></label>
        <button className={button}>Save decision</button>
      </form>}
    </Panel>)}</div>
    <Panel className="mt-6 p-5"><h2 className="mb-3 font-semibold">Activity history</h2>
      {!activity.length && <p>No activity recorded.</p>}
      <ul className="grid gap-2 text-sm">{activity.map((item, i) => <li key={i}>{item.created_at} · {item.action} · {item.actor_id ? `Admin #${item.actor_id}` : "Supplier"} <span className="text-stone">{item.detail}</span></li>)}</ul>
    </Panel>
  </>;
}
