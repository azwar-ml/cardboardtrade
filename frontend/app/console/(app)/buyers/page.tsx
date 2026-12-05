import Link from "next/link";
import { redirect } from "next/navigation";
import { requireUser } from "@/lib/trade/auth";
import { saveLegacy } from "@/lib/trade/legacy-actions";
import { lanes } from "@/lib/trade/pricing";
import { PageHead, Panel, Pill, Td, Th, fmtDate } from "@/components/console/ui";
import { EmptyState, FilterBar, FilterField, Pagination, StatusBadge, SummaryStrip, inputClass } from "@/components/console/workspace";
import { loadDirectory, SORTS, type DirRow } from "./data";

export const metadata = { title: "Buyers" };

/** Packaging product families a buyer can be interested in (replaces the old demo product list on the Add buyer form). */
const BUYER_FAMILIES = ["Corrugated cartons / RSC", "Mailer boxes", "Folding cartons", "Duplex board boxes", "Die-cut boxes", "Trays and dividers", "Other"];

async function addBuyer(fd: FormData) {
  "use server";
  await requireUser("admin");
  const field = (name: string) => String(fd.get(name) ?? "").trim() || null;
  const error = await saveLegacy("buyers", {name:field("name"),country:field("country"),city:field("city"),port_code:field("port"),industry:field("industry"),
    interests:fd.getAll("interests").map(String),choice_pref:field("choice") || "mixed",
    min_order_pcs:field("min"),incoterm:field("incoterm") || "CFR",
    contact:{name:field("contact"),title:field("title"),email:field("email"),
      language:field("lang") || "EN",register:field("register") || "Formal"}});
  redirect(`/console/buyers?${error ? "add=1&saveError=" + encodeURIComponent(error) : "saved=1"}`);
}

const PAGE = 25;
type Params = { q?: string; country?: string; elig?: string; status?: string; source?: string; sort?: string; dir?: string; page?: string; add?: string; saveError?: string; saved?: string };

export default async function Buyers({ searchParams }: { searchParams: Promise<Params> }) {
  const user = await requireUser("buyerWork");
  const f = await searchParams;
  const all = loadDirectory();
  const countries = [...new Set(all.map((r) => r.country).filter(Boolean))].sort();
  const q = (f.q ?? "").trim().toLowerCase();
  let rows = all.filter((r) =>
    (!q || (r.name + " " + r.country + " " + (r.city ?? "") + " " + (r.industry ?? "")).toLowerCase().includes(q)) &&
    (!f.country || r.country === f.country) &&
    (!f.status || r.status === f.status) &&
    (!f.source || r.source === f.source) &&
    (!f.elig || (f.elig === "eligible" ? r.eligibility.allowed : f.elig === "blocked" ? !r.eligibility.allowed : r.eligibility.kind === f.elig)));
  const sort = (SORTS as readonly string[]).includes(f.sort ?? "") ? (f.sort as keyof DirRow) : "name";
  const dir = f.dir === "desc" ? -1 : 1;
  rows = [...rows].sort((a, b) => {
    const x = a[sort] ?? "", y = b[sort] ?? "";
    return (typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y))) * dir;
  });
  const total = rows.length;
  const page = Math.max(1, Number(f.page) || 1);
  const view = rows.slice((page - 1) * PAGE, page * PAGE);
  const keep = { q: f.q, country: f.country, elig: f.elig, status: f.status, source: f.source, sort: f.sort, dir: f.dir };
  const sortHref = (key: string) => { const p = new URLSearchParams(); for (const [k, v] of Object.entries(keep)) if (v && k !== "sort" && k !== "dir") p.set(k, v); p.set("sort", key); p.set("dir", sort === key && dir === 1 ? "desc" : "asc"); return `?${p}`; };
  const head = (label: string, key: string) => <Th><Link href={sortHref(key)} className="hover:underline" prefetch={false}>{label}{sort === key ? (dir === 1 ? " ↑" : " ↓") : ""}</Link></Th>;
  return (
    <>
      {f.saveError && <p role="alert">{f.saveError}</p>}{f.saved && <p role="status">Record added.</p>}
      <PageHead title="Buyers" sub="Buyer companies, with the market-eligibility result for each. Demo buyers are fictional and use example.com addresses.">{user.role === "admin" && <Link href="?add=1" className="btn btn-ink !h-10">Add buyer</Link>}</PageHead>
      <SummaryStrip items={[
        { label: "Buyers", value: all.length },
        { label: "Eligible", value: all.filter((r) => r.eligibility.allowed).length, href: "?elig=eligible" },
        { label: "Outside target markets", value: all.filter((r) => r.eligibility.kind === "outside").length, href: "?elig=outside" },
        { label: "Country unknown", value: all.filter((r) => r.eligibility.kind === "unknown").length, href: "?elig=unknown" },
        { label: "With enquiries", value: all.filter((r) => r.enquiries > 0).length },
        { label: "With RFQs", value: all.filter((r) => r.rfqs > 0).length },
      ]} />
      {f.add && user.role === "admin" && (
        <Panel className="mb-4 p-5">
          <form action={addBuyer} className="grid gap-3 md:grid-cols-4">
            <div className="md:col-span-2"><label className="field-label">Company</label><input name="name" required className="field" /></div>
            <div><label htmlFor="buyer-country" className="field-label">Country</label><input id="buyer-country" name="country" required maxLength={200} autoComplete="country-name" className="field" /></div>
            <div><label htmlFor="buyer-port" className="field-label">Destination port (optional)</label><select id="buyer-port" name="port" className="field"><option value="">No port selected</option>{lanes().map((l) => <option key={l.code} value={l.code}>{l.port}, {l.country}</option>)}</select></div>
            <div><label className="field-label">City</label><input name="city" className="field" /></div>
            <div><label className="field-label">Industry</label><input name="industry" className="field" /></div>
            <div><label className="field-label">Choice</label><select name="choice" className="field"><option value="mixed">Any choice</option><option value="1st">1st only</option><option value="2nd">2nd only</option></select></div>
            <div><label className="field-label">Min lot (pcs)</label><input name="min" type="number" className="field" /></div>
            <div><label className="field-label">Incoterm</label><select name="incoterm" className="field"><option>CFR</option><option>FOB</option></select></div>
            <div><label className="field-label">Contact name</label><input name="contact" required className="field" /></div>
            <div><label className="field-label">Title</label><select name="title" className="field"><option value="">—</option><option>Mr.</option><option>Ms.</option></select></div>
            <div><label className="field-label">Email</label><input name="email" type="email" required className="field" /></div>
            <div className="grid grid-cols-2 gap-2"><div><label className="field-label">Language</label><select name="lang" className="field">{["EN", "DE", "FR", "AR"].map((l) => <option key={l}>{l}</option>)}</select></div><div><label className="field-label">Register</label><select name="register" className="field"><option>Formal</option><option>Informal</option></select></div></div>
            <fieldset className="md:col-span-4"><legend className="field-label">Buys</legend><div className="flex flex-wrap gap-2">{BUYER_FAMILIES.map((l) => <label key={l} className="flex items-center gap-1.5 rounded-full px-2.5 py-1 text-sm ring-1 ring-line"><input type="checkbox" name="interests" value={l} className="accent-accent" />{l}</label>)}</div></fieldset>
            <div className="flex gap-2 md:col-span-4"><button className="btn btn-ink">Save buyer</button><Link href="/console/buyers" className="btn btn-line text-ink">Cancel</Link></div>
          </form>
        </Panel>
      )}
      <FilterBar resetHref="/console/buyers">
        <FilterField label="Search"><input name="q" defaultValue={f.q} placeholder="Company, country, city, industry" className={inputClass + " w-64"} /></FilterField>
        <FilterField label="Country"><select name="country" defaultValue={f.country ?? ""} className={inputClass}><option value="">All countries</option>{countries.map((c) => <option key={c}>{c}</option>)}</select></FilterField>
        <FilterField label="Eligibility"><select name="elig" defaultValue={f.elig ?? ""} className={inputClass}><option value="">All</option><option value="eligible">Eligible (Gulf, USA, EU)</option><option value="blocked">Not eligible (any reason)</option><option value="outside">Outside target markets</option><option value="unknown">Country unknown</option><option value="demo">Demo</option></select></FilterField>
        <FilterField label="Status"><select name="status" defaultValue={f.status ?? ""} className={inputClass}><option value="">All</option>{["active", "prospect", "blocked"].map((s) => <option key={s}>{s}</option>)}</select></FilterField>
        <FilterField label="Source"><select name="source" defaultValue={f.source ?? ""} className={inputClass}><option value="">All</option>{["Added manually", "Buyer discovery", "Demo"].map((s) => <option key={s}>{s}</option>)}</select></FilterField>
        <input type="hidden" name="sort" value={f.sort ?? ""} /><input type="hidden" name="dir" value={f.dir ?? ""} />
      </FilterBar>
      <Panel className="overflow-x-auto">
        <table className="w-full">
          <thead><tr>{head("Company", "name")}{head("Country", "country")}<Th>Eligibility</Th>{head("Status", "status")}<Th>Source</Th><Th>Contacts</Th>{head("Enquiries", "enquiries")}{head("RFQs", "rfqs")}{head("Last activity", "last_activity")}</tr></thead>
          <tbody>{view.map((r) => (
            <tr key={r.id} className="hover:bg-bone/60">
              <Td><Link href={`/console/buyers/${r.id}`} className="font-medium hover:underline">{r.name}</Link>{r.is_demo ? <span className="ml-2"><Pill tone="muted">demo</Pill></span> : null}<span className="block text-[12px] text-stone">{r.industry ?? "—"}{r.city ? " · " + r.city : ""}</span></Td>
              <Td>{r.country || "—"}</Td>
              <Td className="max-w-[16rem] whitespace-normal"><Pill tone={r.eligibility.allowed ? "good" : r.eligibility.kind === "demo" ? "muted" : "bad"} title={r.eligibility.reason}>{r.eligibility.allowed ? r.eligibility.label : r.eligibility.kind === "outside" ? "Outside target markets" : r.eligibility.kind === "unknown" ? "Country unknown: not eligible" : r.eligibility.label}</Pill></Td>
              <Td><StatusBadge status={r.status} /></Td>
              <Td className="text-stone">{r.source}</Td>
              <Td>{r.contacts}{r.bounced ? <span className="ml-1"><Pill tone="warn">{r.bounced} bounce</Pill></span> : null}</Td>
              <Td>{r.enquiries}</Td><Td>{r.rfqs}</Td>
              <Td className="whitespace-nowrap text-stone">{r.last_activity ? fmtDate(r.last_activity) : "—"}</Td>
            </tr>))}</tbody>
        </table>
        {!view.length && <EmptyState title={all.length ? "No buyers match these filters" : "No buyers yet"} actions={all.length ? <Link href="/console/buyers" className="btn">Reset filters</Link> : user.role === "admin" ? <Link href="?add=1" className="btn btn-ink">Add a buyer</Link> : undefined}>{all.length ? `${all.length} buyers exist. Change or reset the filters.` : "Add a buyer company, or approve a lead in Buyer Discovery."}</EmptyState>}
      </Panel>
      <Pagination page={page} total={total} pageSize={PAGE} params={keep} />
    </>
  );
}
