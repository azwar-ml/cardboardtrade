import Link from "next/link";
import { PageHead, Panel, Td, Th } from "@/components/console/ui";
import { staffDeal } from "@/lib/trade/deal-thread";
import { requireUser } from "@/lib/trade/auth";
import { permits } from "@/lib/trade/roles";

export const metadata = { title: "Buyer conversations" };

export default async function BuyerConversationsPage() {
  const user = await requireUser("buyerConversation");
  const response = await staffDeal("").catch(() => null);
  type Row = { id: string; buyer_company: string; state: string; staff_name: string | null };
  const data = response?.ok ? await response.json() as { items: Row[] } : null;
  return <>
    <PageHead title="Buyer conversations" sub="Reply to buyer requests, share documents and post delivery updates.">
      {permits(user.role, "buyerAccess") && <Link className="btn btn-ink" href="/console/buyer-conversations/access">Invite a buyer</Link>}
    </PageHead>
    {data ? <Panel className="overflow-x-auto">
      {data.items.length ? <table className="w-full text-left">
        <thead><tr><Th>RFQ</Th><Th>Buyer</Th><Th>Status</Th><Th>Assigned staff</Th></tr></thead>
        <tbody>{data.items.map((row) => <tr key={row.id}><Td><Link className="underline" href={`/console/buyer-conversations/${row.id}`}>{row.id}</Link></Td>
          <Td>{row.buyer_company}</Td><Td>{row.state}</Td><Td>{row.staff_name ?? "Unassigned"}</Td></tr>)}</tbody>
      </table> : <p className="p-4">No buyer conversations are available to you yet.</p>}
    </Panel> : <p role="alert">Could not load conversations. Try again.</p>}
  </>;
}
