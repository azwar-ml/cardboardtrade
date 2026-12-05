"use client";

import { useCallback, useEffect, useState } from "react";
import AgentConnectionBadge from "./AgentConnectionBadge";
import { Pill } from "./ui";
import { StatusBadge } from "./workspace";

/*
 * Export Quotations workspace (rebuilt 2026-12-01).
 * Flow: provider (approve) -> freight rate (verify) -> sales quote from an approved shortlist (blockers, approve or reject) -> audit.
 * A sales quote is "Not binding" until the backend reports no blockers AND a human approved it. Nothing here sends anything outside.
 */

const sections = {
  provider: { label: "1. Providers", endpoint: "providers", review: "approve", hint: "Add each freight company once. An admin approves it after checking its evidence." },
  request: { label: "2. Shipment requests", endpoint: "requests", review: null, hint: "Optional. Save a shipment so verified freight quotes can be matched to it." },
  freight: { label: "3. Freight rates", endpoint: "freight", review: "verify", hint: "Record each rate a provider gave. Verify it only when the source evidence is current." },
  sales: { label: "4. Profit & quotations", endpoint: "sales", review: "approve", hint: "Build a sales quote from a verified freight rate and an approved supplier shortlist." },
} as const;
type Kind = keyof typeof sections;
type Entry = {
  id: number; status: string; rate_status?: string; provider_name?: string; verified_quote_ids?: number[];
  payload: Record<string, unknown>; comparison?: Record<string, string | number | null>;
  blockers?: string[]; pricing_approved?: boolean; pilot_enabled?: boolean; pilot_quote_id?: number | null; pilot_can_designate?: boolean;
  history?: { id: number; action: string; reason: string; created_at: string }[];
};
type Failure = { status: number; detail: string };
type Result<T> = { ok: true; data: T } | { ok: false; failure: Failure };
type PolicyInfo = { method: string | null; pending: boolean; method_in_use: string; band_in_use: string[] };
type Shortlist = { id: number; status: string; stale: boolean; buyer_name?: string; delivery_location?: string; allocation_rows?: { product: string | null }[]; payload: { complete?: boolean; quantity?: string; unit?: string } };

function detailText(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => (d && typeof d === "object" && "msg" in d ? `${((d as { loc?: unknown[] }).loc ?? []).slice(1).join(".")}: ${(d as { msg: string }).msg}` : JSON.stringify(d))).join("; ");
  if (detail && typeof detail === "object" && Array.isArray((detail as { blockers?: unknown }).blockers)) return "Blocked: " + ((detail as { blockers: string[] }).blockers).join("; ");
  return JSON.stringify(detail);
}

/** Browser-side counterpart of loadJson: keeps the real status and message so the page can show a proper error with retry. */
async function callJson<T>(path: string, body?: unknown, base = "/api/console/export-quotes/"): Promise<Result<T>> {
  let response: Response;
  try {
    response = await fetch(base + path, { method: body ? "POST" : "GET", headers: body ? { "Content-Type": "application/json" } : undefined, body: body ? JSON.stringify(body) : undefined, cache: "no-store" });
  } catch {
    return { ok: false, failure: { status: 0, detail: "The console could not reach the backend." } };
  }
  let data: unknown = null;
  try { data = await response.json(); } catch { /* not JSON */ }
  if (response.ok) return { ok: true, data: data as T };
  const detail = data && typeof data === "object" && "detail" in data ? detailText((data as { detail: unknown }).detail)
    : data && typeof data === "object" && "error" in data ? String((data as { error: unknown }).error) : `The backend answered with status ${response.status}.`;
  return { ok: false, failure: { status: response.status, detail } };
}

function ErrorBox({ what, failure, onRetry }: { what: string; failure: Failure; onRetry?: () => void }) {
  const help = failure.status === 401 ? "Your session has ended. Sign in again."
    : failure.status === 403 ? "Your role does not allow this. Ask an admin."
    : failure.status === 503 ? "The export-quotes tables are not installed yet. An admin must run the migration (see DEPLOYMENT_HANDOFF.md)."
    : failure.status === 0 ? "Start the backend, then retry." : "";
  return (
    <div role="alert" data-testid="eq-error" className="grid gap-1 rounded-lg border border-[#e3b9a8] bg-[#fdf1ec] p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2"><Pill tone="bad">{failure.status ? `Error ${failure.status}` : "Not reachable"}</Pill><span className="font-medium">{what}</span></div>
      <p className="break-words">{failure.detail}</p>
      {help && <p className="text-stone">{help}</p>}
      {onRetry && <div><button type="button" className="btn btn-line !h-8 text-sm" onClick={onRetry}>Retry</button></div>}
    </div>
  );
}

function label(entry: Entry) {
  // Sales records are named after the supplier quote and shortlist, not the freight forwarder (E2E D7).
  const draft = entry.payload.draft as { shortlist_id?: number; supplier?: { supplier?: string } } | undefined;
  if (draft?.shortlist_id) return `${draft.supplier?.supplier ?? "Supplier"} · shortlist #${draft.shortlist_id}`;
  const shipment = (entry.payload.shipment ?? entry.payload) as Record<string, unknown>;
  return String(entry.provider_name ?? entry.payload.legal_name ?? entry.payload.provider ?? shipment.product ?? "Record");
}
const today = () => new Date().toISOString().slice(0, 10);
const str = (fd: FormData, k: string) => String(fd.get(k) ?? "").trim();
const num = (fd: FormData, k: string) => Number(str(fd, k));
const opt = (fd: FormData, k: string) => (str(fd, k) === "" ? undefined : str(fd, k));
const list = (v: string) => v.split(/[,\n]/).map((x) => x.trim()).filter(Boolean);
const field = "field mt-1 !min-h-[36px] text-sm";

function Field({ name, label: text, type = "text", options, def, required = true, step, span, placeholder }: { name: string; label: string; type?: string; options?: readonly string[] | readonly [string, string][]; def?: string; required?: boolean; step?: string; span?: boolean; placeholder?: string }) {
  return (
    <label className={`block text-[13px] ${span ? "sm:col-span-2" : ""}`}>{text}{!required && <span className="text-stone"> (optional)</span>}
      {options ? (
        <select name={name} defaultValue={def} required={required} className={field}>
          {required && !def && <option value="">Select…</option>}
          {options.map((o) => (Array.isArray(o) ? <option key={o[0]} value={o[0]}>{o[1]}</option> : <option key={String(o)} value={String(o)}>{String(o)}</option>))}
        </select>
      ) : type === "textarea" ? <textarea name={name} defaultValue={def} required={required} placeholder={placeholder} className={field + " min-h-16"} />
        : <input name={name} type={type} step={step} defaultValue={def} required={required} placeholder={placeholder} className={field} />}
    </label>
  );
}

const MODES = ["sea_lcl", "sea_fcl", "air", "express", "inland"] as const;
const INCOTERMS = ["EXW", "FCA", "FOB", "CFR", "CIF", "CPT", "CIP", "DAP", "DPU", "DDP"] as const;

function ShipmentFields({ d = {} }: { d?: Record<string, unknown> }) {
  const v = (k: string) => (d[k] == null ? undefined : String(d[k]));
  return <>
    <Field name="origin" label="Origin" def={v("origin") ?? "Karachi"} />
    <Field name="destination_country" label="Destination country" def={v("destination_country")} />
    <Field name="destination" label="Destination port or city" def={v("destination")} />
    <Field name="delivery_location" label="Delivery location" def={v("delivery_location")} />
    <Field name="named_place" label="Named place (Incoterm)" def={v("named_place")} />
    <Field name="product" label="Product" def={v("product")} />
    <Field name="quantity" label="Quantity (pcs)" type="number" def={v("quantity")} />
    <Field name="cartons" label="Cartons" type="number" def={v("cartons")} />
    <Field name="length_cm" label="Carton length cm" type="number" step="any" def={v("length_cm")} />
    <Field name="width_cm" label="Carton width cm" type="number" step="any" def={v("width_cm")} />
    <Field name="height_cm" label="Carton height cm" type="number" step="any" def={v("height_cm")} />
    <Field name="gross_kg" label="Gross weight kg" type="number" step="any" def={v("gross_kg")} />
    <Field name="shipment_date" label="Shipment date" type="date" def={v("shipment_date")} />
    <Field name="mode" label="Mode" options={MODES} def={v("mode")} />
    <Field name="incoterm" label="Incoterm" options={INCOTERMS} def={v("incoterm")} />
    <Field name="container_type" label="Container type (FCL)" required={false} def={v("container_type")} />
    <Field name="containers" label="Containers (FCL)" type="number" required={false} def={v("containers")} />
  </>;
}
function shipmentFrom(fd: FormData) {
  const s: Record<string, unknown> = {
    origin: str(fd, "origin"), destination_country: str(fd, "destination_country"), destination: str(fd, "destination"), delivery_location: str(fd, "delivery_location"),
    named_place: str(fd, "named_place"), product: str(fd, "product"), quantity: num(fd, "quantity"), cartons: num(fd, "cartons"),
    length_cm: str(fd, "length_cm"), width_cm: str(fd, "width_cm"), height_cm: str(fd, "height_cm"), gross_kg: str(fd, "gross_kg"),
    shipment_date: str(fd, "shipment_date"), mode: str(fd, "mode"), incoterm: str(fd, "incoterm"),
  };
  if (opt(fd, "container_type")) s.container_type = str(fd, "container_type");
  if (opt(fd, "containers")) s.containers = num(fd, "containers");
  return s;
}
function chargesFrom(fd: FormData, name: string) {
  const text = str(fd, name);
  if (!text) return [];
  const parsed = JSON.parse(text);
  if (!Array.isArray(parsed)) throw new Error("Extra charges must be a JSON list.");
  return parsed;
}

export default function ExportQuotes() {
  const [kind, setKind] = useState<Kind>("provider");
  const [entries, setEntries] = useState<Entry[] | null>(null);
  const [loadFailure, setLoadFailure] = useState<Failure | null>(null);
  const [selected, setSelected] = useState<Entry>();
  const [detailFailure, setDetailFailure] = useState<Failure | null>(null);
  const [actionFailure, setActionFailure] = useState<Failure | null>(null);
  const [reason, setReason] = useState("");
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [policy, setPolicy] = useState<PolicyInfo | null>(null);
  const [lookups, setLookups] = useState<{ providers: Entry[]; requests: Entry[]; freight: Entry[]; shortlists: Shortlist[] | null }>({ providers: [], requests: [], freight: [], shortlists: null });
  const [advanced, setAdvanced] = useState("");
  const [prefill, setPrefill] = useState<Record<string, unknown>>({});
  const section = sections[kind];

  const loadList = useCallback(async (k: Kind) => {
    setLoadFailure(null);
    const result = await callJson<{ items: Entry[] }>("records/" + k);
    if (result.ok) setEntries(result.data.items); else { setEntries([]); setLoadFailure(result.failure); }
  }, []);
  useEffect(() => { setEntries(null); void loadList(kind); }, [kind, revision, loadList]);
  useEffect(() => {
    void (async () => {
      const summary = await callJson<{ profit_policy?: PolicyInfo }>("summary");
      if (summary.ok && summary.data.profit_policy) setPolicy(summary.data.profit_policy);
    })();
  }, [revision]);
  useEffect(() => {
    void (async () => {
      const [providers, requests, freight, shortlists] = await Promise.all([
        callJson<{ items: Entry[] }>("records/provider"), callJson<{ items: Entry[] }>("records/request"), callJson<{ items: Entry[] }>("records/freight"),
        callJson<{ items: Shortlist[] }>("shortlists", undefined, "/api/console/buyer-matching/"),
      ]);
      setLookups({ providers: providers.ok ? providers.data.items : [], requests: requests.ok ? requests.data.items : [], freight: freight.ok ? freight.data.items : [], shortlists: shortlists.ok ? shortlists.data.items : null });
    })();
  }, [revision]);

  async function open(id: number, k: Kind = kind) {
    setDetailFailure(null);
    const result = await callJson<Entry>(`records/${k}/${id}`);
    if (result.ok) setSelected(result.data); else setDetailFailure(result.failure);
  }
  async function submit(build: () => unknown) {
    setBusy(true); setActionFailure(null);
    try {
      const result = await callJson<Entry>(section.endpoint, build());
      if (!result.ok) { setActionFailure(result.failure); return; }
      setRevision((n) => n + 1);
      await open(result.data.id);
    } catch (problem) {
      setActionFailure({ status: 0, detail: problem instanceof Error ? problem.message : String(problem) });
    } finally { setBusy(false); }
  }
  async function review(action: string) {
    if (!selected) return;
    setBusy(true); setActionFailure(null);
    const result = await callJson<Entry>(`records/${kind}/${selected.id}/review`, { action, reason });
    setBusy(false);
    if (!result.ok) { setActionFailure(result.failure); await open(selected.id); return; }
    setReason(""); setSelected(result.data); setRevision((n) => n + 1);
  }
  async function uploadSource(id: number, file: File) {
    setBusy(true); setActionFailure(null);
    try {
      const body = new FormData();
      body.set("file", file);
      const response = await fetch(`/api/console/export-quotes/records/${kind}/${id}/source`, { method: "POST", body });
      const data = await response.json();
      if (response.ok) { setSelected(data as Entry); setRevision((n) => n + 1); }
      else setActionFailure({ status: response.status, detail: detailText(data.detail) });
    } catch (problem) {
      setActionFailure({ status: 0, detail: problem instanceof Error ? problem.message : String(problem) });
    } finally { setBusy(false); }
  }

  async function designatePilot(id: number) {
    setBusy(true); setActionFailure(null);
    try {
      const result = await callJson<Entry>(`pilot/${id}`, {});
      if (result.ok) { setSelected(result.data); setRevision((n) => n + 1); }
      else setActionFailure(result.failure);
    } finally { setBusy(false); }
  }
  const switchKind = (k: Kind) => { if (k === kind) return; setKind(k); setSelected(undefined); setActionFailure(null); setDetailFailure(null); setReason(""); setPrefill({}); };

  const providerOptions = lookups.providers.map((p) => [String(p.id), `#${p.id} ${label(p)} · ${p.status}`] as [string, string]);
  const freightOptions = lookups.freight.map((f) => [String(f.id), `#${f.id} ${label(f)} → ${String((f.payload.shipment as Record<string, unknown>)?.delivery_location ?? "")} · ${f.rate_status ?? f.status}`] as [string, string]);
  const usableShortlists = lookups.shortlists?.filter((s) => s.status === "Approved" && !s.stale && s.payload.complete) ?? [];
  const shortlistOptions = usableShortlists.map((s): [string, string] => {
    const products = [...new Set((s.allocation_rows ?? []).map((row) => row.product).filter(Boolean))];
    const label = [`#${s.id} ${s.buyer_name ?? ""}`, products.join(", "), `${s.payload.quantity ?? ""} ${s.payload.unit ?? ""}`.trim(), s.delivery_location];
    return [String(s.id), label.filter(Boolean).join(" · ")];
  });
  const sourceFile = selected?.payload.source_file as { name: string } | undefined;
  const amounts = selected?.payload.amounts as Record<string, string> | undefined;
  const draft = selected?.payload.draft as { currency: string; margin: string; method: string } | undefined;
  const blocked = kind === "sales" && !!selected && (!!selected.blockers?.length || selected.status !== "Approved");
  const approveBlocked = kind === "sales" && !!selected?.blockers?.length;
  const sub = "mt-3 rounded-lg border border-line p-4";

  return <section className="space-y-4 rounded-xl border border-line bg-paper p-4 sm:p-5" data-testid="export-quotes">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="text-xl font-semibold">Freight Intelligence & Export Quotations</h2>
      <AgentConnectionBadge endpoint="/api/console/export-quotes/summary" />
    </div>
    <p data-testid="eq-policy" className="rounded-[6px] border border-line bg-bone px-3 py-2 text-[13px] text-stone">
      {policy
        ? `${policy.pending ? "Pricing policy pending owner decision (OQ-047): " : "Pricing policy: "}${policy.method_in_use === "gross_margin" ? "gross margin, price = cost ÷ (1 − m)" : "markup, price = cost × (1 + m)"}, band ${policy.band_in_use[0]}–${policy.band_in_use[1]}%.`
        : "Pricing policy: not loaded."}
      {" "}Quotes built here are internal and <strong>not binding</strong> until every blocker is cleared and an admin approves them. Nothing is sent to a buyer from this screen.
    </p>
    <div className="flex flex-wrap gap-2" role="group" aria-label="Export quotation sections">
      {(Object.keys(sections) as Kind[]).map((key) => <button key={key} type="button" aria-pressed={key === kind} className={key === kind ? "btn btn-ink" : "btn btn-line"} onClick={() => switchKind(key)}>{sections[key].label}</button>)}
    </div>
    <p className="text-sm text-stone">{section.hint}</p>
    {actionFailure && <ErrorBox what="That action did not go through" failure={actionFailure} />}

    <div className="grid gap-4 lg:grid-cols-2">
      <div className="min-w-0 space-y-4">
        {loadFailure ? <ErrorBox what={`${section.label.slice(3)} could not be loaded`} failure={loadFailure} onRetry={() => void loadList(kind)} />
          : entries == null ? <p className="text-sm text-stone">Loading…</p>
          : entries.length === 0 ? <p data-testid="eq-empty" className="rounded-lg border border-dashed border-line p-4 text-sm text-stone">No {section.label.slice(3).toLowerCase()} yet. Use the form below to add the first one.</p>
          : <ul className="divide-y divide-line rounded-lg border border-line">
            {entries.map((entry) => <li key={entry.id}><button type="button" aria-current={selected?.id === entry.id} className={`w-full px-3 py-2 text-left text-sm hover:bg-bone ${selected?.id === entry.id ? "bg-bone" : ""}`} onClick={() => void open(entry.id)}>
              <span className="flex flex-wrap items-center gap-2">#{entry.id} {label(entry)} <StatusBadge status={entry.rate_status ?? entry.status} />
                {kind === "sales" && (entry.blockers?.length ? <Pill tone="bad">Not binding — blockers</Pill> : entry.status === "Approved" ? <Pill tone="good">Approved (internal)</Pill> : <Pill tone="warn">Not binding</Pill>)}</span>
              {entry.comparison && <span className="block text-xs text-stone">{String(entry.payload.currency)} {entry.comparison.per_kg}/kg · {entry.comparison.per_ton}/t · {entry.comparison.per_cbm}/CBM{entry.comparison.per_container != null && ` · ${entry.comparison.per_container}/container`}</span>}
            </button></li>)}
          </ul>}

        <form key={kind + JSON.stringify(prefill)} className={sub + " grid gap-3 sm:grid-cols-2"} data-testid={`eq-form-${kind}`} onSubmit={(event) => {
          event.preventDefault();
          const fd = new FormData(event.currentTarget);
          void submit(() => {
            if (kind === "provider") return { legal_name: str(fd, "legal_name"), website: str(fd, "website"), services: list(str(fd, "services")), routes: list(str(fd, "routes")), evidence: str(fd, "evidence"), quotation_method: str(fd, "quotation_method") };
            if (kind === "request") return shipmentFrom(fd);
            if (kind === "freight") {
              const body: Record<string, unknown> = { provider_id: num(fd, "provider_id"), shipment: shipmentFrom(fd), basis: str(fd, "basis"), rate: str(fd, "rate"), currency: str(fd, "currency"), source_kind: str(fd, "source_kind"), source: str(fd, "source"), quoted_at: str(fd, "quoted_at"), valid_until: str(fd, "valid_until"), freight_payer: str(fd, "freight_payer"), charges: chargesFrom(fd, "charges") };
              if (opt(fd, "volumetric_divisor")) body.volumetric_divisor = str(fd, "volumetric_divisor");
              if (opt(fd, "minimum_billable_units")) body.minimum_billable_units = str(fd, "minimum_billable_units");
              return body;
            }
            const body: Record<string, unknown> = {
              shortlist_id: num(fd, "shortlist_id"), freight_id: num(fd, "freight_id"), currency: str(fd, "currency"), margin: str(fd, "margin"),
              supplier: { supplier: str(fd, "supplier"), source: str(fd, "supplier_source"), currency: str(fd, "supplier_currency"), unit_price: str(fd, "unit_price"), moq: num(fd, "moq"), valid_until: str(fd, "supplier_valid_until") },
              additional_charges: chargesFrom(fd, "additional_charges"), missing_costs: list(str(fd, "missing_costs")),
            };
            if (opt(fd, "method")) body.method = str(fd, "method");
            if (opt(fd, "fx_rate")) body.fx = { usd_to_pkr: str(fd, "fx_rate"), source: str(fd, "fx_source"), observed_on: str(fd, "fx_observed"), valid_until: str(fd, "fx_valid") };
            return body;
          });
        }}>
          <h3 className="font-medium sm:col-span-2">Add {section.label.slice(3).toLowerCase().replace(/s$/, "")}</h3>
          {kind === "provider" && <>
            <Field name="legal_name" label="Legal name" /><Field name="website" label="Website" type="url" placeholder="https://" />
            <Field name="services" label="Services (comma separated)" /><Field name="routes" label="Routes (comma separated)" />
            <Field name="evidence" label="Evidence of existence" span /><Field name="quotation_method" label="How they quote" span />
          </>}
          {kind === "request" && <ShipmentFields />}
          {kind === "freight" && <>
            <Field name="provider_id" label="Provider" options={providerOptions} span />
            {lookups.requests.length > 0 && <label className="block text-[13px] sm:col-span-2">Copy shipment from a saved request (optional)
              <select className={field} defaultValue="" onChange={(e) => { const r = lookups.requests.find((x) => String(x.id) === e.target.value); setPrefill(r ? r.payload : {}); }}>
                <option value="">Do not copy</option>{lookups.requests.map((r) => <option key={r.id} value={r.id}>#{r.id} {label(r)}</option>)}
              </select></label>}
            <ShipmentFields d={prefill} />
            <Field name="basis" label="Rate basis" options={["cbm", "weight_measure", "container", "actual_kg", "chargeable_kg", "metric_ton", "route"]} />
            <Field name="rate" label="Rate per unit" type="number" step="any" />
            <Field name="currency" label="Currency" options={["USD", "PKR"]} def="USD" />
            <Field name="freight_payer" label="Freight paid by" options={["seller", "buyer"]} />
            <Field name="source_kind" label="Source" options={["provider_quoted", "published", "approved_integration", "official_api", "estimated"]} />
            <Field name="source" label="Source evidence (reference)" />
            <Field name="quoted_at" label="Quoted on" type="date" def={today()} /><Field name="valid_until" label="Valid until" type="date" />
            <Field name="volumetric_divisor" label="Volumetric divisor (chargeable kg)" type="number" step="any" required={false} />
            <Field name="minimum_billable_units" label="Minimum billable units" type="number" step="any" required={false} />
            <Field name="charges" label="Extra charges (JSON list)" type="textarea" required={false} span placeholder='[{"key":"thc","description":"Terminal handling","category":"origin_handling","payer":"seller","amount":"50"}]' />
          </>}
          {kind === "sales" && <>
            <Field name="shortlist_id" label="Approved supplier shortlist" span
              options={lookups.shortlists ? shortlistOptions : undefined} type="number" />
            {lookups.shortlists && usableShortlists.length === 0 && <p className="text-[13px] text-[#8a3a1b] sm:col-span-2">No approved, current and complete shortlist exists yet. Approve one in Buyer Matching first; a quote cannot be saved without it.</p>}
            <Field name="freight_id" label="Freight quote (verify it first)" options={freightOptions} span />
            <p className="text-[13px] text-stone sm:col-span-2">Use the shortlisted product. For door-to-door quotes, use the reviewed delivery point for both the freight delivery location and the Incoterm named place. Enter the shortlist’s verified supplier price per piece in its original currency.</p>
            <Field name="supplier" label="Supplier (must match the shortlist)" /><Field name="supplier_source" label="Supplier quotation reference" />
            <Field name="supplier_currency" label="Supplier currency" options={["USD", "PKR"]} def="USD" /><Field name="unit_price" label="Supplier unit price" type="number" step="any" />
            <Field name="moq" label="Supplier MOQ" type="number" /><Field name="supplier_valid_until" label="Supplier quote valid until" type="date" />
            <Field name="currency" label="Quote currency" options={["USD", "PKR"]} def="USD" />
            <Field name="margin" label={`Profit % (allowed ${policy ? `${policy.band_in_use[0]}–${policy.band_in_use[1]}` : "7–12"})`} type="number" step="0.01" />
            <Field name="method" label="Method" required={false} options={[["", `Policy default (${policy ? policy.method_in_use.replace("_", " ") : "gross margin"})`], ["gross_margin", "Gross margin: cost ÷ (1 − m)"], ["markup", "Markup: cost × (1 + m)"]]} def="" />
            <Field name="missing_costs" label="Costs not known yet (one per line, they block approval)" type="textarea" required={false} span />
            <Field name="additional_charges" label="Extra charges (JSON list, e.g. insurance for CIF)" type="textarea" required={false} span />
            <details className="sm:col-span-2"><summary className="cursor-pointer text-[13px] underline">Exchange rate (needed only when currencies differ)</summary>
              <div className="mt-2 grid gap-3 sm:grid-cols-2">
                <Field name="fx_rate" label="PKR per 1 USD" type="number" step="any" required={false} /><Field name="fx_source" label="Rate source" required={false} />
                <Field name="fx_observed" label="Observed on" type="date" required={false} /><Field name="fx_valid" label="Valid until" type="date" required={false} />
              </div></details>
          </>}
          <div className="sm:col-span-2"><button disabled={busy} className="btn btn-ink">Save for review</button></div>
        </form>

        <details className="text-sm"><summary className="cursor-pointer underline">Advanced: import a record as JSON</summary>
          <form className="mt-2 space-y-2" onSubmit={(event) => { event.preventDefault(); void submit(() => { const parsed = JSON.parse(advanced); if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("Enter one JSON object."); return parsed; }); }}>
            <textarea required className="field min-h-24 font-mono text-xs" value={advanced} onChange={(e) => setAdvanced(e.target.value)} aria-label="Record as JSON" />
            <button disabled={busy} className="btn btn-line">Save JSON for review</button>
          </form></details>
      </div>

      <div className="min-w-0">
        {detailFailure && <ErrorBox what="This record could not be opened" failure={detailFailure} onRetry={() => selected && void open(selected.id)} />}
        {!selected && !detailFailure && <p className="rounded-lg border border-dashed border-line p-4 text-sm text-stone">Select a record to see its details, blockers and history.</p>}
        {selected && <div className="space-y-3 rounded-lg border border-line p-4" data-testid="eq-detail">
          <h3 className="flex flex-wrap items-center gap-2 font-semibold">#{selected.id} {label(selected)} <StatusBadge status={selected.rate_status ?? selected.status} /></h3>
          {kind === "sales" && (blocked
            ? <p data-testid="eq-not-binding" role="status" className="rounded-[6px] border border-[#e3b9a8] bg-[#fdf1ec] px-3 py-2 text-sm font-medium text-[#8a3a1b]">Not binding{selected.blockers?.length ? " — blockers" : " — awaiting approval"}. This quotation must not be sent or promised to a buyer.</p>
            : <p data-testid="eq-approved" className="rounded-[6px] border border-line bg-bone px-3 py-2 text-sm">Approved internally. No blockers. It is still an internal record; nothing was sent.</p>)}
          {(kind === "freight" || kind === "sales") && (sourceFile
            ? <a className="text-sm underline" href={`/api/console/export-quotes/records/${kind}/${selected.id}/source`}>Download {sourceFile.name}</a>
            : selected.status === "Pending review" && <label className="block text-sm">
                {kind === "freight" ? "Attach original freight quote" : "Attach original supplier quote"}
                <input className="field" type="file" accept=".pdf,.xlsx,.csv" disabled={busy} onChange={(event) => {
                  const file = event.target.files?.[0];
                  if (file) void uploadSource(selected.id, file);
                }} />
              </label>)}
          {selected.pilot_enabled && selected.pilot_quote_id === selected.id && <p role="status">
            {selected.status === "Rejected" ? "Pilot draft rejected. Open an eligible replacement draft." : "This is the designated pilot quote."}
          </p>}
          {selected.pilot_can_designate && <button type="button" className="btn btn-line" disabled={busy}
            onClick={() => void designatePilot(selected.id)}>
            {selected.pilot_quote_id == null ? "Designate as pilot quote" : "Replace rejected pilot draft"}
          </button>}
          {!!selected.blockers?.length && <div data-testid="eq-blockers"><p className="text-sm font-medium">Blockers ({selected.blockers.length})</p>
            <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm text-[#8a3a1b]">{selected.blockers.map((b, i) => <li key={i}>{b === "QUOTE_REQUIRED" ? "QUOTE_REQUIRED: the freight quote is not verified, is expired, or its provider is not approved" : b}</li>)}</ul></div>}
          {kind === "freight" && selected.comparison && <p className="text-sm text-stone">Freight total {String(selected.payload.currency)} {selected.comparison.total} · {selected.comparison.per_cbm}/CBM · {selected.comparison.per_kg}/kg. Valid until {String(selected.payload.valid_until)}.</p>}
          {amounts && draft && <dl className="grid grid-cols-2 gap-2 rounded bg-bone p-3 text-sm">
            <dt>{draft.method === "markup" ? "Markup" : "Gross margin"}</dt><dd>{draft.margin}%</dd>
            {Object.entries({ product_subtotal: "Product subtotal", seller_freight: "Seller freight", additional: "Other seller costs", total_seller_cost: "Total seller cost", gross_profit: "Gross profit", selling_price: "Calculated selling price", price_per_unit: "Price per unit" }).map(([key, title]) =>
              <div className="contents" key={key}><dt>{title}</dt><dd className="tabular-nums">{draft.currency} {amounts[key]}</dd></div>)}
          </dl>}
          <details><summary className="cursor-pointer text-sm underline">Full record data</summary>
            <pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap break-all rounded bg-bone p-3 text-xs">{JSON.stringify({ ...selected.payload, comparison: selected.comparison, verified_quote_ids: selected.verified_quote_ids }, null, 2)}</pre></details>
          {section.review && selected.status !== "Rejected" && <div className="space-y-2">
            <label className="block text-sm">Review reason (required)<input className={field} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
            <div className="flex flex-wrap gap-2">
              <button type="button" data-testid="eq-approve" disabled={busy || !reason.trim() || approveBlocked} className="btn btn-ink capitalize" title={approveBlocked ? "Clear every blocker first" : undefined} onClick={() => void review(section.review!)}>{section.review}</button>
              <button type="button" data-testid="eq-reject" disabled={busy || !reason.trim()} className="btn btn-line" onClick={() => void review("reject")}>Reject</button>
            </div>
            {approveBlocked && <p className="text-[12px] text-stone">Approve is off while blockers exist. You can still reject with a reason.</p>}
          </div>}
          <div><p className="text-sm font-medium">Audit history</p>
            {selected.history?.length ? <ul className="mt-1 space-y-1 text-xs text-stone" data-testid="eq-history">{selected.history.map((e) => <li key={e.id}>{e.created_at} · <span className="text-ink">{e.action}</span> · {e.reason}</li>)}</ul> : <p className="text-xs text-stone">No history loaded.</p>}</div>
        </div>}
      </div>
    </div>
  </section>;
}
