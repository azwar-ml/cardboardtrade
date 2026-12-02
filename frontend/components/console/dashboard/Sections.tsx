import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { Panel, Pill, Td, Th, fmtDateTime, fmtInt } from "../ui";
import { EmptyState, StatusBadge } from "../workspace";
import type { Dashboard } from "@/lib/trade/dashboard";

/* Panels for the console home. Every value is passed in from lib/trade/dashboard.ts; nothing is computed or invented here. */

const Head = ({ title, sub, id }: { title: string; sub?: string; id?: string }) => (
  <div id={id} className="scroll-mt-4 border-b border-line px-4 py-3"><h2 className="text-base font-medium">{title}</h2>{sub && <p className="mt-0.5 text-[12px] text-stone">{sub}</p>}</div>
);
const val = (n: number | null | undefined) => (n == null ? "—" : fmtInt(n));
const ValueCell = ({ n }: { n: number | null | undefined }) => <span className={n == null ? "text-stone" : undefined}>{val(n)}</span>;

export function Alerts({ alerts }: { alerts: Dashboard["alerts"] }) {
  return (
    <Panel className="min-w-0">
      <Head title="Operational alerts" sub="Things that need attention, each from a live read." />
      {alerts.length === 0 ? <EmptyState title="No alerts">Every check passed: no failed runs, no stale stock, and pricing is inside the owner&apos;s band.</EmptyState> : (
        <ul className="divide-y divide-line/70">
          {alerts.map((a) => (
            <li key={a.text} className="flex flex-wrap items-start gap-x-3 gap-y-1 px-4 py-2.5 text-sm">
              <Pill tone={a.tone}>{a.tone === "bad" ? "Problem" : a.tone === "warn" ? "Attention" : "Note"}</Pill>
              <span className="min-w-0 flex-1 basis-60">{a.text}</span>
              {a.href && a.action && <Link href={a.href} className="inline-flex items-center gap-1 text-[13px] font-medium text-accent hover:underline">{a.action}<ArrowRight className="size-3" aria-hidden /></Link>}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

export function Tasks({ tasks }: { tasks: Dashboard["tasks"] }) {
  return (
    <Panel className="min-w-0">
      <Head id="tasks" title="Pending admin tasks" sub="Each line is a separate review queue, counted in its own unit. One record can wait in more than one queue." />
      {tasks.items.length === 0 ? <EmptyState title="Nothing is waiting for an admin">All review queues are empty. New work appears here when an agent saves a lead, a check, a catalog row, a stock change or a draft for review.</EmptyState> : (
        <ul className="divide-y divide-line/70">
          {tasks.items.map((t) => (
            <li key={t.label}>
              <Link href={t.href ?? "#"} className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm hover:bg-bone">
                <span className="min-w-0">{t.label}<span className="block text-[11.5px] text-stone">Source: {t.source}</span></span>
                <span data-task={t.label} data-value={t.count == null ? "unreadable" : String(t.count)} className={`whitespace-nowrap tabular-nums ${t.count == null ? "text-[#a12d16]" : ""}`}>{t.count == null ? "could not be read" : `${fmtInt(t.count)} ${t.unit}`}</span>
              </Link>
            </li>
          ))}
          <li className="flex justify-between px-4 py-2.5 text-sm font-medium"><span>Total waiting</span><span data-task="total" data-value={tasks.unreadable ? "unreadable" : String(tasks.total)} className="tabular-nums">{tasks.unreadable ? "incomplete" : fmtInt(tasks.total)}</span></li>
        </ul>
      )}
    </Panel>
  );
}

export function Executions({ rows }: { rows: NonNullable<Dashboard["executions"]> }) {
  return (
    <Panel className="min-w-0">
      <Head id="executions" title="Agent executions" sub="Counted from each agent's own job table. Agents that run only when asked show zero until someone starts them." />
      <div className="overflow-x-auto"><table className="w-full"><thead><tr><Th>Agent</Th><Th className="text-right">24 hours</Th><Th className="text-right">7 days</Th><Th className="text-right">All time</Th><Th className="text-right">Failed</Th><Th>Last run</Th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.table}>
            <Td><Link href={r.href ?? "#"} className="hover:underline">{r.agent}</Link><span className="block text-[11.5px] text-stone">{r.what}</span></Td>
            <Td className="text-right tabular-nums"><span data-exec={`${r.table}:24h`} data-value={r.last24 == null ? "unreadable" : String(r.last24)}><ValueCell n={r.last24} /></span></Td>
            <Td className="text-right tabular-nums"><span data-exec={`${r.table}:7d`} data-value={r.last7 == null ? "unreadable" : String(r.last7)}><ValueCell n={r.last7} /></span></Td>
            <Td className="text-right tabular-nums"><span data-exec={`${r.table}:total`} data-value={r.total == null ? "unreadable" : String(r.total)}><ValueCell n={r.total} /></span></Td>
            <Td className="text-right tabular-nums"><span data-exec={`${r.table}:failed`} data-value={r.failed == null ? "unreadable" : String(r.failed)} className={(r.failed ?? 0) > 0 ? "font-medium text-[#a12d16]" : undefined}><ValueCell n={r.failed} /></span></Td>
            <Td className="text-stone">{r.last ? fmtDateTime(r.last) : "never"}</Td>
          </tr>))}</tbody></table></div>
    </Panel>
  );
}

export function ActivityFeed({ items }: { items: Dashboard["activity"] }) {
  return (
    <Panel className="min-w-0">
      <Head title="Recent activity" sub="Newest first. Each line is a real job or audit record." />
      {items.length === 0 ? <EmptyState title="No activity recorded yet">Runs, reviews and enquiries appear here as they happen.</EmptyState> : (
        <ul className="divide-y divide-line/70">
          {items.map((a, i) => {
            const row = <><span className="min-w-0 flex-1">{a.text}<span className="block text-[11.5px] text-stone">{a.source}</span></span><time className="whitespace-nowrap text-[12px] text-stone" dateTime={a.at}>{fmtDateTime(a.at)}</time></>;
            return <li key={`${a.source}-${a.at}-${i}`}>{a.href ? <Link href={a.href} className="flex items-start justify-between gap-3 px-4 py-2.5 text-sm hover:bg-bone">{row}</Link> : <div className="flex items-start justify-between gap-3 px-4 py-2.5 text-sm">{row}</div>}</li>;
          })}
        </ul>
      )}
    </Panel>
  );
}

const toneFor = (t: string) => (t === "good" ? "good" : t === "bad" ? "bad" : t === "warn" ? "warn" : t === "info" ? "info" : "muted");
export function Providers({ data }: { data: NonNullable<Dashboard["providers"]> }) {
  const b = data.backend;
  return (
    <Panel className="min-w-0">
      <Head title="Provider and agent health" sub="Connected means the website can read the agent. Setup says whether its providers are on. Neither means the agent has failed." />
      <div className="flex flex-wrap items-center gap-2 border-b border-line/70 px-4 py-2.5 text-sm">
        <span className="label-mono text-stone">Backend</span>
        {b && b.reachable && b.status === 200 ? <Pill tone="good">Reachable</Pill> : <Pill tone="bad">{b && b.reachable ? `Error ${b.status}` : "Not reachable"}</Pill>}
        <Link href="/console/admin/agents" className="ml-auto text-[13px] font-medium text-accent hover:underline">AI Control Center</Link>
      </div>
      <div className="overflow-x-auto"><table className="w-full"><thead><tr><Th>Agent</Th><Th>Connection</Th><Th>Setup</Th><Th>Worker</Th><Th>Execution</Th></tr></thead>
        <tbody>{data.rows.map((r) => (
          <tr key={r.id}>
            <Td><Link href={r.href ?? "#"} className="hover:underline">{r.name}</Link></Td>
            <Td><Pill tone={toneFor(r.status.connection.tone)} title={r.status.connection.detail}>{r.status.connection.label}</Pill></Td>
            <Td><Pill tone={toneFor(r.status.setup.tone)} title={r.status.setup.detail}>{r.status.setup.label}</Pill></Td>
            <Td><Pill tone={toneFor(r.status.worker.tone)} title={r.status.worker.detail}>{r.status.worker.label}</Pill></Td>
            <Td><Pill tone={toneFor(r.status.execution.tone)} title={r.status.execution.detail}>{r.status.execution.label}</Pill></Td>
          </tr>))}</tbody></table></div>
    </Panel>
  );
}

export function Verification({ v }: { v: NonNullable<Dashboard["verification"]> }) {
  const kinds = ["company", "document", "product", "catalog", "stock"];
  const statuses: [string, string][] = [["pending", "Waiting for review"], ["changes_requested", "Correction requested"], ["approved", "Approved"], ["rejected", "Rejected"]];
  return (
    <Panel className="min-w-0">
      <Head title="Verification pipeline" sub="Supplier submissions in the Verification Center, by type and by decision." />
      {v.error ? <div className="px-4 py-3 text-sm text-[#a12d16]" role="alert">{v.error} The numbers are unknown, not zero.</div> : (
        <>
          <div className="overflow-x-auto"><table className="w-full"><thead><tr><Th>Type</Th>{kinds.map((k) => <Th key={k} className="text-right capitalize">{k}</Th>)}</tr></thead>
            <tbody><tr><Td>All decisions</Td>{kinds.map((k) => <Td key={k} className="text-right tabular-nums"><Link className="hover:underline" href={`/console/verification?status=all&kind=${k}`}><span data-verif={`kind:${k}`} data-value={v.byKind?.[k] == null ? "unreadable" : String(v.byKind[k])}>{val(v.byKind?.[k])}</span></Link></Td>)}</tr></tbody></table></div>
          <ul className="grid grid-cols-2 gap-px border-t border-line bg-line sm:grid-cols-4">
            {statuses.map(([k, label]) => <li key={k} className="bg-paper"><Link href={`/console/verification?status=${k}`} className="block px-4 py-3 hover:bg-bone"><p data-verif={`status:${k}`} data-value={v.byStatus?.[k] == null ? "unreadable" : String(v.byStatus[k])} className="text-xl tabular-nums">{val(v.byStatus?.[k])}</p><p className="label-mono mt-0.5 text-stone">{label}</p></Link></li>)}
          </ul>
          {(v.total ?? 0) === 0 && <p className="border-t border-line px-4 py-2.5 text-[12.5px] text-stone">The queue is empty because no supplier has registered and submitted details yet. Invite a supplier to start it. <Link href="/console/supplier-invitations" className="font-medium text-accent hover:underline">Open invitations</Link></p>}
        </>
      )}
    </Panel>
  );
}

export function InventoryOverview({ inv, admin }: { inv: Dashboard["inventory"]; admin: boolean }) {
  const rows: [string, number | string | null, string][] = admin ? [
    ["Verified lots", inv.verifiedLots, "/console/verified-inventory"],
    ["Available pieces", inv.verifiedPieces, "/console/verified-inventory"],
    ["Verified volume (CBM)", inv.verifiedCbm, "/console/verified-inventory"],
    ["Stock needing revalidation", inv.revalidation, "/console/verified-inventory"],
    ["Offers eligible for matching", inv.matchingEligible, "/console/admin/agents/buyer-matching"],
    ["Catalog products", inv.catalogProducts, "/console/admin/agents/supplier-catalog"],
    ["Catalog rows waiting for review", inv.catalogAwaiting, "/console/admin/agents/supplier-catalog"],
  ] : [];
  return (
    <Panel className="min-w-0">
      <Head title="Inventory overview" sub="Verified stock and legacy or demo stock are kept apart on purpose." />
      {admin && <dl className="grid grid-cols-1 sm:grid-cols-2">
        {rows.map(([label, value, href]) => (
          <div key={label} className="border-b border-line/70 px-4 py-2.5">
            <Link href={href} className="flex items-baseline justify-between gap-3 text-sm hover:underline"><dt>{label}</dt><dd data-inv={label} data-value={value == null ? "unreadable" : String(value)} className="tabular-nums">{typeof value === "number" ? fmtInt(value) : value ?? "—"}</dd></Link>
          </div>))}
      </dl>}
      <div className="bg-bone/50 px-4 py-3 text-sm">
        <p className="flex flex-wrap items-center gap-2"><Pill tone="muted">Demo</Pill><span><span data-inv="Demo stock lots" data-value={inv.demoLots == null ? "unreadable" : String(inv.demoLots)}>{val(inv.demoLots)}</span> generated stock lots with model prices. Excluded from every verified figure.</span></p>
        <p className="mt-1.5 flex flex-wrap items-center gap-2"><Pill tone="info">Legacy</Pill><span><Link href="/console/inventory" className="hover:underline"><span data-inv="Reported lots" data-value={inv.legacyReported == null ? "unreadable" : String(inv.legacyReported)}>{val(inv.legacyReported)}</span> reported lots from vendor uploads</Link>. These come from stock lists, not from verified suppliers.</span></p>
        {admin && (inv.verifiedLots ?? 0) === 0 && <p className="mt-2 text-[12.5px] text-stone">There is no verified inventory. To get some: invite a supplier, approve its company and documents, approve its products, and confirm stock. <Link href="/console/supplier-invitations/new" className="font-medium text-accent hover:underline">Invite a supplier</Link></p>}
      </div>
      {inv.uploads && inv.uploads.length > 0 && (
        <div className="overflow-x-auto border-t border-line"><table className="w-full"><thead><tr><Th>Latest upload</Th><Th>Status</Th><Th className="text-right">Rows</Th><Th>When</Th></tr></thead>
          <tbody>{inv.uploads.map((u) => <tr key={u.id}><Td><Link className="hover:underline" href={`/console/uploads/${u.id}`}>{u.vendor}</Link></Td><Td><StatusBadge status={u.status} /></Td><Td className="text-right tabular-nums">{u.ok}/{u.total}</Td><Td className="text-stone">{fmtDateTime(u.at)}</Td></tr>)}</tbody></table></div>
      )}
    </Panel>
  );
}

export function EmailActivity({ email }: { email: NonNullable<Dashboard["email"]> }) {
  return (
    <Panel className="min-w-0">
      <Head title="Email activity" sub="Counts from the supplier email, draft and sendout tables." />
      <div className="flex flex-wrap items-center gap-2 border-b border-line/70 px-4 py-2.5 text-sm">
        <span className="label-mono text-stone">Mode</span>
        {email.mode == null ? <Pill tone="muted">Not reported</Pill> : email.mode === "mock" ? <Pill tone="info" title="No real email is sent. This is the safe setting.">Mock (nothing is sent)</Pill> : <Pill tone="warn">Live</Pill>}
      </div>
      <ul className="divide-y divide-line/70">
        {email.rows.map((r) => <li key={r.label}><Link href={r.href ?? "#"} className="flex justify-between gap-3 px-4 py-2.5 text-sm hover:bg-bone"><span>{r.label}</span><span data-email={r.label} data-value={r.value == null ? "unreadable" : String(r.value)} className="tabular-nums">{val(r.value)}</span></Link></li>)}
      </ul>
    </Panel>
  );
}

export function Quotes({ q }: { q: NonNullable<Dashboard["quotes"]> }) {
  const entries = q.byStatus ? Object.entries(q.byStatus) : [];
  return (
    <Panel className="min-w-0">
      <Head title="Quotations by status" sub="Sales quotation records. Admin only." />
      {q.byStatus == null ? <div className="px-4 py-3 text-sm text-[#a12d16]" role="alert">Quotation records could not be read. The number is unknown, not zero.</div>
        : entries.length === 0 ? <EmptyState title="No quotations yet" actions={<Link className="btn btn-line !h-9 text-sm" href="/console/admin/agents/buyer-discovery?tab=Export%20Quotations">Open Export Quotations</Link>}>A quotation needs verified stock, an approved freight rate and a reviewed buyer. None of these exist yet, so none has been prepared.</EmptyState>
        : <ul className="divide-y divide-line/70">{entries.map(([k, n]) => <li key={k} className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm"><StatusBadge status={k} /><span data-quote={k} data-value={String(n)} className="tabular-nums">{fmtInt(n)}</span></li>)}</ul>}
      {q.policy && <p className="border-t border-line px-4 py-2.5 text-[12.5px] text-stone">Owner pricing policy: {q.policy}.</p>}
    </Panel>
  );
}
