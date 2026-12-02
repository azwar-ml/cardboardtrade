import "server-only";
/*
 * Data for the console home (/console). Server only, read only.
 *
 * Every number comes from one of two places and nowhere else:
 *   1. a read-only SQL query on the shared database (db() from ./db), or
 *   2. an existing backend summary endpoint (the same ones the AI Control Center uses).
 * Nothing here is invented, estimated or hard coded. If a query or a backend call fails, the value is null and the
 * failure is listed in `problems`, so the page shows an error state instead of a false zero.
 * Eligibility is NOT re-implemented in SQL: verified suppliers, verified lots and matching offers come from the
 * backend (supplier portal summary and buyer-matching summary). The only rule applied here is the buyer market
 * list, through buyerMarket() in ./geography (same list as the backend).
 * Demo records (buyers.is_demo = 1, legacy items with price_source 'demo-model') are counted on their own and are
 * never added to a genuine total.
 */
import { cookies } from "next/headers";
import { db } from "./db";
import { backendBase } from "./backend-proxy";
import { portal } from "./supplier-portal";
import { loadJson } from "./load";
import { buyerMarket } from "./geography";
import { AGENTS } from "./agents";
import { buildStatus, type AgentStatus, type FetchResult, type Platform } from "./agent-status";

export type Role = "admin" | "sales";
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type J = any;
const SESSION_COOKIE = "cp_session";

export type Num = number | null;
export type Kpi = {
  key: string; label: string; value: Num | string; href?: string; sub?: string;
  /** Shown only when the value is 0 or could not be read. */
  why?: string; next?: { label: string; href: string };
  demo?: boolean; adminOnly?: boolean; error?: string; group: string;
};
export type Stage = { label: string; unit: string; value: Num; href?: string; note?: string; source: string };
export type Task = { label: string; count: Num; href?: string; unit: string; source: string };
export type Alert = { tone: "bad" | "warn" | "info"; text: string; href?: string; action?: string };
export type Execution = { agent: string; table: string; what: string; total: Num; last24: Num; last7: Num; failed: Num; last: string | null; href?: string };
export type Activity = { at: string; text: string; href?: string; source: string };
export type ProviderRow = { id: string; name: string; href?: string; status: AgentStatus };
export type Problem = { what: string; detail: string };

export type Dashboard = {
  role: Role; generatedAt: string; problems: Problem[];
  kpis: Kpi[]; supplierFunnel: Stage[]; buyerFunnel: Stage[];
  verification: { total: Num; byKind: Record<string, number> | null; byStatus: Record<string, number> | null; pendingCompany: Num; error?: string } | null;
  inventory: {
    verifiedLots: Num; verifiedPieces: Num; verifiedCbm: Num | string; revalidation: Num; matchingEligible: Num; catalogAwaiting: Num; catalogProducts: Num;
    legacyReported: Num; demoLots: Num; legacyMessage: string | null; matchingMessage: string | null;
    uploads: { id: number; vendor: string; status: string; ok: number; total: number; at: string }[] | null; uploadsTotal: Num;
  };
  quotes: { byStatus: Record<string, number> | null; total: Num; policy: string | null } | null;
  email: { mode: string | null; rows: { label: string; value: Num; href?: string }[] } | null;
  tasks: { items: Task[]; total: Num; unreadable: number };
  executions: Execution[] | null; activity: Activity[]; alerts: Alert[];
  providers: { backend: { reachable: boolean; status: number } | null; rows: ProviderRow[] } | null;
};

/**
 * Controlled QA records in the live database are named with this prefix. Treat them like demo data: never in a genuine
 * total or funnel, shown on their own as "Controlled test records". Reuse this helper wherever genuine totals are built.
 */
export const CONTROLLED_TEST_PREFIX = "[TEST]";
export const isControlledTest = (name: unknown): boolean => typeof name === "string" && name.trimStart().startsWith(CONTROLLED_TEST_PREFIX);
/** SQL twin of isControlledTest for a column (SQLite). Column names are fixed strings in this file, never user input. */
const testSql = (col: string) => `substr(ltrim(coalesce(${col},'')),1,${CONTROLLED_TEST_PREFIX.length})='${CONTROLLED_TEST_PREFIX}'`;

function window24() { return new Date(Date.now() - 24 * 3600 * 1000).toISOString(); }
function window7() { return new Date(Date.now() - 7 * 24 * 3600 * 1000).toISOString(); }

export async function loadDashboard(role: Role): Promise<Dashboard> {
  const admin = role === "admin";
  const problems: Problem[] = [];
  const d = db();
  /** Run one read-only SQL read. On failure record the problem and return null (never a fake zero). */
  const safe = <T,>(what: string, fn: () => T): T | null => {
    try { return fn(); } catch (e) { problems.push({ what, detail: e instanceof Error ? e.message : String(e) }); return null; }
  };
  const one = (what: string, sql: string, ...p: unknown[]): Num => safe(what, () => (d.prepare(sql).get(...p) as { n: number }).n);
  const group = (what: string, sql: string, ...p: unknown[]): Record<string, number> | null =>
    safe(what, () => Object.fromEntries((d.prepare(sql).all(...p) as { k: string | null; n: number }[]).map((r) => [r.k ?? "unknown", r.n])));
  const sum = (g: Record<string, number> | null) => (g ? Object.values(g).reduce((a, b) => a + b, 0) : null);

  // ---- backend summaries (read only). The admin cookie is forwarded; the backend checks it again. ----
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  const get = async <T,>(what: string, service: string, path: string): Promise<T | null> => {
    const r = await loadJson<T>(fetch(`${backendBase(service)}/api/v1/${path}`, { cache: "no-store", headers: token ? { Cookie: `${SESSION_COOKIE}=${encodeURIComponent(token)}` } : {}, signal: AbortSignal.timeout(15000) }));
    if (r.ok) return r.data;
    problems.push({ what, detail: r.detail });
    return null;
  };
  const probe = async (path: string) => {
    try {
      const r = await fetch(`${backendBase("operations")}${path}`, { cache: "no-store", signal: AbortSignal.timeout(6000) });
      let body: unknown = null; try { body = await r.json(); } catch { /* not JSON */ }
      return { reachable: true, status: r.status, body };
    } catch { return { reachable: false, status: 0, body: null }; }
  };

  const [portalRes, verification, matching, matchJobs, rfqSummary, exportSummary, opsPricing, discoverySummary, stockSummary, health, ready] = await Promise.all([
    admin ? loadJson<Record<string, number>>(portal("/admin/summary", undefined, "admin")) : Promise.resolve(null),
    admin ? loadJson<J>(portal("/admin/verification?status=all&q=&page=1", undefined, "admin")) : Promise.resolve(null),
    get<J>("Buyer matching summary", "buyer-matching", "buyer-matching/summary"),
    get<J>("Buyer matching jobs", "buyer-matching", "buyer-matching/jobs"),
    admin ? get<J>("RFQ summary", "buyer-rfq", "buyer-rfq/summary") : Promise.resolve(null),
    admin ? get<J>("Export quotes summary", "export-quotes", "export-quotes/summary") : Promise.resolve(null),
    admin ? get<J>("Pricing guard summary", "operations", "operations/pricing/summary") : Promise.resolve(null),
    admin ? get<J>("Supplier discovery summary", "discovery", "discovery/summary") : Promise.resolve(null),
    admin ? get<J>("Stock monitor summary", "stock", "stock/summary") : Promise.resolve(null),
    admin ? probe("/health") : Promise.resolve(null),
    admin ? probe("/readyz") : Promise.resolve(null),
  ]);
  if (portalRes && !portalRes.ok) problems.push({ what: "Supplier portal summary", detail: portalRes.detail });
  if (verification && !verification.ok) problems.push({ what: "Verification queue summary", detail: verification.detail });
  const ps: Record<string, number> | null = portalRes?.ok ? portalRes.data : null;
  const vq: J = verification?.ok ? verification.data : null;
  const num = (v: unknown): Num => (typeof v === "number" && Number.isFinite(v) ? v : null);

  // ---- SQL: suppliers ----
  const vendorStatus = group("Supplier records", `SELECT status k, count(*) n FROM vendors WHERE NOT ${testSql("name")} GROUP BY status`);
  const vendorsTotal = sum(vendorStatus);
  const leadStatus = group("Discovered suppliers", `SELECT status k, count(*) n FROM discovery_leads WHERE NOT ${testSql("company")} GROUP BY status`);
  const leadsTotal = sum(leadStatus);
  // The latest completed verification check per supplier lead, grouped by what the admin did with it.
  const aiChecked = group("AI-checked suppliers", `SELECT q.review_status k, count(*) n FROM qualification_jobs q
    WHERE q.kind='verification' AND q.status='Completed' AND q.lead_id IS NOT NULL
      AND q.lead_id NOT IN (SELECT id FROM discovery_leads WHERE ${testSql("company")})
      AND q.id=(SELECT max(id) FROM qualification_jobs WHERE lead_id=q.lead_id AND kind='verification' AND status='Completed') GROUP BY q.review_status`);
  const aiTotal = sum(aiChecked);
  const aiPending = aiChecked ? (aiChecked["Pending Admin Review"] ?? 0) : null;
  const adminReviewed = aiChecked ? (aiTotal ?? 0) - (aiPending ?? 0) : null;
  const supplierApps = admin ? one("Supplier enquiries", `SELECT count(*) n FROM supplier_applications WHERE NOT ${testSql("company")}`) : null;

  // ---- SQL: buyers (market rule applied with buyerMarket) ----
  const buyerLeads = safe("Discovered buyers", () => d.prepare(`SELECT country, status FROM buyer_discovery_leads WHERE NOT ${testSql("company")}`).all() as { country: string; status: string }[]);
  const buyerLeadsInTarget = buyerLeads ? buyerLeads.filter((r) => buyerMarket(r.country).allowed).length : null;
  const buyerLeadsPending = buyerLeads ? buyerLeads.filter((r) => r.status === "Pending Review").length : null;
  const buyers = safe("Buyers", () => d.prepare(`SELECT country, status, is_demo FROM buyers WHERE NOT ${testSql("name")}`).all() as { country: string; status: string; is_demo: number }[]);
  const genuineBuyers = buyers ? buyers.filter((b) => !b.is_demo) : null;
  const demoBuyers = buyers ? buyers.length - (genuineBuyers?.length ?? 0) : null;
  const qualifiedBuyers = genuineBuyers ? genuineBuyers.filter((b) => b.status !== "blocked" && buyerMarket(b.country).allowed).length : null;
  const enquiries = safe("Enquiries", () => d.prepare(`SELECT country FROM enquiries WHERE NOT ${testSql("company")}`).all() as { country: string }[]);
  const enquiriesInTarget = enquiries ? enquiries.filter((e) => buyerMarket(e.country).allowed).length : null;
  const rfqRows = safe("RFQs", () => d.prepare(`SELECT country, status FROM buyer_rfqs WHERE NOT ${testSql("buyer_company")}`).all() as { country: string; status: string }[]);
  const rfqInTarget = rfqRows ? rfqRows.filter((e) => buyerMarket(e.country).allowed).length : null;
  const matchJobsByStatus = group("Matching jobs", "SELECT status k, count(*) n FROM buyer_match_jobs GROUP BY status");
  const matchJobsTotal = sum(matchJobsByStatus);
  const sourcing = group("Alternative sourcing requests", "SELECT status k, count(*) n FROM buyer_sourcing_requests GROUP BY status");
  const sourcingTotal = sum(sourcing);
  const sourcingOpen = sourcing ? Object.entries(sourcing).filter(([k]) => !/closed|cancel|resolved|complete/i.test(k)).reduce((a, [, n]) => a + n, 0) : null;

  // ---- SQL: controlled test records (prefix [TEST]); kept out of every genuine figure above ----
  const testCount = (what: string, table: string, col: string): Num => one(what, `SELECT count(*) n FROM ${table} WHERE ${testSql(col)}`);
  const testParts = [
    { label: "suppliers", n: testCount("Test suppliers", "vendors", "name"), href: "/console/vendors?q=%5BTEST%5D" },
    { label: "supplier leads", n: testCount("Test supplier leads", "discovery_leads", "company"), href: "/console/admin/agents/supplier-discovery" },
    { label: "buyer leads", n: testCount("Test buyer leads", "buyer_discovery_leads", "company"), href: "/console/admin/agents/buyer-discovery" },
    { label: "buyers", n: testCount("Test buyers", "buyers", "name"), href: "/console/buyers?q=%5BTEST%5D" },
    ...(admin ? [{ label: "supplier enquiries", n: testCount("Test supplier enquiries", "supplier_applications", "company"), href: "/console/supplier-enquiries" }] : []),
  ];
  const testTotal = testParts.some((x) => x.n == null) ? null : testParts.reduce((a, x) => a + (x.n ?? 0), 0);

  // ---- SQL: quotations (sales records) ----
  const quoteStatus = admin ? group("Quotations", "SELECT status k, count(*) n FROM export_records WHERE kind='sales' GROUP BY status") : null;
  const quotesTotal = sum(quoteStatus);
  const quotesApproved = quoteStatus ? (quoteStatus["Approved"] ?? 0) : null;
  const exportPending = admin ? one("Export records awaiting review", "SELECT count(*) n FROM export_records WHERE status='Pending review'") : null;

  // ---- SQL: inventory (legacy and demo, kept apart from verified) ----
  const demoLots = one("Demo stock lots", "SELECT count(*) n FROM items WHERE price_source='demo-model'");
  const legacyReported = one("Reported stock lots", "SELECT count(*) n FROM items WHERE status='online' AND price_source!='demo-model'");
  const uploads = safe("Latest uploads", () => (d.prepare("SELECT u.id, u.status, u.rows_ok, u.rows_total, u.created_at, v.name FROM uploads u JOIN vendors v ON v.id=u.vendor_id ORDER BY u.id DESC LIMIT 5").all() as { id: number; status: string; rows_ok: number; rows_total: number; created_at: string; name: string }[])
    .map((u) => ({ id: u.id, vendor: u.name, status: u.status, ok: u.rows_ok, total: u.rows_total, at: u.created_at })));
  const uploadsTotal = one("Uploads", "SELECT count(*) n FROM uploads");
  const catalogProducts = admin ? one("Catalog products", "SELECT count(*) n FROM catalog_products") : null;
  const catalogAwaiting = admin ? one("Catalog rows awaiting review", "SELECT count(*) n FROM catalog_rows WHERE status='Needs Review'") : null;

  // ---- SQL: pending admin items (each queue is counted in its own unit) ----
  const pendingProposals = admin ? one("Stock changes awaiting review", "SELECT count(*) n FROM stock_proposals WHERE status='Pending'") : null;
  const pendingEmail = admin ? one("Email drafts awaiting approval", "SELECT count(*) n FROM email_approvals WHERE status='Pending Approval'") : null;
  const pendingMatchReviews = num(matching?.pending_reviews);
  const pendingRfqReview = num(rfqSummary?.counts?.awaiting_review);

  // ---- SQL: email activity ----
  const stockMsgs = admin ? group("Supplier email", "SELECT direction||' / '||status k, count(*) n FROM stock_messages GROUP BY direction, status") : null;
  const draftStatus = admin ? group("Email drafts", "SELECT status k, count(*) n FROM email_drafts GROUP BY status") : null;
  const approvalStatus = admin ? group("Email approvals", "SELECT status k, count(*) n FROM email_approvals GROUP BY status") : null;
  const sendoutMsgs = group("Sendout messages", "SELECT status k, count(*) n FROM sendout_messages GROUP BY status");
  const sentSendouts = one("Sendouts sent", "SELECT count(*) n FROM sendouts WHERE status='sent'");
  const attempts = admin ? one("Email send attempts", "SELECT count(*) n FROM email_send_attempts") : null;

  // ---- SQL: agent executions (24h / 7d) ----
  const c24 = window24(), c7 = window7();
  const exec = (agentId: string, table: string, what: string, hasStatus = true, tsCol = "created_at", lastCol = "created_at"): Execution => {
    const a = AGENTS.find((x) => x.id === agentId);
    const r = safe(`Agent runs: ${table}`, () => d.prepare(`SELECT count(*) total,
        coalesce(sum(${tsCol} >= ?),0) last24, coalesce(sum(${tsCol} >= ?),0) last7,
        ${hasStatus ? "coalesce(sum(status LIKE '%ail%'),0)" : "0"} failed, max(${lastCol}) last FROM ${table}`).get(c24, c7) as { total: number; last24: number; last7: number; failed: number; last: string | null });
    return { agent: a?.name ?? agentId, table, what, total: r?.total ?? null, last24: r?.last24 ?? null, last7: r?.last7 ?? null, failed: r?.failed ?? null, last: r?.last ?? null, href: admin ? `/console/admin/agents/${agentId}` : undefined };
  };
  const executions: Execution[] | null = admin ? [
    exec("supplier-discovery", "discovery_jobs", "research runs"),
    exec("supplier-qualification", "qualification_jobs", "supplier checks"),
    exec("supplier-catalog", "catalog_jobs", "catalog imports"),
    exec("supplier-stock", "stock_jobs", "reply-reading jobs"),
    exec("buyer-discovery", "buyer_discovery_jobs", "research runs"),
    exec("buyer-intent", "buyer_intent_jobs", "analysis jobs"),
    exec("buyer-rfq", "buyer_rfq_extractions", "RFQ readings", true),
    exec("buyer-matching", "buyer_match_jobs", "matching jobs"),
    exec("ops-pricing", "ops_evaluations", "evaluations", false),
  ] : null;
  const failedJobsTotal = executions ? executions.reduce((a, e) => a + (e.failed ?? 0), 0) : null;

  // ---- SQL: recent activity from real audit and job tables (newest first) ----
  const activity: Activity[] = [];
  const feed = (source: string, sql: string, map: (r: J) => { at: string | null; text: string; href?: string }, adminOnly = true) => {
    if (adminOnly && !admin) return;
    const rows = safe(`Recent activity: ${source}`, () => d.prepare(sql).all() as J[]);
    for (const r of rows ?? []) { const m = map(r); if (m.at) activity.push({ at: m.at, text: m.text, href: admin ? m.href : undefined, source }); }
  };
  const A = (id: string) => `/console/admin/agents/${id}`;
  feed("Supplier Discovery", "SELECT id, status, found, duplicates, coalesce(finished_at, created_at) at FROM discovery_jobs ORDER BY id DESC LIMIT 5", (r) => ({ at: r.at, text: `Supplier research run ${r.id}: ${r.status}, ${r.found} new, ${r.duplicates} duplicates`, href: A("supplier-discovery") }));
  feed("Supplier Qualification", "SELECT j.id, j.status, j.review_status, coalesce(j.finished_at, j.created_at) at, l.company FROM qualification_jobs j LEFT JOIN discovery_leads l ON l.id=j.lead_id ORDER BY j.id DESC LIMIT 5", (r) => ({ at: r.at, text: `Supplier check ${r.company ? `for ${r.company}` : `(run ${r.id})`}: ${r.status}, ${String(r.review_status).toLowerCase()}`, href: A("supplier-qualification") }));
  feed("Catalog Intake", "SELECT id, name, status, updated_at at FROM catalog_jobs ORDER BY updated_at DESC LIMIT 3", (r) => ({ at: r.at, text: `Catalog import "${r.name}": ${r.status}`, href: A("supplier-catalog") }));
  feed("Stock Monitor", "SELECT action, detail, created_at at FROM stock_audit ORDER BY id DESC LIMIT 4", (r) => ({ at: r.at, text: r.action, href: A("supplier-stock") }));
  feed("Buyer Discovery", "SELECT id, status, found, failed, coalesce(finished_at, created_at) at FROM buyer_discovery_jobs ORDER BY id DESC LIMIT 3", (r) => ({ at: r.at, text: `Buyer research run ${r.id}: ${r.status}, ${r.found} found`, href: A("buyer-discovery") }));
  feed("Buyer Matching", "SELECT id, status, coalesce(finished_at, created_at) at FROM buyer_match_jobs ORDER BY id DESC LIMIT 3", (r) => ({ at: r.at, text: `Matching job ${r.id}: ${r.status}`, href: A("buyer-matching") }));
  feed("Buyer RFQ", "SELECT rfq_id, event_type, created_at at FROM buyer_rfq_events ORDER BY id DESC LIMIT 4", (r) => ({ at: r.at, text: `RFQ ${r.rfq_id}: ${String(r.event_type).replace(/^rfq\./, "").replace(/_/g, " ")}`, href: A("buyer-rfq") }));
  feed("Pricing guard", "SELECT agent, action, created_at at FROM ops_audit ORDER BY id DESC LIMIT 3", (r) => ({ at: r.at, text: `${r.agent}: ${r.action}`, href: "/console/admin/pricing" }));
  feed("Supplier portal", "SELECT action, vendor_id, created_at at FROM supplier_portal_audit ORDER BY id DESC LIMIT 4", (r) => ({ at: r.at, text: `Supplier portal: ${r.action}`, href: r.vendor_id ? `/console/vendors/${r.vendor_id}` : "/console/verification" }));
  feed("Quotations", "SELECT record_id, action, created_at at FROM export_audit ORDER BY id DESC LIMIT 4", (r) => ({ at: r.at, text: `Export record ${r.record_id}: ${r.action}`, href: "/console/admin/agents/buyer-discovery?tab=Export%20Quotations" }));
  feed("Email approvals", "SELECT approval_id, action, created_at at FROM email_approval_audit ORDER BY id DESC LIMIT 3", (r) => ({ at: r.at, text: `Email approval ${r.approval_id}: ${r.action}`, href: "/console/admin/email-operations" }));
  feed("Enquiries", "SELECT id, company, country, received_at at FROM enquiries ORDER BY received_at DESC LIMIT 3", (r) => ({ at: r.at, text: `Website enquiry from ${r.company} (${r.country})`, href: `/console/enquiries/${r.id}` }), false);
  feed("Uploads", "SELECT u.id, u.status, u.created_at at, v.name FROM uploads u JOIN vendors v ON v.id=u.vendor_id ORDER BY u.id DESC LIMIT 3", (r) => ({ at: r.at, text: `Stock upload from ${r.name}: ${r.status}`, href: `/console/uploads/${r.id}` }), false);
  feed("Sendouts", "SELECT id, name, sent_at at FROM sendouts WHERE status='sent' ORDER BY sent_at DESC LIMIT 2", (r) => ({ at: r.at, text: `Sendout ${r.name ?? r.id} sent`, href: "/console/sendouts" }), false);
  const normalizeAt = (s: string) => (s.includes("T") ? s : s.replace(" ", "T") + "Z");
  activity.sort((a, b) => normalizeAt(b.at).localeCompare(normalizeAt(a.at)));
  const recent = activity.slice(0, 14);

  // ---- provider health (admin): same inputs as the AI Control Center ----
  let providers: Dashboard["providers"] = null;
  if (admin) {
    const platform: Platform = health && ready ? { health, ready } : null;
    const rows = await Promise.all(AGENTS.map(async (agent): Promise<ProviderRow> => {
      let result: FetchResult;
      try {
        const r = await fetch(`${backendBase(agent.route.split("/")[0])}/api/v1/${agent.route}/summary`, { cache: "no-store", headers: token ? { Cookie: `${SESSION_COOKIE}=${encodeURIComponent(token)}` } : {}, signal: AbortSignal.timeout(15000) });
        let body: J = null; try { body = await r.json(); } catch { /* not JSON */ }
        result = r.ok ? { ok: true, status: r.status, data: body, jobs: agent.id === "buyer-matching" ? matchJobs : null } : { ok: false, status: r.status, detail: typeof body?.detail === "string" ? body.detail : undefined };
      } catch { result = { ok: false, status: 0, detail: "The website could not reach the backend." }; }
      return { id: agent.id, name: agent.name, href: `/console/admin/agents/${agent.id}`, status: buildStatus(agent, result, platform) };
    }));
    providers = { backend: health ? { reachable: health.reachable, status: health.status } : null, rows };
  }

  // ---- numbers needed for next actions and alerts ----
  const prospects = vendorStatus ? (vendorStatus["prospect"] ?? 0) : null;
  const activeVendors = vendorStatus ? (vendorStatus["active"] ?? 0) : null;
  const provNum = (key: string): Num => (ps ? num(ps[key]) : null);
  const eligibleOffers = num(matching?.inventory?.eligible);

  // ---- KPI cards ----
  const kpis: Kpi[] = [];
  const add = (k: Kpi) => { if (k.adminOnly && !admin) return; kpis.push(k); };
  const L = (path: string, adminOnly = true) => (admin || !adminOnly ? path : undefined);

  add({ group: "Suppliers", key: "discovered", label: "Discovered suppliers", value: leadsTotal, href: L("/console/admin/agents/supplier-discovery"), sub: leadStatus ? Object.entries(leadStatus).map(([k, n]) => `${n} ${k.toLowerCase()}`).join(", ") : undefined, adminOnly: true,
    why: "The discovery agent has not saved any supplier leads yet.", next: { label: "Open Supplier Discovery", href: "/console/admin/agents/supplier-discovery" } });
  add({ group: "Suppliers", key: "records", label: "Supplier records", value: vendorsTotal, href: "/console/vendors", sub: vendorStatus ? Object.entries(vendorStatus).map(([k, n]) => `${n} ${k}`).join(", ") : undefined,
    why: "No supplier has been added or approved from a lead yet.", next: { label: "Open suppliers", href: "/console/vendors" } });
  add({ group: "Suppliers", key: "supplier-enquiries", label: "Supplier enquiries", value: supplierApps, href: "/console/supplier-enquiries", adminOnly: true,
    why: "No supplier has applied through the website form.", next: { label: "Open supplier enquiries", href: "/console/supplier-enquiries" } });
  add({ group: "Suppliers", key: "ai-checked", label: "AI-checked suppliers", value: aiTotal, href: L("/console/admin/agents/supplier-qualification"), adminOnly: true,
    sub: aiChecked ? `${aiPending} waiting for admin review, ${adminReviewed} admin-reviewed` : undefined,
    why: "No supplier has been through an AI evidence check.", next: { label: "Open Supplier Qualification", href: "/console/admin/agents/supplier-qualification" } });
  add({ group: "Suppliers", key: "verified", label: "Verified suppliers", value: provNum("verified_suppliers"), href: "/console/verification?kind=company&status=approved", adminOnly: true,
    sub: activeVendors != null ? `${activeVendors} active supplier records` : undefined,
    why: `${prospects ?? "Some"} supplier records are still "prospect". A supplier counts as verified only after an admin approves its company details and documents.`, next: { label: "Open Verification Center", href: "/console/verification" } });
  add({ group: "Suppliers", key: "registered", label: "Registered supplier accounts", value: provNum("registered"), href: "/console/vendors", adminOnly: true,
    why: "Nobody has accepted an invitation and verified an email address in the supplier portal.", next: { label: "Send an invitation", href: "/console/supplier-invitations/new" } });
  add({ group: "Suppliers", key: "pending-reviews", label: "Pending verification reviews", value: provNum("pending_approvals"), href: "/console/verification?status=pending", adminOnly: true,
    sub: provNum("pending_company") != null ? `${provNum("pending_company")} company reviews` : undefined,
    why: "Suppliers have not submitted anything for review yet. Reviews appear after a supplier registers and sends company, document or product details.", next: { label: "Open invitations", href: "/console/supplier-invitations" } });
  add({ group: "Suppliers", key: "inv-sent", label: "Invitations sent", value: provNum("invitations_sent"), href: "/console/supplier-invitations", adminOnly: true,
    why: "No invitation has been sent. Invitations are sent by an admin from the supplier page.", next: { label: "Invite a supplier", href: "/console/supplier-invitations/new" } });
  add({ group: "Suppliers", key: "inv-accepted", label: "Invitations accepted", value: provNum("invitations_accepted"), href: "/console/supplier-invitations", adminOnly: true,
    sub: provNum("invitations_sent") != null ? `of ${provNum("invitations_sent")} sent` : undefined,
    why: provNum("invitations_sent") === 0 ? "No invitation has been sent, so none can be accepted." : "Invitations are out, but no supplier has used the link yet.", next: { label: "Open invitations", href: "/console/supplier-invitations" } });
  add({ group: "Inventory", key: "products", label: "Approved products", value: provNum("approved_products"), href: "/console/verification?kind=product&status=approved", adminOnly: true,
    sub: catalogAwaiting != null ? `${catalogAwaiting} catalog rows waiting for review` : undefined,
    why: catalogAwaiting ? `${catalogAwaiting} imported catalog rows are waiting for review. Nothing becomes a product until an admin approves it.` : "No catalog has been imported or approved yet.", next: { label: catalogAwaiting ? "Review catalog rows" : "Import a catalog", href: "/console/admin/agents/supplier-catalog" } });
  add({ group: "Inventory", key: "lots", label: "Verified lots", value: provNum("available_lots"), href: "/console/verified-inventory", adminOnly: true,
    why: "A lot is verified only when its supplier and product are approved and its stock confirmation is fresh. None meets that yet.", next: { label: "Open verified inventory", href: "/console/verified-inventory" } });
  add({ group: "Inventory", key: "pieces", label: "Available pieces", value: provNum("available_pieces"), href: "/console/verified-inventory", adminOnly: true,
    why: "No verified lots, so no verified pieces.", next: { label: "Open verified inventory", href: "/console/verified-inventory" } });
  add({ group: "Inventory", key: "cbm", label: "Verified volume (CBM)", value: provNum("available_lots") === 0 ? 0 : provNum("dimensional_cbm"), href: "/console/verified-inventory", adminOnly: true,
    sub: provNum("available_lots") === 0 ? "Calculated from approved product sizes" : "From approved product dimensions only",
    why: "No verified lots, so there is no volume to calculate. Volume appears once approved products with sizes are in stock.", next: { label: "Open verified inventory", href: "/console/verified-inventory" } });
  add({ group: "Inventory", key: "revalidation", label: "Stock needing revalidation", value: provNum("stock_revalidation"), href: "/console/verified-inventory", adminOnly: true,
    why: "No approved stock has gone stale. Stock becomes stale when its confirmation is too old.", next: { label: "Open stock monitor", href: "/console/admin/agents/supplier-stock" } });
  add({ group: "Inventory", key: "demo-lots", label: "Demo stock lots", value: demoLots, demo: true, href: "/console/inventory", sub: "Generated model data. Never counted as verified.",
    why: "No demo lots remain.", next: { label: "Open stock", href: "/console/inventory" } });
  add({ group: "Buyers", key: "buyer-leads", label: "Discovered international buyers", value: buyerLeads ? buyerLeads.length : null, href: L("/console/admin/agents/buyer-discovery"), adminOnly: true,
    sub: buyerLeads ? `${buyerLeadsInTarget} in target markets, ${buyerLeadsPending} waiting for review` : undefined,
    why: "No buyer leads have been found yet.", next: { label: "Open Buyer Discovery", href: "/console/admin/agents/buyer-discovery" } });
  add({ group: "Buyers", key: "buyers-qualified", label: "Qualified buyers", value: qualifiedBuyers, href: "/console/buyers?elig=eligible",
    sub: genuineBuyers ? `${genuineBuyers.length} genuine buyer records` : undefined,
    why: genuineBuyers && genuineBuyers.length === 0 ? "Every buyer on file is demo data. A genuine buyer needs to be added or approved from a buyer lead, and must be in the Gulf, USA or EU." : "No genuine buyer is both active and in the Gulf, USA or EU.", next: { label: "Open buyers", href: "/console/buyers" } });
  add({ group: "Buyers", key: "demo-buyers", label: "Demo buyers", value: demoBuyers, demo: true, href: "/console/buyers?elig=demo", sub: "Sample data, kept out of every genuine total",
    why: "No demo buyers remain.", next: { label: "Open buyers", href: "/console/buyers" } });
  add({ group: "Buyers", key: "enquiries", label: "Enquiries", value: enquiries ? enquiries.length : null, href: "/console/enquiries", sub: enquiries ? `${enquiriesInTarget} from target markets` : undefined,
    why: "No website enquiry has been received.", next: { label: "Open enquiries", href: "/console/enquiries" } });
  add({ group: "Buyers", key: "rfqs", label: "RFQs", value: rfqRows ? rfqRows.length : null, href: L("/console/admin/agents/buyer-rfq"), adminOnly: true,
    sub: rfqRows ? `${rfqInTarget} from target markets` : undefined,
    why: "No request for a quote has been received.", next: { label: "Open RFQ Triage", href: "/console/admin/agents/buyer-rfq" } });
  add({ group: "Buyers", key: "match-jobs", label: "Matching jobs", value: matchJobsTotal, href: "/console/admin/agents/buyer-matching",
    sub: eligibleOffers != null ? `${num(matching?.eligible_matches) ?? 0} eligible matches` : undefined,
    why: eligibleOffers === 0 ? "Matching needs verified supplier offers and an approved buyer requirement. There are no verified offers yet, so no job has been run." : "No matching job has been run.", next: { label: "Open Buyer Matching", href: "/console/admin/agents/buyer-matching" } });
  add({ group: "Buyers", key: "sourcing", label: "Alternative sourcing requests", value: sourcingTotal, href: "/console/admin/agents/buyer-matching",
    sub: sourcing ? `${sourcingOpen} open` : undefined,
    why: "A sourcing request is created when a buyer need cannot be met from verified stock. No matching job has found such a gap.", next: { label: "Open Buyer Matching", href: "/console/admin/agents/buyer-matching" } });
  add({ group: "Quotes and operations", key: "quotes", label: "Quotations", value: quotesTotal, href: "/console/admin/agents/buyer-discovery?tab=Export%20Quotations", adminOnly: true,
    sub: quoteStatus && quotesTotal ? Object.entries(quoteStatus).map(([k, n]) => `${n} ${k.toLowerCase()}`).join(", ") : undefined,
    why: "No sales quotation has been prepared. A quotation needs verified stock, an approved freight rate and a reviewed buyer.", next: { label: "Open Export Quotations", href: "/console/admin/agents/buyer-discovery?tab=Export%20Quotations" } });
  add({ group: "Quotes and operations", key: "tasks", label: "Pending admin approvals", value: null, href: "#tasks", adminOnly: true }); // filled below
  add({ group: "Quotes and operations", key: "failed-jobs", label: "Failed agent runs", value: failedJobsTotal, href: "#executions", adminOnly: true,
    sub: "All time, from the job tables", why: "No agent run has failed.", next: { label: "Open AI Control Center", href: "/console/admin/agents" } });
  add({ group: "Quotes and operations", key: "test-records", label: "Controlled test records", value: testTotal, demo: true, href: testParts[0].href,
    sub: testParts.filter((x) => x.n).map((x) => `${x.n} ${x.label}`).join(", ") || "Records named [TEST]. Kept out of every genuine total.",
    why: "No record is named [TEST].", next: { label: "Open suppliers", href: "/console/vendors" } });
  add({ group: "Quotes and operations", key: "sendouts", label: "Sendouts sent", value: sentSendouts, href: "/console/sendouts",
    why: "No sendout has been sent. Sendouts use legacy stock lists.", next: { label: "Open sendouts", href: "/console/sendouts/new" } });

  // ---- pending admin approvals ----
  const tasks: Task[] = [];
  if (admin) {
    const t = (label: string, count: Num, href: string, unit: string, source: string) => tasks.push({ label, count, href, unit, source });
    t("Supplier leads waiting for review", leadStatus ? (leadStatus["Pending Review"] ?? 0) : null, "/console/admin/agents/supplier-discovery", "leads", "discovery_leads");
    t("Supplier checks waiting for an admin decision", aiPending, "/console/admin/agents/supplier-qualification", "suppliers", "qualification_jobs");
    t("Company and document reviews", provNum("pending_approvals"), "/console/verification?status=pending", "reviews", "supplier portal summary");
    t("Imported catalog rows waiting for review", catalogAwaiting, "/console/admin/agents/supplier-catalog", "rows", "catalog_rows");
    t("Stock changes waiting for review", pendingProposals, "/console/admin/agents/supplier-stock", "changes", "stock_proposals");
    t("Email drafts waiting for approval", pendingEmail, "/console/admin/email-operations", "drafts", "email_approvals");
    t("Buyer leads waiting for review", buyerLeadsPending, "/console/admin/agents/buyer-discovery", "leads", "buyer_discovery_leads");
    t("RFQs waiting for review", pendingRfqReview, "/console/admin/agents/buyer-rfq", "RFQs", "buyer-rfq summary");
    t("Matching results waiting for review", pendingMatchReviews, "/console/admin/agents/buyer-matching", "results", "buyer-matching summary");
    t("Export records waiting for review", exportPending, "/console/admin/agents/buyer-discovery?tab=Export%20Quotations", "records", "export_records");
  }
  const unreadable = tasks.filter((x) => x.count == null).length;
  const tasksTotal = admin ? tasks.reduce((a, x) => a + (x.count ?? 0), 0) : null;
  const taskKpi = kpis.find((k) => k.key === "tasks");
  if (taskKpi) {
    taskKpi.value = unreadable ? null : tasksTotal;
    taskKpi.error = unreadable ? `${unreadable} queue${unreadable > 1 ? "s" : ""} could not be read` : undefined;
    taskKpi.sub = tasksTotal ? "Across the queues listed below" : undefined;
    taskKpi.why = "Every review queue is empty.";
    taskKpi.next = { label: "Open Verification Center", href: "/console/verification" };
  }

  // ---- quotes and email blocks ----
  const policy = exportSummary?.profit_policy;
  const quotes = admin ? { byStatus: quoteStatus, total: quotesTotal, policy: policy ? `${policy.method_in_use?.replace(/_/g, " ") ?? policy.method} margin, band ${policy.band_in_use?.[0] ?? policy.band_min}% to ${policy.band_in_use?.[1] ?? policy.band_max}%` : null } : null;
  const stockCounts: J = stockSummary?.counts ?? null;
  const email = admin ? {
    mode: typeof stockSummary?.email?.mode === "string" ? stockSummary.email.mode : null,
    rows: [
      { label: "Supplier emails sent (outbox)", value: stockMsgs ? Object.entries(stockMsgs).filter(([k]) => k.startsWith("outgoing")).reduce((a, [, n]) => a + n, 0) : null, href: "/console/admin/agents/supplier-stock" },
      { label: "Supplier emails received", value: stockMsgs ? Object.entries(stockMsgs).filter(([k]) => k.startsWith("incoming")).reduce((a, [, n]) => a + n, 0) : null, href: "/console/admin/agents/supplier-stock" },
      { label: "Received emails held in quarantine", value: num(stockCounts?.quarantined), href: "/console/admin/agents/supplier-stock" },
      { label: "Drafts", value: draftStatus ? sum(draftStatus) : null, href: "/console/admin/email-operations" },
      { label: "Drafts approved for sending", value: approvalStatus ? (approvalStatus["Approved"] ?? 0) : null, href: "/console/admin/email-operations" },
      { label: "Send attempts to the email provider", value: attempts, href: "/console/admin/email-operations" },
      { label: "Buyer sendout messages", value: sendoutMsgs ? sum(sendoutMsgs) : null, href: "/console/sendouts" },
    ],
  } : null;

  // ---- alerts ----
  const alerts: Alert[] = [];
  if (admin) {
    const band = policy?.band_in_use ?? (policy ? [policy.band_min, policy.band_max] : null);
    const lo = band ? Number(band[0]) : NaN, hi = band ? Number(band[1]) : NaN;
    const opsMin = opsPricing?.policy?.payload?.minimum_margin;
    if (Number.isFinite(lo) && Number.isFinite(hi)) {
      if (opsMin != null && Number.isFinite(Number(opsMin)) && (Number(opsMin) < lo || Number(opsMin) > hi)) alerts.push({ tone: "bad", text: `The Pricing guard's saved minimum margin is ${opsMin}%. The owner's approved band is ${lo}% to ${hi}%.`, href: "/console/admin/pricing", action: "Review the pricing policy" });
      const settingMargin = safe("Margin setting", () => (d.prepare("SELECT value FROM settings WHERE key='margin_pct'").get() as { value: string } | undefined)?.value);
      if (settingMargin != null && Number.isFinite(Number(settingMargin)) && (Number(settingMargin) < lo || Number(settingMargin) > hi)) alerts.push({ tone: "bad", text: `The margin setting is ${settingMargin}%, outside the owner's ${lo}% to ${hi}% band.`, href: "/console/admin/pricing", action: "Fix the margin setting" });
    }
    if (policy?.settings_conflict) alerts.push({ tone: "warn", text: "The saved margin settings disagree with the owner's decision.", href: "/console/admin/pricing", action: "Open pricing settings" });
    if (providers) {
      const off = providers.rows.filter((r) => ["warn", "bad"].includes(r.status.setup.tone) && r.status.connection.tone === "good");
      if (off.length) alerts.push({ tone: "warn", text: `${off.length} of ${providers.rows.length} agents report a provider or setup limit: ${off.slice(0, 4).map((r) => `${r.name} (${r.status.setup.label.toLowerCase()})`).join(", ")}${off.length > 4 ? " and more" : ""}.`, href: "/console/admin/agents", action: "Open AI Control Center" });
      const down = providers.rows.filter((r) => r.status.connection.tone !== "good");
      if (down.length) alerts.push({ tone: "bad", text: `${down.length} agent summaries could not be read: ${down.map((r) => r.name).join(", ")}.`, href: "/console/admin/agents", action: "Open AI Control Center" });
    }
    for (const e of executions ?? []) if ((e.failed ?? 0) > 0) alerts.push({ tone: "warn", text: `${e.agent}: ${e.failed} failed ${e.what} on record.`, href: e.href, action: "Open the run history" });
    if ((provNum("stock_revalidation") ?? 0) > 0) alerts.push({ tone: "warn", text: `${provNum("stock_revalidation")} approved stock lots need a fresh confirmation.`, href: "/console/verified-inventory", action: "Ask the supplier for stock" });
    if ((num(stockCounts?.stale) ?? 0) > 0) alerts.push({ tone: "warn", text: `${stockCounts.stale} monitored stock records are stale.`, href: "/console/admin/agents/supplier-stock", action: "Open stock monitor" });
    if ((num(stockCounts?.overdue) ?? 0) > 0) alerts.push({ tone: "warn", text: `${stockCounts.overdue} supplier stock requests are overdue for a reply.`, href: "/console/admin/agents/supplier-stock", action: "Open stock monitor" });
    if ((num(stockCounts?.quarantined) ?? 0) > 0) alerts.push({ tone: "warn", text: `${stockCounts.quarantined} received email${stockCounts.quarantined > 1 ? "s are" : " is"} held in quarantine because the sender or thread could not be confirmed.`, href: "/console/admin/agents/supplier-stock", action: "Review quarantined email" });
    if (typeof email?.mode === "string" && email.mode !== "mock") alerts.push({ tone: "warn", text: `Email is in ${email.mode} mode. Real email can be sent.`, href: "/console/admin/email-operations", action: "Check email settings" });
    if (matching?.inventory?.code === "NO_VERIFIED_INVENTORY") alerts.push({ tone: "info", text: `Matching is blocked: there are no verified supplier offers. ${num(matching.inventory.excluded_legacy_items) ?? 0} legacy demo lots are excluded on purpose.`, href: "/console/verified-inventory", action: "Open verified inventory" });
    if (prospects && !activeVendors) alerts.push({ tone: "info", text: `All ${prospects} supplier records are still prospects. None can be invited or counted as verified yet.`, href: "/console/vendors?status=prospect", action: "Review suppliers" });
    if (discoverySummary?.configuration && discoverySummary.configuration.automatic_ready === false) alerts.push({ tone: "info", text: "Automatic supplier search is off: the search provider is not configured.", href: "/console/admin/agents/supplier-discovery", action: "Open Supplier Discovery" });
  }
  for (const p of problems) alerts.unshift({ tone: "bad", text: `${p.what} could not be loaded: ${p.detail}`, action: "Retry this page" });
  // the same problem can be reported by two reads; show each message once
  const seen = new Set<string>();
  const uniqueAlerts = alerts.filter((a) => (seen.has(a.text) ? false : (seen.add(a.text), true)));

  // ---- funnels ----
  const supplierFunnel: Stage[] = admin ? [
    { label: "Discovered", unit: "leads", value: leadsTotal, href: "/console/admin/agents/supplier-discovery", source: "discovery_leads" },
    { label: "AI-checked", unit: "leads", value: aiTotal, href: "/console/admin/agents/supplier-qualification", note: aiPending != null ? `${aiPending} waiting for admin` : undefined, source: "qualification_jobs (latest check per lead)" },
    { label: "Admin-reviewed", unit: "leads", value: adminReviewed, href: "/console/admin/agents/supplier-qualification", source: "qualification_jobs.review_status" },
    { label: "Active suppliers", unit: "suppliers", value: activeVendors, href: "/console/vendors?status=active", source: "vendors.status = active" },
    { label: "Invited", unit: "invitations", value: provNum("invitations_sent"), href: "/console/supplier-invitations", source: "supplier portal summary" },
    { label: "Registered", unit: "accounts", value: provNum("registered"), href: "/console/vendors", source: "supplier portal summary" },
    { label: "Company and documents approved", unit: "suppliers", value: provNum("verified_suppliers"), href: "/console/verification?kind=company&status=approved", source: "supplier portal summary" },
    { label: "Products approved", unit: "products", value: provNum("approved_products"), href: "/console/verification?kind=product&status=approved", source: "supplier portal summary" },
    { label: "Verified stock", unit: "lots", value: provNum("available_lots"), href: "/console/verified-inventory", source: "supplier portal summary" },
  ] : [];
  const buyerFunnel: Stage[] = [
    ...(admin ? [{ label: "Discovered buyer leads", unit: "leads", value: buyerLeads ? buyerLeads.length : null, href: "/console/admin/agents/buyer-discovery", note: buyerLeads ? `${buyerLeadsInTarget} in target markets` : undefined, source: "buyer_discovery_leads + market rule" }] : []),
    { label: "Approved genuine buyers in target markets", unit: "buyers", value: qualifiedBuyers, href: "/console/buyers?elig=eligible", note: demoBuyers ? `${demoBuyers} demo buyers not counted` : undefined, source: "buyers (is_demo = 0, not blocked) + market rule" },
    { label: "Enquiries", unit: "enquiries", value: enquiries ? enquiries.length : null, href: "/console/enquiries", note: enquiries ? `${enquiriesInTarget} from target markets` : undefined, source: "enquiries + market rule" },
    { label: "RFQs", unit: "RFQs", value: rfqRows ? rfqRows.length : null, href: admin ? "/console/admin/agents/buyer-rfq" : undefined, note: rfqRows ? `${rfqInTarget} from target markets` : undefined, source: "buyer_rfqs + market rule" },
    { label: "Matching jobs", unit: "jobs", value: matchJobsTotal, href: "/console/admin/agents/buyer-matching", source: "buyer_match_jobs" },
    { label: "Eligible matches", unit: "matches", value: num(matching?.eligible_matches), href: "/console/admin/agents/buyer-matching", source: "buyer-matching summary" },
    ...(admin ? [
      { label: "Quotations", unit: "quotations", value: quotesTotal, href: "/console/admin/agents/buyer-discovery?tab=Export%20Quotations", source: "export_records (kind = sales)" },
      { label: "Quotations approved", unit: "quotations", value: quotesApproved, href: "/console/admin/agents/buyer-discovery?tab=Export%20Quotations", source: "export_records status = Approved" },
    ] : []),
  ];

  return {
    role, generatedAt: new Date().toISOString(), problems, kpis, supplierFunnel, buyerFunnel,
    verification: admin ? (vq ? { total: num(vq.total), byKind: vq.by_kind ?? null, byStatus: vq.by_status ?? null, pendingCompany: provNum("pending_company") } : { total: null, byKind: null, byStatus: null, pendingCompany: null, error: "The verification queue could not be loaded." }) : null,
    inventory: {
      verifiedLots: provNum("available_lots"), verifiedPieces: provNum("available_pieces"),
      verifiedCbm: provNum("available_lots") === 0 ? 0 : provNum("dimensional_cbm"), revalidation: provNum("stock_revalidation"),
      matchingEligible: eligibleOffers, catalogAwaiting, catalogProducts, legacyReported, demoLots,
      legacyMessage: typeof matching?.inventory?.message === "string" ? matching.inventory.message : null,
      matchingMessage: typeof matching?.inventory?.code === "string" ? matching.inventory.code : null,
      uploads, uploadsTotal,
    },
    quotes, email, tasks: { items: tasks.filter((x) => x.count == null || x.count > 0).sort((a, b) => (b.count ?? 0) - (a.count ?? 0)), total: tasksTotal, unreadable },
    executions, activity: recent, alerts: uniqueAlerts, providers,
  };
}
