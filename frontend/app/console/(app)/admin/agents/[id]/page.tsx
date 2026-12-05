import Link from "next/link";
import { notFound } from "next/navigation";
import { requireUser } from "@/lib/trade/auth";
import { agentById } from "@/lib/trade/agents";
import AgentStatusPanel from "@/components/console/AgentStatusPanel";
import SupplierDiscovery from "@/components/console/SupplierDiscovery";
import SupplierQualification from "@/components/console/SupplierQualification";
import SupplierStockMonitor from "@/components/console/SupplierStockMonitor";
import SupplierCatalogIntake from "@/components/console/SupplierCatalogIntake";
import BuyerDiscovery from "@/components/console/BuyerDiscoveryManager";
import BuyerRFQDashboard from "@/components/console/RFQReviewDashboard";
import BuyerIntentDashboard from "@/components/console/BuyerIntentDashboard";
import BuyerMatchDashboard from "@/components/console/BuyerMatchDashboard";
import OperationsDashboard from "@/components/console/OperationsDashboard";
import ExportQuotes from "@/components/console/ExportQuotes";

export default async function AgentDetail({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ tab?: string }> }) {
  const [{ id }, { tab }] = await Promise.all([params, searchParams]);
  if (id === "buyer-discovery" && tab === "Export Quotations") {
    await requireUser("admin");
    return <ExportQuotes />;
  }
  const agent = agentById(id);
  if (!agent) notFound();
  const user = await requireUser(id === "buyer-matching" ? "buyerConversation" : agent.salesCanOpen ? "buyerWork" : "admin");
  const showResearch = user.role === "admin" && process.env.CARDBOARD_PROFILE?.trim().toLowerCase() !== "store";
  const category = agent.group === "Buyer agents" ? "buyer" : agent.group === "Shared operations" ? "operations" : "supplier";
  const back = user.role === "admin" ? <Link className="mb-4 inline-flex min-h-10 items-center text-sm text-stone hover:text-accent focus-visible:outline-2 focus-visible:outline-accent" href={`/console/admin/agents?category=${category}`}>← All agents</Link> : null;
  return <>
    {back}
    {user.role === "admin" && <AgentStatusPanel agent={agent} />}
    {id === "ops-pricing" ? <OperationsDashboard agent="pricing" />
      : id === "ops-compliance" ? <OperationsDashboard agent="compliance" />
      : id === "supplier-discovery" ? <SupplierDiscovery />
      : id === "supplier-qualification" ? <SupplierQualification />
      : id === "supplier-catalog" ? <SupplierCatalogIntake />
      : id === "supplier-stock" ? <SupplierStockMonitor />
      : id === "buyer-discovery" ? <BuyerDiscovery initialTab={tab} />
      : id === "buyer-rfq" ? <BuyerRFQDashboard canEdit={user.role === "admin"} />
      : id === "buyer-intent" ? <BuyerIntentDashboard showResearch={user.role === "admin"} />
      : <BuyerMatchDashboard showResearch={showResearch} />}
  </>;
}
