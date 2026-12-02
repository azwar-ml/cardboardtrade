import Link from "next/link";
import { revalidatePath } from "next/cache";
import { db } from "@/lib/trade/db";
import { requireUser } from "@/lib/trade/auth";
import { redirect } from "next/navigation";
import { recordVersion, saveLegacy } from "@/lib/trade/legacy-actions";
import { CBM_PER_40HC } from "@/lib/trade/catalog";
import { inlandRate, pcsPer40, pricingSettings, quote, usd } from "@/lib/trade/pricing";
import { PageHead, Panel, Td, Th } from "@/components/console/ui";
import PricingNotes from "@/components/console/PricingNotes";
import ProfitPolicyForm from "@/components/console/ProfitPolicyForm";
import { CFR_ESTIMATE_LABEL } from "@/lib/trade/pricing";

export const metadata = { title: "Pricing & Freight" };

const keys = ["fx_pkr_per_usd", "margin_pct", "fob_usd_per_cbm", "min_margin_usd_per_pc"] as const;

async function saveSettings(version: string, fd: FormData) {
  "use server";
  await requireUser("admin");
  const settings = Object.fromEntries(keys.map(key => [key, fd.get(key) || null]));
  const error = await saveLegacy("pricing", {version, ...settings});
  revalidatePath("/console/admin/pricing");
  redirect(`/console/admin/pricing?${error ? "saveError=" + encodeURIComponent(error) : "saved=1"}`);
}
async function saveLanes(version: string, codes: string[], cities: string[], fd: FormData) {
  "use server";
  await requireUser("admin");
  const active = new Set(fd.getAll("active").map(String));
  const lanes = codes.map(code => ({code, rate:fd.get(`rate:${code}`) || null,
    transit_days:fd.get(`transit:${code}`) || null, active:active.has(code)}));
  const origins = cities.map(city => ({city, rate:fd.get(`inland:${city}`) || null}));
  const error = await saveLegacy("freight", {version, lanes, origins});
  revalidatePath("/console/admin/pricing");
  redirect(`/console/admin/pricing?${error ? "saveError=" + encodeURIComponent(error) : "saved=1"}`);
}

export default async function Pricing({searchParams}: {searchParams: Promise<{saveError?: string; saved?: string}>}) {
  await requireUser("admin");
  const s = pricingSettings();
  const lanes = db().prepare("SELECT * FROM freight_lanes ORDER BY region, port").all() as { code: string; port: string; country: string; region: string; rate_40hc_usd: number; transit_days: number; active: number }[];
  const origins = db().prepare("SELECT * FROM origins ORDER BY inland_usd_per_cbm").all() as { city: string; inland_usd_per_cbm: number }[];
  const {saveError,saved} = await searchParams;
  const pricingRows = db().prepare("SELECT key,value FROM settings WHERE key IN (?,?,?,?) ORDER BY key").raw().all(...keys);
  const freightRows = db().prepare("SELECT code,CAST(rate_40hc_usd AS TEXT),transit_days,active FROM freight_lanes ORDER BY code").raw().all();
  const originRows = db().prepare("SELECT city,CAST(inland_usd_per_cbm AS TEXT) FROM origins ORDER BY city").raw().all();
  const ex = db().prepare("SELECT i.*, v.name vendor FROM items i JOIN vendors v ON v.id = i.vendor_id WHERE i.status='online' AND i.line='TV Box' ORDER BY i.length_mm DESC LIMIT 1").get() as { ref: string; description: string; price_pkr: number; cbm_per_1000: number; location: string; vendor: string } | undefined;
  const exQ = ex ? quote(ex, "AEJEA", s) : null;
  const num = (name: string, v: number, step = "any") => <input name={name} type="number" step={step} defaultValue={v} className="field !min-h-[34px] !w-24 !py-1 text-right text-sm tabular-nums" />;
  return (
    <>
      {saveError && <p role="alert">{saveError}</p>}{saved && <p role="status">Pricing and freight settings saved.</p>}
      <PageHead title="Pricing & Freight" sub="Review legacy pricing defaults and freight lanes." />
      <PricingNotes cfr volume settingsLink={false} />
      <Link href="/console/admin/agents/buyer-discovery?tab=Export%20Quotations" className="btn btn-line mb-4">
        Manage shipment-specific export quotations
      </Link>
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[1fr_1.2fr]">
        <div className="min-w-0 space-y-6">
          <Panel className="p-5">
            <p className="font-medium">Price build-up per piece</p>
            <ol className="mt-3 space-y-1.5 text-sm text-stone">
              <li><span className="text-ink">EXW</span> = vendor price (PKR) ÷ FX</li>
              <li><span className="text-ink">FOB Karachi</span> = EXW + CBM/pc × (inland from city + port charges)</li>
              <li><span className="text-ink">CFR port</span> = FOB + CBM/pc × (40HC ocean rate ÷ {CBM_PER_40HC} CBM) <span className="text-[#8a3a1b]">(estimate: the freight rates below are not confirmed)</span></li>
              <li><span className="text-ink">Offer</span> = {s.profitMethod === "gross_margin" ? "cost ÷ (1 − margin)" : "cost × (1 + margin)"}, never less than cost + minimum margin</li>
            </ol>
            <p className="mt-3 text-[12px] text-stone">CBM per piece comes from the vendor&apos;s bundle size and count, or is estimated from the knocked-down carton (blank area × ply thickness × 1.18 packing).</p>
          </Panel>
          <Panel className="p-5">
            <ProfitPolicyForm marginPct={s.marginPct} settingsConflict={!!s.policy.settingsConflict} />
          </Panel>
          <Panel className="p-5">
            <form action={saveSettings.bind(null,recordVersion(pricingRows))} className="space-y-3">
              <p className="font-medium">Settings</p>
              {[["fx_pkr_per_usd", "PKR per USD", s.fxPkrPerUsd], ["margin_pct", "Margin %", s.marginPct], ["fob_usd_per_cbm", "Karachi port & docs, USD per CBM", s.fobUsdPerCbm], ["min_margin_usd_per_pc", "Minimum margin, USD per piece", s.minMarginUsdPerPc]].map(([k, l, v]) => (
                <label key={String(k)} className="flex items-center justify-between gap-4 border-b border-line/70 pb-2 text-sm">{l}{num(String(k), Number(v))}</label>
              ))}
              <button className="btn btn-ink !h-10">Save settings</button>
            </form>
          </Panel>
          {ex && exQ && (
            <Panel className="p-5">
              <p className="font-medium">Worked example</p>
              <p className="mt-1 text-sm text-stone">{ex.ref} · {ex.description} · {ex.vendor} ({ex.location}) → Jebel Ali</p>
              <dl className="mt-3 space-y-1.5 text-sm tabular-nums">
                {[["Vendor price", `Rs ${ex.price_pkr.toFixed(1)}`], ["EXW", usd(exQ.exwUsd)], ["CBM per piece", (ex.cbm_per_1000 / 1000).toFixed(4)], [`Inland ${ex.location}→Karachi + port`, usd(exQ.fobUsd - exQ.exwUsd)], ["FOB Karachi", usd(exQ.fobUsd)], ["Ocean freight share", usd(exQ.freightUsdPerPc)], [`${CFR_ESTIMATE_LABEL.replace("CFR", "CFR Jebel Ali")} cost`, usd(exQ.cfrUsd)], [`Offer ${s.profitMethod === "gross_margin" ? "gross margin" : "markup"} ${s.marginPct}%`, usd(exQ.offerCfr)], ["Pieces per 40HC", pcsPer40(ex.cbm_per_1000).toLocaleString("en-US")]].map(([k, v]) => (
                  <div key={String(k)} className="flex justify-between border-b border-line/60 pb-1.5"><dt className="text-stone">{k}</dt><dd className="font-medium">{v}</dd></div>
                ))}
              </dl>
              <p className="mt-2 text-[12px] text-stone">Inland rate for {ex.location}: ${inlandRate(ex.location)}/CBM.</p>
            </Panel>
          )}
        </div>
        <form action={saveLanes.bind(null,recordVersion([freightRows,originRows]),lanes.map(row => row.code),origins.map(row => row.city))} className="min-w-0 space-y-6">
          <Panel className="overflow-x-auto">
            <p className="border-b border-line px-4 py-3 font-medium">Ocean freight from Karachi (40ft HC)</p>
            <table className="w-full"><thead><tr><Th>On</Th><Th>Port</Th><Th>Region</Th><Th className="text-right">USD / 40HC</Th><Th className="text-right">USD / CBM</Th><Th className="text-right">Transit days</Th></tr></thead>
              <tbody>{lanes.map((l) => (
                <tr key={l.code}><Td><input type="checkbox" name="active" value={l.code} defaultChecked={!!l.active} className="accent-accent" /></Td><Td>{l.port}<span className="block text-[12px] text-stone">{l.country} · {l.code}</span></Td><Td>{l.region}</Td>
                  <Td className="text-right">{num(`rate:${l.code}`, l.rate_40hc_usd)}</Td><Td className="text-right tabular-nums text-stone">{(l.rate_40hc_usd / CBM_PER_40HC).toFixed(1)}</Td><Td className="text-right">{num(`transit:${l.code}`, l.transit_days, "1")}</Td></tr>))}</tbody></table>
          </Panel>
          <Panel className="overflow-x-auto">
            <p className="border-b border-line px-4 py-3 font-medium">Inland freight to Karachi port</p>
            <table className="w-full"><thead><tr><Th>Pick-up city</Th><Th className="text-right">USD / CBM</Th></tr></thead>
              <tbody>{origins.map((o) => <tr key={o.city}><Td>{o.city}</Td><Td className="text-right">{num(`inland:${o.city}`, o.inland_usd_per_cbm)}</Td></tr>)}</tbody></table>
          </Panel>
          <button className="btn btn-ink">Save freight rates</button>
        </form>
      </div>
    </>
  );
}
