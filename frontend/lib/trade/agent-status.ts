/*
 * Turns a backend summary (plus /health and /readyz) into one honest status for the AI Control Center.
 * Three different things are kept apart on purpose:
 *   - connection: can the website reach the backend, and is this agent's summary answering?
 *   - setup:      are the providers and the worker this agent needs configured and running?
 *   - execution:  has the agent ever run, and did the last run fail?
 * "Not connected" is never shown as "not executed", and neither is shown as "failed".
 * No number here is invented: every value is read from a response, or shown as "not reported".
 */
import type { AgentInfo } from "./agents";

export type Tone = "good" | "warn" | "bad" | "muted" | "info";
export type Fact = { label: string; tone: Tone; detail?: string };
export type FetchResult = { ok: boolean; status: number; data?: unknown; detail?: string; /** Extra list some agents need for the last job (buyer matching). */ jobs?: { items?: Record<string, unknown>[]; total?: number } | null };
export type Probe = { reachable: boolean; status: number; body: unknown };
export type Platform = { health: Probe; ready: Probe } | null;

export type AgentStatus = {
  connection: Fact;
  setup: Fact;
  worker: Fact;
  execution: Fact;
  reviews: { count: number | null; label: string } | null;
  failure: { reason: string; at?: string | null } | null;
  counts: { label: string; value: number }[];
  notes: string[];
};

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type J = any;
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const str = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v : null);
const plural = (n: number, one: string) => `${n} ${n === 1 ? one : `${one}s`}`;
const counts = (pairs: [string, unknown][]) => pairs.flatMap(([label, v]) => (num(v) == null ? [] : [{ label, value: v as number }]));

function connection(result: FetchResult): Fact {
  if (result.ok) return { label: "Connected", tone: "good", detail: "The backend answered this agent's summary." };
  if (result.status === 0) return { label: "Not connected", tone: "bad", detail: result.detail || "The backend could not be reached." };
  if (result.status === 401 || result.status === 403) return { label: "Access denied", tone: "warn", detail: `HTTP ${result.status}. ${result.detail || "Sign in again."}` };
  return { label: `Backend error ${result.status}`, tone: "bad", detail: result.detail || "The backend answered with an error." };
}

function platformWorker(platform: Platform, key: string, name: string, scheduleOn: boolean | null): Fact {
  if (!platform || !platform.health.reachable) return { label: "Not reported", tone: "muted", detail: "Backend health is not reachable." };
  const w = (platform.health.body as J)?.[key];
  if (!w) return { label: "Not reported", tone: "muted", detail: `${name} is not listed by this backend version.` };
  if (!w.registered) return { label: "Not started", tone: scheduleOn ? "bad" : "muted", detail: `${name} is not started in this backend process${scheduleOn ? ", although a schedule is on" : " (it may be turned off for this environment)"}.` };
  if (!w.running) return { label: "Stopped", tone: "bad", detail: `${name} was started but is no longer running.${w.last_error ? ` Last error: ${w.last_error}` : ""}` };
  return { label: "Running", tone: "good", detail: `${name} is running.${w.last_tick_at ? ` Last check ${w.last_tick_at}.` : ""}` };
}

function readyWorker(platform: Platform, name: string): Fact {
  const body = platform?.ready.body as J;
  if (!platform || !platform.ready.reachable || !body) return { label: "Not reported", tone: "muted", detail: "Backend readiness is not reachable." };
  if (!Array.isArray(body.workers) || !body.workers.includes(name)) return { label: "Not enabled", tone: "muted", detail: `The ${name} worker is not enabled in this backend process.` };
  const problem = (body.problems as string[] | undefined)?.find((p) => p.includes(name));
  return problem ? { label: "Stopped", tone: "bad", detail: problem } : { label: "Running", tone: "good", detail: `The ${name} worker is running.` };
}

const manual = (what: string): Fact => ({ label: "Runs on request", tone: "muted", detail: `${what} There is no background worker for this agent.` });
const never = (what: string): Fact => ({ label: "Never run", tone: "muted", detail: `No ${what} has been recorded yet.` });
const ran = (at: string | null, extra?: string): Fact => ({ label: "Has run", tone: "good", detail: `${at ? `Last finished ${at}. ` : ""}${extra ?? ""}`.trim() || undefined });

export function buildStatus(agent: AgentInfo, result: FetchResult, platform: Platform): AgentStatus {
  const base: AgentStatus = {
    connection: connection(result),
    setup: { label: "Not checked", tone: "muted", detail: "Needs a connection first." },
    worker: { label: "Not checked", tone: "muted" },
    execution: { label: "Not checked", tone: "muted", detail: "Cannot tell until the backend is connected. This does not mean the agent has not run." },
    reviews: null, failure: null, counts: [], notes: [],
  };
  if (!result.ok) return base;
  const s = (result.data ?? {}) as J;
  const running: Fact = { label: "Running now", tone: "info" };

  switch (agent.id) {
    case "supplier-discovery": {
      const c = s.configuration ?? {};
      base.setup = c.automatic_ready ? { label: "Providers ready", tone: "good", detail: "Search provider is configured." }
        : { label: "Search provider off", tone: "warn", detail: str(c.setup_errors?.[0]) ?? "Automatic search is not ready. Manual and seed research can still run." };
      base.worker = platformWorker(platform, "discovery_scheduler", "The discovery scheduler", s.schedule?.enabled ?? null);
      if (s.schedule?.blocked_reason) base.notes.push(String(s.schedule.blocked_reason));
      const job = s.latest_job;
      const failed = num(s.failed_jobs) ?? 0;
      base.execution = s.active ? running : job ? ran(str(job.finished_at), `${num(s.completed_jobs) ?? 0} completed, ${failed} failed runs.`) : never("run");
      if (job && (/fail/i.test(String(job.status)) || job.error)) base.failure = { reason: str(job.error) ?? `Latest run status: ${job.status}`, at: str(job.finished_at) };
      else if (failed) base.failure = { reason: `${plural(failed, "run")} failed earlier. Open the run history for the reason.` };
      base.reviews = { count: num(s.pending_review), label: "supplier leads to review" };
      base.counts = counts([["Leads", s.total], ["Duplicates", s.duplicates], ["Completed runs", s.completed_jobs], ["Failed runs", s.failed_jobs]]);
      break;
    }
    case "supplier-qualification": {
      const workloads = (s.ai_configuration?.workloads ?? []) as J[];
      const configured = workloads.filter((w) => w.configured && !w.disabled).length;
      base.setup = configured ? { label: "AI provider ready", tone: "good", detail: `${plural(configured, "AI key")} configured.` }
        : { label: "AI provider off", tone: "warn", detail: str(s.ai_blocked_reason) ?? "No AI key is configured. Checks that need AI cannot run." };
      base.worker = manual("Checks start when an admin starts them.");
      const usage = (s.ai_usage ?? []) as J[];
      const lastErr = usage.find((u) => u.error);
      base.execution = s.active ? running : (num(s.completed) ?? 0) > 0 ? ran(str(usage[0]?.created_at), `${s.completed} checks completed.`) : never("check");
      if (lastErr) base.failure = { reason: String(lastErr.error), at: str(lastErr.created_at) };
      base.reviews = { count: num(s.pending), label: "suppliers waiting for a check" };
      base.counts = counts([["Completed", s.completed], ["Waiting", s.pending], ["Price references", s.benchmarks]]);
      break;
    }
    case "supplier-catalog": {
      base.setup = s.ai?.enabled ? { label: "AI reading on", tone: "good" } : { label: "AI reading off", tone: "warn", detail: str(s.ai?.reason) ?? "AI reading is off. Files are read by rules only." };
      base.worker = s.controls?.paused ? { label: "Paused by admin", tone: "warn" } : readyWorker(platform, "catalog");
      base.execution = s.active ? running : (num(s.imports) ?? 0) > 0 ? ran(str(s.recent?.[0]?.updated_at), `${s.imports} imports, ${s.extracted} rows read.`) : never("import");
      if ((num(s.failed) ?? 0) > 0) base.failure = { reason: `${plural(s.failed, "import")} failed. Open Catalog Imports for each reason.` };
      base.reviews = { count: num(s.awaiting_review), label: "imported rows to review" };
      base.counts = counts([["Imports", s.imports], ["Rows read", s.extracted], ["Approved products", s.approved_products]]);
      break;
    }
    case "supplier-stock": {
      const e = s.email ?? {};
      base.setup = e.mode === "live" ? (e.live_ready ? { label: "Live email ready", tone: "good" } : { label: "Live email not ready", tone: "bad", detail: "Live mode is set but the sender is not verified." })
        : { label: "Email in mock mode", tone: "info", detail: "No real email is sent. This is the safe local setting." };
      base.worker = s.monitoring ? (s.monitoring.worker_running ? { label: "Running", tone: "good", detail: s.monitoring.next_cycle_at ? `Next cycle ${s.monitoring.next_cycle_at}.` : undefined }
        : { label: "Not running", tone: s.settings?.paused ? "warn" : "muted", detail: s.settings?.paused ? "Monitoring is paused." : "The monitoring loop is not running in this backend." }) : manual("Cycles start from the dashboard.");
      const cnt = s.counts ?? {};
      base.execution = s.active ? running : s.monitoring?.last_cycle_at ? ran(String(s.monitoring.last_cycle_at)) : never("monitoring cycle");
      const failedN = (num(cnt.failed_jobs) ?? 0) + (num(cnt.failed) ?? 0) + (num(cnt.bounced) ?? 0);
      if (failedN) base.failure = { reason: `${failedN} failed or bounced jobs and messages. Open the email workspace for each reason.` };
      base.reviews = { count: num(cnt.pending_changes), label: "stock changes to review" };
      base.counts = counts([["Monitored suppliers", cnt.monitored_suppliers], ["Replies received", cnt.received_replies], ["Quarantined emails", cnt.quarantined]]);
      break;
    }
    case "buyer-discovery": {
      const p = s.provider ?? {};
      base.setup = s.live_enabled && p.automatic_ready ? { label: "Live research ready", tone: "good" } : { label: "Live research off", tone: "warn", detail: str(s.blockers?.[0]) ?? str(p.reason) ?? "Live research is not enabled." };
      if (Array.isArray(s.blockers)) base.notes.push(...s.blockers.slice(0, 4));
      base.worker = platformWorker(platform, "buyer_scheduler", "The buyer scheduler", !!s.schedule?.enabled);
      const job = s.latest_job;
      base.execution = s.active_job ? running : job ? ran(str(job.finished_at), `Latest run: ${job.status}.`) : never("research run");
      if (job && (job.error || (num(job.failed) ?? 0) > 0 || /fail/i.test(String(job.status)))) base.failure = { reason: str(job.error) ?? `Latest run had ${job.failed ?? 0} failed pages (${job.status}).`, at: str(job.finished_at) };
      base.reviews = { count: num(s.counts?.["Pending Review"]), label: "buyer leads to review" };
      base.counts = counts([["Leads", s.total], ["Runs", s.jobs]]);
      break;
    }
    case "buyer-rfq": {
      const c = s.counts ?? {};
      base.setup = { label: "No provider needed", tone: "info", detail: "Extraction uses file rules. A person reviews the result." };
      base.worker = manual("RFQs are read when uploaded.");
      base.execution = (num(c.total) ?? 0) > 0 ? ran(null, `${c.total} RFQs recorded.`) : never("RFQ");
      if ((num(c.extraction_failed) ?? 0) > 0) base.failure = { reason: `${plural(c.extraction_failed, "RFQ")} could not be read. Open the RFQ for the reason.` };
      base.reviews = { count: num(c.awaiting_review), label: "RFQs to review" };
      base.counts = counts([["RFQs", c.total], ["Waiting to extract", c.awaiting_extraction], ["Approved sets", c.approved_requirement_sets]]);
      break;
    }
    case "buyer-intent": {
      const p = s.provider ?? {};
      base.setup = p.configured && p.authorized ? { label: "AI provider ready", tone: "good" } : { label: "AI provider off", tone: "info", detail: `${str(p.fallback) ?? "Rules only"} are used instead.` };
      base.worker = platformWorker(platform, "buyer_intent_worker", "The intent worker", null);
      base.execution = s.last_successful_analysis ? ran(String(s.last_successful_analysis), `${s.total_processed} items processed.`) : never("analysis");
      base.reviews = { count: num(s.high_priority_reviews), label: "high-priority reviews" };
      base.counts = counts([["Processed", s.total_processed], ["Opportunities", s.active_opportunities], ["Stale signals", s.stale_signals]]);
      break;
    }
    case "buyer-matching": {
      const inv = s.inventory ?? {};
      base.setup = inv.code === "NO_VERIFIED_INVENTORY" ? { label: "No verified inventory", tone: "warn", detail: str(inv.message) ?? "Matching needs verified supplier offers." }
        : { label: "Inventory available", tone: "good", detail: num(inv.eligible) != null ? `${inv.eligible} eligible offers.` : undefined };
      base.worker = platformWorker(platform, "buyer_matching_worker", "The matching worker", null);
      const jobs = result.jobs, last = jobs?.items?.[0] as J;
      const total = num(jobs?.total) ?? 0;
      if (last) {
        const when = str(last.finished_at) ?? str(last.updated_at) ?? str(last.created_at);
        const why = str(last.error) ?? str(last.blocked_reason) ?? str(last.code) ?? str(last.reason);
        const bad = /fail|block|error|no_verified/i.test(`${last.status ?? ""} ${why ?? ""}`);
        base.execution = { label: bad ? "Ran, ended without matches" : "Has run", tone: bad ? "warn" : "good", detail: `${plural(total, "job")} recorded. Latest status: ${last.status ?? "unknown"}${why ? ` (${why})` : ""}.${when ? ` ${when}.` : ""}` };
        if (bad) base.failure = { reason: `Latest matching job: ${last.status ?? "ended"}${why ? ` - ${why}` : ""}`, at: when };
      } else base.execution = (num(s.jobs_completed) ?? 0) > 0 ? ran(null, `${s.jobs_completed} matching jobs completed.`) : never("matching job");
      base.reviews = { count: num(s.pending_reviews), label: "match reviews" };
      base.counts = counts([["Jobs completed", s.jobs_completed], ["Eligible matches", s.eligible_matches], ["Approved shortlists", s.approved_shortlists]]);
      break;
    }
    default: {
      const inv = s.inventory;
      base.setup = s.status === "Setup Required"
        ? { label: "Setup required", tone: "warn", detail: inv?.message ? String(inv.message) : s.policy ? "A rule is saved but the agent has nothing to check yet." : "No rule is saved yet. Save a policy first." }
        : { label: str(s.status) ?? "Ready", tone: "good" };
      base.worker = manual("Checks run when someone asks.");
      base.execution = (num(s.evaluations) ?? 0) > 0 ? ran(null, `${s.evaluations} evaluations recorded.`) : never("evaluation");
      base.reviews = { count: num(s.pending), label: "findings to review" };
      base.counts = counts([["Evaluations", s.evaluations], ["Pending", s.pending]]);
    }
  }
  return base;
}

export async function fetchAgent(route: string): Promise<FetchResult> {
  try {
    const r = await fetch(`/api/console/${route}/summary`, { cache: "no-store", signal: AbortSignal.timeout(12000) });
    let body: J = null;
    try { body = await r.json(); } catch { /* not JSON */ }
    let jobs: FetchResult["jobs"] = null;
    if (r.ok && route === "buyer-matching") {
      try { const j = await fetch(`/api/console/${route}/jobs`, { cache: "no-store", signal: AbortSignal.timeout(20000) }); if (j.ok) jobs = await j.json(); } catch { /* keep null */ }
    }
    return r.ok ? { ok: true, status: r.status, data: body, jobs } : { ok: false, status: r.status, detail: typeof body?.detail === "string" ? body.detail : undefined };
  } catch {
    return { ok: false, status: 0, detail: "The website could not reach the backend." };
  }
}

export async function fetchPlatform(): Promise<Platform> {
  try {
    const r = await fetch("/api/console/agents-health", { cache: "no-store", signal: AbortSignal.timeout(12000) });
    return r.ok ? ((await r.json()) as Platform) : null;
  } catch { return null; }
}
