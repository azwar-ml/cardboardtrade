import "server-only";
import { db } from "@/lib/trade/db";
import { buyerMarket, marketGroup } from "@/lib/trade/geography";

/*
 * Read-only queries for the buyer directory and buyer profile.
 * Every number comes from a real query on the shared database. Optional tables (RFQ, matching, export, discovery)
 * may not exist on an older database: a missing table gives an empty list, never an invented value.
 */

export type Eligibility = { allowed: boolean; kind: "eligible" | "outside" | "unknown" | "demo" | "blocked"; label: string; reason: string };

export const OUTSIDE_TARGET = "Not eligible: outside the target markets (Gulf, UK, USA, EU)";

export function eligibilityOf(country: string | null, isDemo = 0, status = "active"): Eligibility {
  const m = buyerMarket(country);
  if (!m.allowed) {
    const kind = m.iso2 ? "outside" : "unknown";
    return { allowed: false, kind, label: kind === "outside" ? OUTSIDE_TARGET : "Not eligible: country unknown", reason: m.reason };
  }
  if (isDemo) return { allowed: false, kind: "demo", label: "Demo buyer: not used for matching", reason: "Demo buyers are fictional and are never matched or quoted." };
  if (status === "blocked") return { allowed: false, kind: "blocked", label: "Blocked buyer", reason: "This buyer is blocked." };
  return { allowed: true, kind: "eligible", label: `Eligible (${marketGroup(m.iso2)})`, reason: "Country is in the target markets: Gulf countries, UK, USA and the European Union." };
}

function has(table: string): boolean {
  return !!db().prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?").get(table);
}
function rows<T>(table: string | string[], sql: string, ...args: unknown[]): T[] {
  const need = Array.isArray(table) ? table : [table];
  if (!need.every(has)) return [];
  return db().prepare(sql).all(...args) as T[];
}

export type DirRow = {
  id: number; name: string; country: string; city: string | null; industry: string | null; status: string; is_demo: number;
  contacts: number; bounced: number; enquiries: number; rfqs: number; requirements: number; last_activity: string | null;
  source: string; eligibility: Eligibility;
};

export const SORTS = ["name", "country", "status", "last_activity", "enquiries", "rfqs"] as const;

export function loadDirectory(): DirRow[] {
  const d = db();
  const discovery = has("buyer_discovery_leads");
  const raw = d.prepare(`SELECT b.id,b.name,b.country,b.city,b.industry,b.status,b.is_demo,
    (SELECT count(*) FROM contacts c WHERE c.buyer_id=b.id) contacts,
    (SELECT count(*) FROM contacts c WHERE c.buyer_id=b.id AND c.bounce!='none') bounced,
    (SELECT count(*) FROM enquiries e WHERE lower(e.company)=lower(b.name) OR lower(e.email) IN (SELECT lower(email) FROM contacts c WHERE c.buyer_id=b.id)) enquiries,
    (SELECT max(m.sent_at) FROM sendout_messages m WHERE m.buyer_id=b.id) last_sent,
    (SELECT max(e.at) FROM buyer_events e WHERE e.buyer_id=b.id) last_event
    ${discovery ? ", (SELECT count(*) FROM buyer_discovery_leads l WHERE l.linked_buyer_id=b.id) from_discovery" : ", 0 from_discovery"}
    FROM buyers b WHERE b.is_demo=0`).all() as (Omit<DirRow, "eligibility" | "source" | "rfqs" | "requirements" | "last_activity"> & { last_sent: string | null; last_event: string | null; from_discovery: number })[];
  const rfq = new Map(rows<{ buyer_id: number; n: number }>("buyer_rfq_workflow", "SELECT buyer_id,count(*) n FROM buyer_rfq_workflow WHERE buyer_id IS NOT NULL GROUP BY buyer_id").map((r) => [r.buyer_id, r.n]));
  const req = new Map(rows<{ buyer_id: number; n: number }>("buyer_match_requirements", "SELECT buyer_id,count(*) n FROM buyer_match_requirements GROUP BY buyer_id").map((r) => [r.buyer_id, r.n]));
  return raw.map((r) => {
    const last = [r.last_sent, r.last_event].filter(Boolean).sort().at(-1) ?? null;
    return {
      ...r, rfqs: rfq.get(r.id) ?? 0, requirements: req.get(r.id) ?? 0, last_activity: last,
      source: r.is_demo ? "Demo" : r.from_discovery ? "Buyer discovery" : "Added manually",
      eligibility: eligibilityOf(r.country, r.is_demo, r.status),
    };
  });
}

export type Profile = ReturnType<typeof loadProfile>;

/**
 * Matching, quotation and sourcing data follow the backend rule: sales users see them only for buyers they manage
 * (buyers.am_user_id = user id). Admins see everything. Pass the signed-in user (security review 2026-12-01).
 */
export function loadProfile(id: number, viewer?: { id: number; role: string }) {
  const d = db();
  const buyer = d.prepare("SELECT * FROM buyers WHERE id=? AND is_demo=0").get(id) as { id: number; name: string; country: string; is_demo: number; status: string } | undefined;
  if (!buyer) return null;
  const emails = (d.prepare("SELECT lower(email) e FROM contacts WHERE buyer_id=?").all(id) as { e: string }[]).map((r) => r.e);
  const enquiries = d.prepare(`SELECT id,received_at,subject,product,quantity,company,email,
      (SELECT id FROM buyer_rfqs r WHERE r.source_id=enquiries.id LIMIT 1) rfq_id
    FROM enquiries WHERE lower(company)=lower(?) ${emails.length ? `OR lower(email) IN (${emails.map(() => "?").join(",")})` : ""} ORDER BY received_at DESC LIMIT 50`).all(buyer.name, ...emails) as { id: string; received_at: string; subject: string | null; product: string | null; quantity: string | null; company: string; email: string; rfq_id: string | null }[];
  const rfqs = rows<{ id: string; created_at: string; subject: string | null; state: string; linked: number }>(["buyer_rfqs", "buyer_rfq_workflow"],
    `SELECT r.id,r.created_at,r.subject,COALESCE(w.state,'Received') state,CASE WHEN w.buyer_id=? THEN 1 ELSE 0 END linked
     FROM buyer_rfqs r LEFT JOIN buyer_rfq_workflow w ON w.rfq_id=r.id
     WHERE w.buyer_id=? ${emails.length ? `OR lower(r.buyer_email) IN (${emails.map(() => "?").join(",")})` : ""} ORDER BY r.created_at DESC LIMIT 50`, id, id, ...emails);
  const matches = rows<{ id: number; payload: string; status: string; created_at: string; job_id: number | null; job_status: string | null; result: string | null; sourcing_id: number | null; sourcing_status: string | null; shortlists: number }>("buyer_match_requirements",
    `SELECT r.id,r.payload,r.status,r.created_at,
       (SELECT j.id FROM buyer_match_jobs j WHERE j.requirement_id=r.id ORDER BY j.id DESC LIMIT 1) job_id,
       (SELECT j.status FROM buyer_match_jobs j WHERE j.requirement_id=r.id ORDER BY j.id DESC LIMIT 1) job_status,
       (SELECT j.result FROM buyer_match_jobs j WHERE j.requirement_id=r.id ORDER BY j.id DESC LIMIT 1) result,
       ${has("buyer_sourcing_requests") ? "(SELECT s.id FROM buyer_sourcing_requests s WHERE s.requirement_id=r.id ORDER BY s.id DESC LIMIT 1)" : "NULL"} sourcing_id,
       ${has("buyer_sourcing_requests") ? "(SELECT s.status FROM buyer_sourcing_requests s WHERE s.requirement_id=r.id ORDER BY s.id DESC LIMIT 1)" : "NULL"} sourcing_status,
       (SELECT count(*) FROM buyer_match_shortlists s JOIN buyer_match_jobs j ON j.id=s.job_id WHERE j.requirement_id=r.id) shortlists
     FROM buyer_match_requirements r WHERE r.buyer_id=? ORDER BY r.id DESC LIMIT 50`, id)
    .map((m) => {
      let p: { product?: string; quantity?: string; unit?: string } = {}; let code: string | null = null;
      try { p = JSON.parse(m.payload); } catch { /* keep empty */ }
      try { code = m.result ? JSON.parse(m.result).code : null; } catch { /* keep null */ }
      return { id: m.id, product: p.product ?? "Requirement", quantity: p.quantity ? `${p.quantity} ${p.unit ?? ""}`.trim() : null, status: m.status, created_at: m.created_at, job_id: m.job_id, job_status: m.job_status, code, sourcing_id: m.sourcing_id, sourcing_status: m.sourcing_status, shortlists: m.shortlists };
    });
  const quotes = rows<{ id: number; status: string; created_at: string; shortlist_id: number | null }>(["export_records", "buyer_match_shortlists", "buyer_match_jobs", "buyer_match_requirements"],
    `SELECT e.id,e.status,e.created_at,json_extract(e.payload,'$.draft.shortlist_id') shortlist_id FROM export_records e
     WHERE e.kind='sales' AND json_extract(e.payload,'$.draft.shortlist_id') IN
       (SELECT s.id FROM buyer_match_shortlists s JOIN buyer_match_jobs j ON j.id=s.job_id JOIN buyer_match_requirements r ON r.id=j.requirement_id WHERE r.buyer_id=?)
     ORDER BY e.id DESC LIMIT 50`, id);
  const sendouts = d.prepare("SELECT m.id,m.status,m.sent_at,m.subject,s.id sid,s.name FROM sendout_messages m JOIN sendouts s ON s.id=m.sendout_id WHERE m.buyer_id=? ORDER BY m.id DESC LIMIT 50").all(id) as { id: number; status: string; sent_at: string | null; subject: string; sid: number; name: string }[];
  const audit = rows<{ id: number; action: string; aggregate_type: string; created_at: string }>("buyer_audit_log",
    `SELECT id,action,aggregate_type,created_at FROM buyer_audit_log WHERE
       (aggregate_type='buyer_matching' AND aggregate_id IN (SELECT CAST(id AS TEXT) FROM buyer_match_requirements WHERE buyer_id=?))
       ORDER BY id DESC LIMIT 20`, id);
  const restricted = !!viewer && viewer.role !== "admin" && (buyer as { am_user_id?: number | null }).am_user_id !== viewer.id;
  return { buyer, eligibility: eligibilityOf(buyer.country, buyer.is_demo, buyer.status), enquiries, sendouts, restricted,
    rfqs: restricted ? [] : rfqs, matches: restricted ? [] : matches, quotes: restricted ? [] : quotes, audit: restricted ? [] : audit };
}

export type EnquiryRow = { id: string; received_at: string; subject: string | null; first_name: string; last_name: string; email: string; phone: string | null; company: string; country: string; product: string | null; quantity: string | null; message: string; attachments: string; rfq_id: string | null; rfq_state: string | null; buyer_id: number | null };

export function enquirySelect(where = "", tail = "") {
  const rfq = has("buyer_rfqs") ? "(SELECT r.id FROM buyer_rfqs r WHERE r.source_id=e.id LIMIT 1)" : "NULL";
  const state = has("buyer_rfqs") && has("buyer_rfq_workflow") ? "(SELECT COALESCE(w.state,'Received') FROM buyer_rfqs r LEFT JOIN buyer_rfq_workflow w ON w.rfq_id=r.id WHERE r.source_id=e.id LIMIT 1)" : "NULL";
  return `SELECT e.*, ${rfq} rfq_id, ${state} rfq_state,
    (SELECT b.id FROM buyers b WHERE lower(b.name)=lower(e.company) OR b.id IN (SELECT c.buyer_id FROM contacts c WHERE lower(c.email)=lower(e.email)) ORDER BY b.id LIMIT 1) buyer_id
    FROM enquiries e ${where} ${tail}`;
}
