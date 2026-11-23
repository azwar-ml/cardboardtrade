import { requireUser } from "@/lib/trade/auth";
import { PageHead } from "@/components/console/ui";
import AgentOverview from "@/components/console/AgentOverview";
import Link from "next/link";

export const metadata = { title: "AI Control Center" };

export default async function AgentControlCenter({ searchParams }: { searchParams?: Promise<{ category?: string }> }) {
  await requireUser("admin");
  const params = searchParams ? await searchParams : {};
  return <><PageHead title="AI Control Center" sub="Manage and oversee the intelligent workflows powering Cardboard Package, bringing supplier operations, inventory intelligence and business automation together in one place."><Link className="btn btn-line !h-10" href="/console/admin/email-operations">Email Operations</Link></PageHead><AgentOverview initialCategory={params.category} /></>;
}
