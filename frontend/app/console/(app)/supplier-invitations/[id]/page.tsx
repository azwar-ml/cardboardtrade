import Link from "next/link";
import { notFound } from "next/navigation";
import { PageHead, fmtDateTime } from "@/components/console/ui";
import { Breadcrumbs, ErrorState, StatusBadge } from "@/components/console/workspace";
import { Fact, Section } from "@/components/console/supplier-ui";
import { requireUser } from "@/lib/trade/auth";
import { portalGet } from "@/lib/trade/supplier-workspace";

export const metadata = { title: "Invitation history" };

type Detail = {
  invitation: { id: string; vendor_id: number; supplier: string; email: string; provider_id: string | null; created_at: string; expires_at: string; consumed_at: string | null; revoked_at: string | null; raw_status: string; state: string };
  events: { action: string; detail: string; created_at: string; actor_name: string | null }[];
  others: { id: string; created_at: string; state: string }[];
  mode: string;
};

export default async function InvitationDetail({ params }: { params: Promise<{ id: string }> }) {
  await requireUser("admin");
  const { id } = await params;
  if (!/^[a-f0-9]{32}$/.test(id)) notFound();
  const result = await portalGet<Detail>(`/admin/invitations/${id}`);
  if (!result.ok && result.status === 404) notFound();
  const crumbs = <Breadcrumbs items={[{ label: "Supplier Invitations", href: "/console/supplier-invitations" }, { label: id.slice(0, 8) }]} />;
  if (!result.ok) return <>{crumbs}<ErrorState what="This invitation" failure={result} retryHref={`/console/supplier-invitations/${id}`} /></>;
  const { invitation: i, events, others } = result.data;
  return <>
    {crumbs}
    <PageHead title={i.supplier} sub={`Invitation to ${i.email}`}><StatusBadge status={i.state} /></PageHead>
    <div className="grid max-w-4xl gap-4">
      <Section title="Invitation">
        <dl>
          <Fact label="Supplier"><Link className="underline" href={`/console/vendors/${i.vendor_id}`}>{i.supplier}</Link></Fact>
          <Fact label="Recipient">{i.email}</Fact>
          <Fact label="Provider status">{i.raw_status}</Fact>
          <Fact label="Provider reference">{i.provider_id}</Fact>
          <Fact label="Created">{fmtDateTime(i.created_at)}</Fact>
          <Fact label="Expires">{fmtDateTime(i.expires_at)}</Fact>
          <Fact label="Accepted">{i.consumed_at ? fmtDateTime(i.consumed_at) : null}</Fact>
          <Fact label="Revoked">{i.revoked_at ? fmtDateTime(i.revoked_at) : null}</Fact>
        </dl>
      </Section>
      <Section title="Delivery history" note="Queued, submitted, failed and revoked events for this invitation.">
        {events.length === 0 ? <p className="text-sm text-stone">No events recorded.</p> : <ol className="grid gap-3">{events.map((e, n) => (
          <li key={n} className="border-l-2 border-line pl-4 text-sm"><b className="font-medium">{e.action}</b> <span className="text-stone">{e.actor_name ?? "System"} · {fmtDateTime(e.created_at)}</span></li>))}</ol>}
      </Section>
      {others.length > 0 && <Section title="Other invitations for this supplier">
        <ul className="grid gap-1 text-sm">{others.map((o) => <li key={o.id} className="flex gap-2"><Link className="underline" href={`/console/supplier-invitations/${o.id}`}>{fmtDateTime(o.created_at)}</Link><StatusBadge status={o.state} /></li>)}</ul>
      </Section>}
    </div>
  </>;
}
