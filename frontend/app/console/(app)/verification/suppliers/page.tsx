import { PageHead, Panel } from "@/components/console/ui";
import { Breadcrumbs, ErrorState } from "@/components/console/workspace";
import { Flash, Section, fieldClass, smallBtn } from "@/components/console/supplier-ui";
import { requireUser } from "@/lib/trade/auth";
import { portal } from "@/lib/trade/supplier-portal";
import { attempt, cleanMessage, finish, portalGet } from "@/lib/trade/supplier-workspace";

export const metadata = { title: "Manage supplier access" };

const href = "/console/verification/suppliers";

type Supplier = { id: number; name: string; email: string; status: string; activated: number; suspended: number;
  invitation_id: string | null; invitation_active: number; invitation_status: string | null };

async function createSupplier(form: FormData) {
  "use server";
  await requireUser("supplierReview");
  const details = Object.fromEntries(["company", "email", "city", "address", "evidence"].map((key) => [key, String(form.get(key) ?? "")]));
  const outcome = await attempt(portal("/admin/managed-suppliers", details, "admin"));
  finish(href, outcome, "Supplier created. Issue the account invitation below.");
}

async function inviteSupplier(id: number, form: FormData) {
  "use server";
  await requireUser("supplierReview");
  const outcome = await attempt(portal(`/admin/vendors/${id}/invite`, {
    authorization: String(form.get("authorization") ?? ""),
  }, "admin"));
  const mode = outcome.ok && outcome.data.mode;
  finish(href, outcome, mode === "mock" ? "Invitation saved to the local mail outbox." : mode === "test" ? "Test invitation created." : "Invitation accepted for delivery.");
}

async function revokeSupplierInvite(id: number, invitation: string) {
  "use server";
  await requireUser("supplierReview");
  const outcome = await attempt(portal(`/admin/vendors/${id}/invitations/${encodeURIComponent(invitation)}/revoke`, {}, "admin"));
  finish(href, outcome, "Invitation revoked.");
}

export default async function ManageSuppliers({ searchParams }: { searchParams: Promise<{ ok?: string; err?: string }> }) {
  await requireUser("supplierReview");
  const [result, query] = await Promise.all([portalGet<{ items: Supplier[]; mode: string }>("/admin/managed-suppliers"), searchParams]);
  return <>
    <Breadcrumbs items={[{ label: "Verification Center", href: "/console/verification" }, { label: "Manage supplier access" }]} />
    <PageHead title="Manage supplier access" sub="Create a verified supplier record and issue a one-time invitation for the supplier to set up their login." />
    <Flash ok={cleanMessage(query.ok)} err={cleanMessage(query.err)} />
    <div className="grid gap-4 lg:grid-cols-[1fr_1.25fr]">
      <Section title="Onboard a supplier" note="Use this form after checking the company's facility in Pakistan.">
        <form action={createSupplier} className="grid gap-3">
          <label className="grid gap-1 text-sm">Company name<input className={fieldClass} name="company" required minLength={2} maxLength={160} /></label>
          <label className="grid gap-1 text-sm">Business email<input className={fieldClass} name="email" type="email" required maxLength={254} /></label>
          <label className="grid gap-1 text-sm">City in Pakistan<input className={fieldClass} name="city" required minLength={2} maxLength={100} /></label>
          <label className="grid gap-1 text-sm">Facility address<input className={fieldClass} name="address" required minLength={5} maxLength={300} /></label>
          <label className="grid gap-1 text-sm">How you verified this facility<textarea className={fieldClass} name="evidence" rows={3} required minLength={8} maxLength={1000} /></label>
          <button className="btn btn-ink justify-self-start">Create supplier</button>
        </form>
      </Section>
      <Section title="Supplier accounts">
        {!result.ok ? <ErrorState what="Supplier accounts" failure={result} retryHref={href} />
          : result.data.items.length === 0 ? <p className="text-sm text-stone">No supplier accounts are assigned to you yet.</p>
          : <ul className="grid gap-3">{result.data.items.map((supplier) => <li key={supplier.id}>
            <Panel className="grid gap-2 p-4">
              <div><strong>{supplier.name}</strong><p className="text-sm text-stone">{supplier.email}</p></div>
              <p className="text-sm">{supplier.suspended || supplier.status === "blocked" ? "Access blocked" : supplier.activated ? "Account activated" : supplier.invitation_active ? `Invitation · ${supplier.invitation_status}` : "Setup pending"}</p>
              {Boolean(supplier.invitation_active && supplier.invitation_id) && <form action={revokeSupplierInvite.bind(null, supplier.id, supplier.invitation_id!)}><button className={smallBtn}>Revoke invitation</button></form>}
              {!supplier.activated && !supplier.invitation_active && !supplier.suspended && supplier.status !== "blocked" && <form action={inviteSupplier.bind(null, supplier.id)} className="flex flex-wrap items-end gap-2">
                {result.data.mode === "resend" && <label className="grid gap-1 text-sm">Type SEND LIVE to deliver<input name="authorization" className={fieldClass} required maxLength={20} /></label>}
                <button className={smallBtn}>Issue invitation</button>
              </form>}
            </Panel>
          </li>)}</ul>}
      </Section>
    </div>
  </>;
}
