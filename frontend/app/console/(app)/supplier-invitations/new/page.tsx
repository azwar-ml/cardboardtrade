import Link from "next/link";
import { redirect } from "next/navigation";
import { PageHead } from "@/components/console/ui";
import { Breadcrumbs, ErrorState } from "@/components/console/workspace";
import { Fact, Flash, Section, fieldClass } from "@/components/console/supplier-ui";
import { requireUser } from "@/lib/trade/auth";
import { portal } from "@/lib/trade/supplier-portal";
import { attempt, cleanMessage, portalGet } from "@/lib/trade/supplier-workspace";
import { loadJson } from "@/lib/trade/load";

export const metadata = { title: "Send invitation" };

type Preview = { company: string; recipient: string; vendor_id: number | null; subject: string; body: string; expires_days: number; will_open_account: boolean; mode: string; blockers: string[]; active_invitation: { id: string; status: string; expires_at: string } | null };

async function send(form: FormData) {
  "use server";
  await requireUser("admin");
  const application = String(form.get("application") ?? "");
  const vendor = String(form.get("vendor") ?? "");
  const body: Record<string, unknown> = { resend: true, authorization: String(form.get("authorization") ?? ""), email: String(form.get("email") ?? "") };
  if (/^[a-f0-9]{32}$/.test(application)) body.application_id = application;
  if (/^\d{1,12}$/.test(vendor)) body.vendor_id = Number(vendor);
  const outcome = await attempt(portal("/admin/invitations", body, "admin"));
  const back = `/console/supplier-invitations/new?${new URLSearchParams(application ? { application } : { vendor })}`;
  if (!outcome.ok) redirect(`${back}&err=${encodeURIComponent(outcome.detail)}`);
  redirect(`/console/supplier-invitations?ok=${encodeURIComponent("Invitation sent to " + body.email)}`);
}

export default async function NewInvitation({ searchParams }: { searchParams: Promise<{ application?: string; vendor?: string; err?: string }> }) {
  await requireUser("admin");
  const f = await searchParams;
  const application = /^[a-f0-9]{32}$/.test(f.application ?? "") ? f.application! : "";
  const vendor = /^\d{1,12}$/.test(f.vendor ?? "") ? f.vendor! : "";
  const crumbs = <Breadcrumbs items={[{ label: "Supplier Invitations", href: "/console/supplier-invitations" }, { label: "Preview and send" }]} />;
  if (!application && !vendor) return <>{crumbs}<PageHead title="Send an invitation" /><p className="text-sm">Pick a supplier from the <Link className="underline" href="/console/supplier-invitations">Ready to invite</Link> list.</p></>;
  const result = await loadJson<Preview>(portal("/admin/invitations/preview", application ? { application_id: application } : { vendor_id: Number(vendor) }, "admin"));
  if (!result.ok) return <>{crumbs}<ErrorState what="The invitation preview" failure={result} retryHref={`/console/supplier-invitations/new?${application ? "application=" + application : "vendor=" + vendor}`} /></>;
  const p = result.data;
  void portalGet;
  const blocked = p.blockers.length > 0;
  return <>
    {crumbs}
    <PageHead title={`Invite ${p.company}`} sub="Check the recipient and message. The activation link is created when you send, works once, and expires." />
    <Flash err={f.err ? cleanMessage(f.err) : undefined} />
    <div className="grid max-w-3xl gap-4">
      <Section title="Preview">
        <dl>
          <Fact label="Recipient">{p.recipient}</Fact>
          <Fact label="Subject">{p.subject}</Fact>
          <Fact label="Message"><pre className="whitespace-pre-wrap font-sans">{p.body}</pre></Fact>
          <Fact label="Link expires">{p.expires_days} days after sending</Fact>
          <Fact label="Account">{p.will_open_account ? "A supplier portal account is opened when you send." : "The supplier already has an account waiting for activation."}</Fact>
          <Fact label="Delivery">{p.mode === "resend" ? "Live provider" : p.mode === "disabled" ? "Disabled" : "Mock outbox (no real email is sent)"}</Fact>
        </dl>
        {p.active_invitation && <p className="mt-3 text-sm text-[#9a4a12]">An invitation is already active (expires {p.active_invitation.expires_at.slice(0, 10)}). Sending replaces it and the old link stops working.</p>}
      </Section>
      {blocked ? <Section title="Cannot send yet"><ul className="list-disc pl-5 text-sm">{p.blockers.map((b) => <li key={b}>{b}</li>)}</ul></Section> : (
        <form action={send} className="grid gap-3 rounded-[8px] border border-line bg-paper p-5">
          <input type="hidden" name="application" value={application} /><input type="hidden" name="vendor" value={vendor} />
          <label className="grid gap-1 text-[12px] text-stone">Recipient email<input name="email" type="email" defaultValue={p.recipient} className={fieldClass} required /></label>
          {p.mode === "resend" && <label className="grid gap-1 text-[12px] text-stone">Type SEND LIVE to confirm a real email<input name="authorization" maxLength={20} className={fieldClass} /></label>}
          <div className="flex gap-2"><button className="btn btn-ink !h-9 !px-3 text-sm" disabled={p.mode === "disabled"}>Send invitation</button><Link href="/console/supplier-invitations" className="btn !h-9 !px-3 text-sm">Cancel</Link></div>
        </form>
      )}
    </div>
  </>;
}
