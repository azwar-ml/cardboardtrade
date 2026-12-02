"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowUpRight, Boxes, RefreshCw, Search, Settings2, Users } from "lucide-react";
import { AGENTS } from "@/lib/trade/agents";
import { buildStatus, fetchAgent, fetchPlatform, type AgentStatus, type Platform } from "@/lib/trade/agent-status";
import { Panel, Pill } from "./ui";

const groups = [{ name: "Supplier", group: "Supplier agents" }, { name: "Buyer", group: "Buyer agents" }, { name: "Operations", group: "Shared operations" }] as const;
type Category = typeof groups[number]["name"];

function categoryFromQuery(value?: string): Category {
  const normalized = value?.toLowerCase();
  return normalized === "buyer" ? "Buyer" : normalized === "operations" ? "Operations" : "Supplier";
}

export default function AgentOverview({ initialCategory }: { initialCategory?: string }) {
  const [tab, setTab] = useState<Category>(() => categoryFromQuery(initialCategory));
  const [statuses, setStatuses] = useState<Record<string, AgentStatus>>({});
  const [platform, setPlatform] = useState<Platform | undefined>(undefined);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let live = true;
    void (async () => {
      const shared = await fetchPlatform();
      if (!live) return;
      setPlatform(shared);
      await Promise.all(AGENTS.map(async (agent) => {
        const result = await fetchAgent(agent.route);
        if (live) setStatuses((previous) => ({ ...previous, [agent.id]: buildStatus(agent, result, shared) }));
      }));
    })();
    return () => { live = false; };
  }, [tick]);

  const backend = platform === undefined ? null : platform?.health;
  const selected = groups.find((group) => group.name === tab)!;
  return <>
    <Panel className="mb-5 flex min-w-0 flex-wrap items-center justify-between gap-3 px-4 py-3">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <span className="label-mono text-stone">Backend</span>
        {backend === null ? <Pill tone="muted">Checking</Pill>
          : backend && backend.reachable && backend.status === 200 ? <Pill tone="good">Reachable</Pill>
          : <Pill tone="bad">{backend && backend.reachable ? `Error ${backend.status}` : "Not reachable"}</Pill>}
        <span className="text-xs text-stone">Reachable only means the website can talk to the backend. Each card below says separately whether the agent is set up and whether it has run.</span>
      </div>
      <button type="button" onClick={() => { setStatuses({}); setTick((t) => t + 1); }} className="btn btn-line !h-9 gap-1.5 text-sm"><RefreshCw className="size-3.5" aria-hidden />Refresh all</button>
    </Panel>
    <div role="tablist" aria-label="Agent groups" className="mb-6 flex gap-1 overflow-x-auto border-b border-line">
      {groups.map((group) => {
        const count = AGENTS.filter((a) => a.group === group.group).length;
        return <button key={group.name} type="button" role="tab" id={`tab-${group.name}`} aria-controls="agent-cards" aria-selected={tab === group.name} onClick={() => setTab(group.name)} className={`whitespace-nowrap border-b-2 px-3 py-3 text-sm transition-colors focus-visible:outline-2 focus-visible:outline-accent sm:px-5 ${tab === group.name ? "border-accent font-semibold text-accent" : "border-transparent text-stone hover:text-ink"}`}>{group.name} ({count})</button>;
      })}
    </div>
    <section role="tabpanel" id="agent-cards" aria-labelledby={`tab-${tab}`} className="grid gap-4 md:grid-cols-2">
      {AGENTS.filter((agent) => agent.group === selected.group).map((agent) => {
        const status = statuses[agent.id];
        const Icon = agent.id === "supplier-discovery" ? Search : tab === "Supplier" ? Boxes : tab === "Buyer" ? Users : Settings2;
        return <Link data-testid="agent-card" data-agent-id={agent.id} key={agent.id} href={`/console/admin/agents/${agent.id}`} className="group min-w-0 rounded-xl border border-line bg-paper p-5 transition hover:border-accent/50 hover:shadow-sm focus-visible:outline-2 focus-visible:outline-accent sm:p-6">
          <div className="flex items-start justify-between gap-3">
            <span className="rounded-lg bg-bone p-2.5 text-accent"><Icon size={21} strokeWidth={1.6} aria-hidden /></span>
            {status ? <Pill tone={status.connection.tone} title={status.connection.detail}>{status.connection.label}</Pill> : <Pill tone="muted">Checking connection</Pill>}
          </div>
          <h2 className="mt-4 text-lg font-semibold">{agent.name}</h2>
          <p className="mt-1.5 text-sm leading-6 text-stone">{agent.purpose}</p>
          {!status ? <div className="mt-4 h-24 animate-pulse rounded bg-bone" aria-label="Loading status" /> : (
            <dl className="mt-4 grid grid-cols-[6.5rem_minmax(0,1fr)] sm:grid-cols-[7.5rem_minmax(0,1fr)] gap-x-3 gap-y-2 border-t border-line pt-4 text-[13px]">
              <dt className="text-stone">Setup</dt><dd title={status.setup.detail}><Pill tone={status.setup.tone}>{status.setup.label}</Pill></dd>
              <dt className="text-stone">Worker</dt><dd title={status.worker.detail}><Pill tone={status.worker.tone}>{status.worker.label}</Pill></dd>
              <dt className="text-stone">Execution</dt><dd title={status.execution.detail}><Pill tone={status.execution.tone}>{status.execution.label}</Pill></dd>
              <dt className="text-stone">Needs a person</dt><dd>{status.reviews?.count == null ? <span className="text-stone">Not reported</span> : `${status.reviews.count} ${status.reviews.label}`}</dd>
              <dt className="text-stone">Last failure</dt><dd title={status.failure?.reason} className={`line-clamp-3 break-words ${status.failure ? "text-[#a12d16]" : "text-stone"}`}>{status.failure ? status.failure.reason : status.connection.tone === "good" ? "None reported" : "Not known"}</dd>
            </dl>
          )}
          <div className="mt-4 flex items-center justify-between gap-3 border-t border-line pt-3 text-xs text-stone"><span>Open dashboard and records</span><ArrowUpRight className="shrink-0 text-accent transition group-hover:translate-x-0.5" size={18} aria-hidden /></div>
        </Link>;
      })}
    </section>
    <p className="mt-6 text-xs text-stone">Agents only propose. A person approves every change to business data.</p>
  </>;
}
