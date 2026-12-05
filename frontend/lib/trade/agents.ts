/*
 * The list of AI agents shown in the AI Control Center.
 * This file holds only fixed facts (name, purpose, where the agent's records live).
 * It holds NO numbers, no "last run" times and no status. Everything that changes comes from the backend
 * (see lib/trade/agent-status.ts). Never add sample metrics here.
 */
export type AgentGroup = "Supplier agents" | "Buyer agents" | "Shared operations";
export type AgentLink = { label: string; href: string };
export type AgentInfo = {
  id: string; name: string; group: AgentGroup; purpose: string;
  /** Path under /api/console/ that serves this agent's summary. */
  route: string;
  /** What this agent is allowed to do, in plain words (a fixed policy, not a status). */
  boundary: string;
  /** Links to the commercial records this agent works on. */
  records: AgentLink[];
  /** Whether sales users may open the dashboard (all others are admin only). */
  salesCanOpen?: boolean;
};

export const AGENTS: AgentInfo[] = [
  { id: "supplier-discovery", name: "Supplier Discovery", group: "Supplier agents", route: "discovery",
    purpose: "Find candidate manufacturers from approved sources.", boundary: "Finds and stages leads only. Nothing is contacted. A person approves every lead.",
    records: [{ label: "Suppliers", href: "/console/vendors" }, { label: "Supplier enquiries", href: "/console/supplier-enquiries" }] },
  { id: "supplier-qualification", name: "Supplier Qualification", group: "Supplier agents", route: "qualification",
    purpose: "Check supplier evidence, certifications and market prices.", boundary: "Writes evidence and a suggestion. A person makes the decision.",
    records: [{ label: "Verification Center", href: "/console/verification" }, { label: "Suppliers", href: "/console/vendors" }] },
  { id: "supplier-catalog", name: "Supplier Catalog Intake", group: "Supplier agents", route: "catalog",
    purpose: "Import, review and publish source-backed supplier catalog offers.", boundary: "Imported rows wait for admin approval before they become products.",
    records: [{ label: "Pending product approvals", href: "/console/verification?kind=product" }, { label: "Verified inventory", href: "/console/verified-inventory" }] },
  { id: "supplier-stock", name: "Supplier Stock Monitor", group: "Supplier agents", route: "stock",
    purpose: "Ask suppliers for stock updates, read replies and review inventory changes.", boundary: "Real email stays off unless an admin switches it on. Replies are reviewed before stock changes.",
    records: [{ label: "Verified inventory", href: "/console/verified-inventory" }, { label: "Email Operations", href: "/console/admin/email-operations" }] },
  { id: "buyer-discovery", name: "Buyer Discovery", group: "Buyer agents", route: "buyer-discovery",
    purpose: "Find possible buyer companies by market and packaging need.", boundary: "Live research needs separate admin authorization. Leads wait for review.",
    records: [{ label: "Buyers", href: "/console/buyers" }] },
  { id: "buyer-intent", name: "Buyer Intent Signals", group: "Buyer agents", route: "buyer-intent", salesCanOpen: true,
    purpose: "Review evidence-backed buying signals and rank opportunities.", boundary: "Internal review only. External AI is off unless separately authorized.",
    records: [{ label: "Buyer enquiries", href: "/console/enquiries" }, { label: "Buyers", href: "/console/buyers" }] },
  { id: "buyer-matching", name: "Buyer Match Assistant", group: "Buyer agents", route: "buyer-matching", salesCanOpen: true,
    purpose: "Compare reviewed buyer needs with verified supplier offers.", boundary: "Internal proposals only. No quotes and no stock reservation.",
    records: [{ label: "Verified inventory", href: "/console/verified-inventory" }, { label: "Buyer enquiries", href: "/console/enquiries" }] },
  { id: "buyer-rfq", name: "Buyer RFQ Triage", group: "Buyer agents", route: "buyer-rfq", salesCanOpen: true,
    purpose: "Read requests for quotes and prepare follow-up drafts.", boundary: "Extraction is reviewed by a person before it is used.",
    records: [{ label: "Buyer enquiries", href: "/console/enquiries" }] },
  { id: "ops-pricing", name: "Pricing & Margin Guard", group: "Shared operations", route: "operations/pricing",
    purpose: "Flag invalid rates, margin drift and quote anomalies.", boundary: "Raises flags only. It never changes a price.",
    records: [{ label: "Pricing & Freight", href: "/console/admin/pricing" }] },
  { id: "ops-compliance", name: "Policy & Data Guard", group: "Shared operations", route: "operations/compliance",
    purpose: "Check privacy, permission and communication rules.", boundary: "Raises findings only. It never sends or blocks on its own.",
    records: [{ label: "Sendout Tracking", href: "/console/sendouts" }] },
];

export const agentById = (id: string) => AGENTS.find((agent) => agent.id === id);
