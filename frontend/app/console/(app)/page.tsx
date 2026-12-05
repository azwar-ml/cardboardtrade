import Link from "next/link";
import { Bot } from "lucide-react";
import { requireUser } from "@/lib/trade/auth";
import { loadDashboard } from "@/lib/trade/dashboard";
import { Breadcrumbs, SummaryStrip } from "@/components/console/workspace";
import { PageHead, fmtDateTime } from "@/components/console/ui";
import KpiGrid from "@/components/console/dashboard/KpiGrid";
import Funnel from "@/components/console/dashboard/Funnel";
import { ActivityFeed, Alerts, EmailActivity, Executions, InventoryOverview, Providers, Quotes, Tasks, Verification } from "@/components/console/dashboard/Sections";

export const metadata = { title: "Overview" };

/*
 * Operations workspace. Every number comes from lib/trade/dashboard.ts, which reads the shared database or an
 * existing backend summary. A read that fails shows an error, never zero. Demo records and controlled test records
 * ([TEST] prefix) are shown apart and labelled, never counted as genuine.
 * Admins see the full workspace; sales users see operational counts only (no review queues, quotations or provider data).
 */
export default async function Overview({ searchParams }: { searchParams: Promise<{ denied?: string }> }) {
  const user = await requireUser();
  const { denied } = await searchParams;
  const admin = user.role === "admin";
  if (user.role === "supplier_manager" || user.role === "finance") {
    const manager = user.role === "supplier_manager";
    return <><PageHead title={manager ? "Supplier review" : "Finance"} />
      {denied && <p role="alert" className="mb-3">Your role does not have access to that page.</p>}
      <Link className="btn btn-ink" href={manager ? "/console/verification" : "/console/verified-inventory"}>{manager ? "Open Verification Center" : "View verified stock costs"}</Link>
      {!manager && <Link className="btn btn-line ml-3" href="/console/inventory">Open inventory export</Link>}
    </>;
  }
  const dash = await loadDashboard(user.role);
  const k = (key: string) => dash.kpis.find((x) => x.key === key);
  const strip = (key: string, label: string) => ({ label, value: k(key)?.value ?? null, href: k(key)?.href });
  const headline = admin
    ? [strip("tasks", "Waiting for an admin"), strip("verified", "Verified suppliers"), strip("lots", "Verified lots"), strip("buyers-qualified", "Qualified buyers"), strip("quotes", "Quotations"), strip("failed-jobs", "Failed agent runs")]
    : [strip("records", "Supplier records"), strip("buyers-qualified", "Qualified buyers"), strip("enquiries", "Enquiries"), strip("match-jobs", "Matching jobs"), strip("sendouts", "Sendouts sent"), strip("demo-lots", "Demo stock lots")];

  return (
    <>
      <Breadcrumbs items={[{ label: "Console" }, { label: "Overview" }]} />
      <PageHead title={`Good day, ${user.name.split(" ")[0]}`} sub={<>Live view of suppliers, stock, buyers and quotations. Every number is read from the shared database or a backend summary when the page loads ({fmtDateTime(dash.generatedAt)}). Demo and [TEST] records are labelled and never counted as genuine.</>}>
        {admin && <Link href="/console/admin/agents" className="btn btn-accent !h-10 !px-4 text-sm"><Bot className="size-4" />Open AI Control Center</Link>}
      </PageHead>
      {denied && <p className="mb-4 rounded-[6px] bg-[#fdf1e7] px-4 py-3 text-sm text-[#9a4a12]">Your role does not have access to that page.</p>}

      <SummaryStrip items={headline} />

      {admin && <div className="mb-6 grid gap-6 lg:grid-cols-2">
        <Alerts alerts={dash.alerts} />
        <Tasks tasks={dash.tasks} />
      </div>}
      {!admin && dash.problems.length > 0 && <div className="mb-6"><Alerts alerts={dash.alerts} /></div>}

      <div className="mb-8"><KpiGrid kpis={dash.kpis} /></div>

      <div className="mb-6 grid gap-6 lg:grid-cols-2">
        {admin && <Funnel id="supplier" title="Supplier onboarding" intro="How far suppliers have got. Each line counts its own kind of record, so read it as a checklist, not a conversion rate." stages={dash.supplierFunnel} />}
        <Funnel id="buyer" title="Buyer acquisition" intro="Genuine records in the Gulf, USA and EU only. Demo buyers are not counted. Read it as a checklist, not a conversion rate." stages={dash.buyerFunnel} />
      </div>

      <div className="mb-6 grid gap-6 lg:grid-cols-2">
        {admin && dash.verification && <Verification v={dash.verification} />}
        <InventoryOverview inv={dash.inventory} admin={admin} />
      </div>

      {admin && dash.executions && <div className="mb-6"><Executions rows={dash.executions} /></div>}

      <div className="mb-6 grid gap-6 lg:grid-cols-2">
        <ActivityFeed items={dash.activity} />
        <div className="grid min-w-0 content-start gap-6">
          {admin && dash.quotes && <Quotes q={dash.quotes} />}
          {admin && dash.email && <EmailActivity email={dash.email} />}
        </div>
      </div>

      {admin && dash.providers && <div className="mb-6"><Providers data={dash.providers} /></div>}
    </>
  );
}
