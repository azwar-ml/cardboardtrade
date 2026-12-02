"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { PageHead, Panel } from "./ui";
import AgentConnectionBadge from "./AgentConnectionBadge";

type Agent = "pricing" | "compliance";
type Summary = {status: string; evaluations: number; inventory: {code: string} | null; policy: {id: number; payload: Record<string, string> & {protected_actions?: Record<string, string>}} | null};
type Row = {
  id: number;
  source_ref?: string;
  correlation_id?: string;
  policy_id?: number;
  created_at: string;
  action?: string;
  review_action?: string;
  result?: {decision: string; findings: {code: string; outcome: string; source_ref?: string; reasons?: string[]}[]; calculation?: Record<string, string | null>};
};

const protectedActions = {
  supplier_qualification: "Supplier qualification decisions", catalog_publication: "Catalog publication",
  inventory_approval: "Inventory approval", rfq_progression: "RFQ progression", buyer_matching: "Buyer matching",
  buyer_requirement_approval: "Buyer requirement decisions",
  agent_configuration: "Agent configuration",
  shortlist_approval: "Shortlist decisions", pricing_exception: "Pricing exceptions", commercial_outbound: "Outbound email",
};
const sections = {
  pricing: ["Overview", "Quote Evaluations", "Margin Analysis", "Pricing Exceptions", "Pending Approval", "Activity History", "Settings"],
  compliance: ["Overview", "Policy Rules", "Violations", "Data Integrity", "Communication Reviews", "Audit History", "Settings"],
};
const historyViews: Record<string, string> = {
  "Margin Analysis": "margin", "Pricing Exceptions": "exceptions", "Violations": "exceptions",
  "Pending Approval": "pending", "Communication Reviews": "communications", "Data Integrity": "integrity",
};

function value(form: FormData, name: string) {
  return String(form.get(name) ?? "").trim();
}

export default function OperationsDashboard({ agent }: { agent: Agent }) {
  const pricing = agent === "pricing";
  const root = `/api/console/operations/${agent}`;
  const [tab, setTab] = useState("Overview");
  const [page, setPage] = useState(1);
  const [filter, setFilter] = useState("");
  const [revision, setRevision] = useState(0);
  const [summary, setSummary] = useState<Summary>();
  const [dataset, setDataset] = useState<{items: Row[]; total: number}>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [allocations, setAllocations] = useState(1);

  const request = useCallback(async (path: string, body?: object, signal?: AbortSignal) => {
    const response = await fetch(`${root}/${path}`, {
      method: body ? "POST" : "GET", body: body ? JSON.stringify(body) : undefined,
      headers: { "content-type": "application/json" }, cache: "no-store", signal,
    });
    const data = await response.json();
    if (!response.ok) {
      if (Array.isArray(data.codes)) throw new Error(data.codes.join(", ").replaceAll("_", " "));
      throw new Error(typeof data.detail === "string" ? data.detail : data.detail?.message ? String(data.detail.message) : (data.detail as {loc: string[]; msg: string}[] | undefined)?.map(item => `${item.loc.slice(1).join(".")} ${item.msg}`).join(". ") || "The request failed.");
    }
    return data;
  }, [root]);

  useEffect(() => {
    const controller = new AbortController();
    const audit = tab.endsWith("History");
    const outcome = tab === "Pending Approval" ? "Needs Review" : filter;
    Promise.all([
      request("summary", undefined, controller.signal),
      request(`${audit ? "audit" : "history"}?page=${page}${audit ? "" : "&view=" + (historyViews[tab] ?? "all")}${!audit && outcome ? "&outcome=" + encodeURIComponent(outcome) : ""}`, undefined, controller.signal),
    ]).then(([nextSummary, nextData]) => {
      setError("");
      setSummary(nextSummary);
      setDataset(nextData);
    }).catch(err => {
      if (!controller.signal.aborted) {
        setSummary(undefined);
        setDataset(undefined);
        setError(err.message);
      }
    });
    return () => controller.abort();
  }, [filter, page, request, revision, tab]);

  async function submit(path: string, payload: object) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const response = await request(path, payload);
      setNotice(response.guard_evaluation_id ? `Internal quote authorization #${response.guard_evaluation_id} recorded.` : response.result ? `Evaluation #${response.id} recorded. ${response.result.decision}.` : "Saved.");
      setRevision(current => current + 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The request failed.");
    } finally {
      setBusy(false);
    }
  }

  function configure(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const reason = value(form, "reason");
    void submit("policy", pricing
      ? {minimum_margin: value(form, "margin"), low_margin: value(form, "outcome"), reason}
      : {stock_quarantine: value(form, "quarantine"), unverified_catalog: value(form, "catalog"), quote_authorization: value(form, "quote_authorization"), protected_actions: Object.fromEntries(Object.keys(protectedActions).map(key => [key, value(form, key)]).filter(([,outcome]) => outcome)), reason});
  }

  function evaluate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    function line(index: number) {
      const read = (name: string) => value(form, `${index}:${name}`);
      const fx = read("rate"), observed = read("observed_at"), charge = read("additional"), freight = read("freight");
      return {
        catalog_id: Number(read("catalog_id")), quantity: read("quantity"), unit: read("unit"),
        selling_price: read("selling_price") || null, currency: read("currency").toUpperCase(),
        valid_until: new Date(read("valid_until")).toISOString(),
        freight: freight ? {amount: freight, evidence: read("freight_evidence")} : null,
        charges: charge ? [{amount: charge, evidence: read("additional_evidence")}] : [],
        exchange_rate: fx ? {source_currency: read("source_currency").toUpperCase(), rate: fx, source: read("source"), observed_at: observed ? new Date(observed).toISOString() : null} : null,
      };
    }
    const shortlist_id = Number(form.get("shortlist_id")) || null;
    void submit("evaluate", allocations === 1 ? {...line(0), shortlist_id}
      : {shortlist_id, allocations: Array.from({length: allocations}, (_, index) => line(index))});
  }

  const settings = summary?.policy?.payload;
  const history = !["Overview", "Settings", "Policy Rules"].includes(tab);
  const rows = dataset?.items ?? [];
  return <>
    <PageHead title={pricing ? "Pricing & Margin Guard" : "Policy & Data Guard"} sub={pricing ? "Evaluate draft quote economics against verified supplier offers." : "Review catalog provenance and inbound quarantine findings."}>
      <AgentConnectionBadge endpoint={`/api/console/operations/${agent}/summary`} />
    </PageHead>
    <div role="tablist" aria-label="Operations sections" className="mb-5 flex flex-wrap gap-2">
      {sections[agent].map(section => <button type="button" role="tab" key={section} aria-selected={tab === section} className={tab === section ? "btn btn-ink" : "btn btn-line"} onClick={() => {setTab(section); setPage(1); setFilter(""); setDataset(undefined);}}>{section}</button>)}
    </div>
    {error && <p role="alert" className="mb-4 text-sm">{error} <button className="btn btn-line" onClick={() => setRevision(current => current + 1)}>Retry</button></p>}
    {notice && <p role="status" className="mb-4 text-sm">{notice}</p>}
    <section role="tabpanel" aria-label={tab}>
    <Panel className="space-y-4 p-5">
      {tab === "Overview" && summary && <><p>Operational state: {summary.status}</p><p>{summary.evaluations} evaluations recorded</p>{!settings && <p>Save an Admin policy in Settings to begin.</p>}{summary.inventory?.code === "NO_VERIFIED_INVENTORY" && <p>Verified supplier inventory is required for quote evaluation.</p>}</>}
      {(tab === "Settings" || tab === "Policy Rules") && summary && <form className="grid max-w-xl gap-3" onSubmit={configure} key={summary.policy?.id}>
        {summary.policy && <p>Current policy version #{summary.policy.id}</p>}
        {pricing ? <>
          <label>Minimum gross margin (%) <input className="field w-full" name="margin" type="number" min="0" max="99.9999" step="0.0001" defaultValue={settings?.minimum_margin} required /></label>
          <label>Low-margin outcome <Outcome name="outcome" initial={settings?.low_margin} /></label>
        </> : <>
          <label>Unverified catalog finding <Outcome name="catalog" initial={settings?.unverified_catalog} allow /></label>
          <label>Inbound quarantine finding <Outcome name="quarantine" initial={settings?.stock_quarantine} allow /></label>
          <label>Internal quote authorization <select className="field w-full" name="quote_authorization" defaultValue={settings?.quote_authorization ?? ""} required>
            <option value="" disabled>Select an outcome</option><option>Allow</option><option>Block</option>
          </select></label>
          {Object.entries(protectedActions).map(([key,label]) => <label key={key}>{label}
            <select className="field w-full" name={key} defaultValue={settings?.protected_actions?.[key] ?? ""}>
              <option value="">Existing workflow controls</option><option>Allow</option><option>Block</option><option>Needs Review</option>
            </select>
          </label>)}
        </>}
        <label>Reason for policy change <input className="field w-full" name="reason" minLength={8} maxLength={500} required /></label>
        <button className="btn btn-line" disabled={busy}>Save policy version</button>
      </form>}
      {tab === "Overview" && !pricing && <button className="btn btn-line" disabled={busy || !summary} onClick={() => void submit("scan", {})}>Scan current records</button>}
      {tab === "Quote Evaluations" && <form className="grid gap-3 sm:grid-cols-2" onSubmit={evaluate}>
        <TextField label={allocations === 1 ? "Approved sourcing shortlist ID (optional)" : "Approved sourcing shortlist ID"} name="shortlist_id" type="number" required={allocations > 1} />
        <div className="flex gap-2"><button type="button" className="btn btn-line" disabled={allocations >= 30} onClick={() => setAllocations(n => n + 1)}>Add allocation</button>
          {allocations > 1 && <button type="button" className="btn btn-line" onClick={() => setAllocations(n => n - 1)}>Remove last allocation</button>}</div>
        {Array.from({length: allocations}, (_, index) => <fieldset key={index} className="grid gap-3 rounded border border-line p-3 sm:col-span-2 sm:grid-cols-2">
          <legend>Allocation {index + 1}</legend>
        <TextField label="Catalog offer ID" name={`${index}:catalog_id`} type="number" required />
        <TextField label="Quantity" name={`${index}:quantity`} required />
        <TextField label="Quantity unit and selling price basis" name={`${index}:unit`} required />
        <TextField label="Unit selling price" name={`${index}:selling_price`} />
        <TextField label="Quote currency" name={`${index}:currency`} required />
        <TextField label="Quote valid until (local time)" name={`${index}:valid_until`} type="datetime-local" required />
        <TextField label="Total freight (quote currency)" name={`${index}:freight`} />
        <TextField label="Freight evidence" name={`${index}:freight_evidence`} />
        <TextField label="Additional charge (quote currency)" name={`${index}:additional`} />
        <TextField label="Additional charge evidence" name={`${index}:additional_evidence`} />
        <TextField label="Exchange rate" name={`${index}:rate`} />
        <TextField label="Source currency" name={`${index}:source_currency`} />
        <TextField label="Exchange rate source" name={`${index}:source`} />
        <TextField label="Rate observed at (local time)" name={`${index}:observed_at`} type="datetime-local" />
        </fieldset>)}
        <button className="btn btn-line" disabled={busy || !summary}>Evaluate quote</button>
      </form>}
      {history && dataset && <>
        {!tab.endsWith("History") && tab !== "Pending Approval" && <label>Outcome <select value={filter} onChange={event => {setFilter(event.target.value); setPage(1);}}><option value="">All</option>{["Allow","Block","Needs Review","Warning"].map(outcome => <option key={outcome}>{outcome}</option>)}</select></label>}
        {rows.length === 0 && <p>No entries on this page.</p>}
        {rows.map(row => <article key={row.id} className="space-y-2 rounded-lg border border-line p-4">
          <h2 className="font-semibold">#{row.id} {row.source_ref ?? row.action} {row.result?.decision}</h2>
          <p className="break-words text-sm text-stone">{row.created_at} · Policy {row.policy_id ?? "pending setup"} {row.correlation_id && `· ${row.correlation_id}`}</p>
          {row.result?.findings.map((finding, index) => <p key={index}>{finding.code.replaceAll("_", " ")} · {finding.outcome} {finding.source_ref} {finding.reasons?.join(". ")}</p>)}
          {row.result?.calculation && <dl className="grid gap-2 sm:grid-cols-2">{Object.entries(row.result.calculation).map(([key, amount]) => <div key={key}><dt>{key.replaceAll("_", " ")}</dt><dd className="break-all font-semibold">{amount ?? "Undefined"}</dd></div>)}</dl>}
          {row.review_action && <p>Review decision {row.review_action}</p>}
          {pricing && tab === "Quote Evaluations" && row.source_ref?.startsWith("shortlist:") && row.result?.decision !== "Block" &&
            <button type="button" className="btn btn-line" disabled={busy} onClick={() => void submit(`evaluations/${row.id}/authorize`, {})}>Authorize internal quote</button>}
          {pricing && tab === "Quote Evaluations" && row.source_ref?.startsWith("shortlist:") && row.result?.decision !== "Block" &&
            <form className="grid gap-2 sm:grid-cols-3" onSubmit={event => {
              event.preventDefault();
              const form = new FormData(event.currentTarget);
              void submit(`evaluations/${row.id}/bind-draft`, {draft_id:Number(form.get("draft_id")), revision:Number(form.get("draft_revision"))});
            }}>
              <TextField label="Email draft ID" name="draft_id" type="number" required />
              <TextField label="Email draft revision" name="draft_revision" type="number" required />
              <button className="btn btn-line" disabled={busy}>Bind exact email revision</button>
            </form>}
          {row.result?.decision === "Needs Review" && !row.review_action && !row.source_ref?.startsWith("quote-authorization:") && <form className="flex flex-wrap gap-2" onSubmit={event => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            void submit(`evaluations/${row.id}/review`, {reason: value(form, "reason"), action: value(form, "action")});
          }}>
            <label>Decision <select name="action"><option>Approve</option><option>Reject</option></select></label>
            <label>Reason <input name="reason" minLength={8} maxLength={500} required /></label>
            <button className="btn btn-line" disabled={busy}>Record decision</button>
          </form>}
        </article>)}
        <div className="flex items-center gap-3"><button className="btn btn-line" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page}</span><button className="btn btn-line" disabled={page * 20 >= dataset.total} onClick={() => setPage(page + 1)}>Next</button></div>
      </>}
    </Panel>
    </section>
  </>;
}

function TextField({label, name, type = "text", required = false}: {label: string; name: string; type?: string; required?: boolean}) {
  return <label>{label}<input className="field w-full" name={name} type={type} required={required} /></label>;
}

function Outcome({ name, initial, allow = false }: { name: string; initial?: string; allow?: boolean }) {
  const options = allow ? ["Allow", "Block", "Needs Review", "Warning"] : ["Block", "Needs Review", "Warning"];
  return <select className="field w-full" name={name} defaultValue={initial ?? ""} required>
    <option value="" disabled>Select an outcome</option>
    {options.map(option => <option key={option}>{option}</option>)}
  </select>;
}
