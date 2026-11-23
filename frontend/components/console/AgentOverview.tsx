"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowUpRight, Boxes, Search, Users, Settings2 } from "lucide-react";
import { AGENT_DEMOS } from "@/lib/trade/agents";
import { Pill } from "./ui";

const groups = [{ name: "Supplier", group: "Supplier agents", count: 4 }, { name: "Buyer", group: "Buyer agents", count: 4 }, { name: "Operations", group: "Shared operations", count: 2 }] as const;
type Category = typeof groups[number]["name"];
type Status = "Active" | "Paused" | "Setup Required" | "Needs Review" | "Processing" | "Failed";
type Summary = {
  status?: string;
  agent_status?: string;
  active?: boolean | number;
  active_job?: object | null;
  pending?: number;
  pending_review?: number;
  awaiting_review?: number;
  failed?: number;
  high_priority_reviews?: number;
  eligible_sources?: number;
  pending_reviews?: number;
  evaluations?: number;
  schedule?: { blocked_reason?: string | null };
  ai_blocked_reason?: string | null;
  inventory?: {code?: string};
  counts?: Record<string, number>;
};

const routes = {
  "supplier-discovery": "discovery",
  "supplier-qualification": "qualification",
  "supplier-catalog": "catalog",
  "supplier-stock": "stock",
  "buyer-discovery": "buyer-discovery",
  "buyer-rfq": "buyer-rfq",
  "buyer-intent": "buyer-intent",
  "buyer-matching": "buyer-matching",
  "ops-pricing": "operations/pricing",
  "ops-compliance": "operations/compliance",
} as const;
type AgentId = keyof typeof routes;
type Readiness = {status: Status; detail: string};

function count(value?: number) {
  if (typeof value !== "number" || !Number.isFinite(value)) throw new Error("Invalid backend summary");
  return value;
}

function readiness(id: AgentId, data: Summary): Readiness {
  switch (id) {
    case "supplier-discovery": {
      const pending = count(data.pending_review);
      const state = {Running:"Processing", Paused:"Paused", Error:"Failed", Ready:"Active"} as const;
      if (!data.agent_status || !(data.agent_status in state)) throw new Error("Invalid discovery status");
      return {status:state[data.agent_status as keyof typeof state], detail:data.schedule?.blocked_reason || `${pending} suppliers pending review`};
    }
    case "supplier-qualification": {
      const pending = count(data.pending);
      return {status:data.active ? "Processing" : pending ? "Needs Review" : data.ai_blocked_reason ? "Setup Required" : "Active", detail:`${pending} suppliers pending review`};
    }
    case "supplier-catalog": {
      const pending = count(data.awaiting_review);
      return {status:data.status === "Paused" ? "Paused" : data.active ? "Processing" : pending ? "Needs Review" : data.failed ? "Failed" : "Active", detail:`${pending} imported rows awaiting review`};
    }
    case "supplier-stock": {
      const state = {"Monitoring Paused":"Paused", "Setup Required":"Setup Required", "Provider Unavailable":"Setup Required", "Processing":"Processing", "Attention Required":"Failed", "Monitoring Active":"Active"} as const;
      if (!data.status || !(data.status in state)) throw new Error("Invalid stock status");
      return {status:state[data.status as keyof typeof state], detail:`${count(data.counts?.monitored_suppliers)} monitored suppliers`};
    }
    case "buyer-discovery": {
      const pending = count(data.counts?.["Pending Review"]);
      const status = data.active_job ? "Processing" : data.status === "Live execution disabled" ? "Paused" : data.status === "Research configured" ? pending ? "Needs Review" : "Active" : "Setup Required";
      return {status, detail:`${pending} research candidates pending review`};
    }
    case "buyer-rfq": {
      const pending = count(data.counts?.awaiting_review);
      return {status:pending ? "Needs Review" : data.counts?.extraction_failed ? "Failed" : "Active", detail:`${pending} RFQs awaiting review`};
    }
    case "buyer-intent": {
      const pending = count(data.high_priority_reviews);
      return {status:pending ? "Needs Review" : "Active", detail:`${count(data.eligible_sources)} eligible sources`};
    }
    case "buyer-matching": {
      const pending = count(data.pending_reviews);
      const missing = data.inventory?.code === "NO_VERIFIED_INVENTORY";
      return {status:missing ? "Setup Required" : pending ? "Needs Review" : "Active", detail:missing ? "Verified supplier inventory required" : `${pending} pending match reviews`};
    }
    default: {
      const statuses: Status[] = ["Active","Paused","Setup Required","Needs Review","Processing","Failed"];
      const status = statuses.find(entry => entry === data.status);
      if (!status) throw new Error("Invalid Operations status");
      return {status, detail:`${count(data.evaluations)} evaluations recorded`};
    }
  }
}

function categoryFromQuery(value?: string): Category {
  const normalized = value?.toLowerCase();
  return normalized === "buyer" ? "Buyer" : normalized === "operations" ? "Operations" : "Supplier";
}

export default function AgentOverview({ initialCategory }: { initialCategory?: string }) {
  const [tab, setTab] = useState<Category>(() => categoryFromQuery(initialCategory));
  const [statuses, setStatuses] = useState<Partial<Record<AgentId, Readiness>>>({});
  useEffect(() => {
    const controller = new AbortController();
    async function check(id: AgentId) {
      try {
        const response = await fetch(`/api/console/${routes[id]}/summary`, {cache:"no-store", signal:AbortSignal.any([controller.signal,AbortSignal.timeout(10000)])});
        if (!response.ok) throw new Error("Backend unavailable");
        const next = readiness(id, await response.json());
        if (!controller.signal.aborted) setStatuses(previous => ({...previous, [id]:next}));
      } catch {
        if (!controller.signal.aborted) setStatuses(previous => ({...previous, [id]:{status:"Failed", detail:"Backend summary unavailable"}}));
      }
    }
    void Promise.all((Object.keys(routes) as AgentId[]).map(check));
    const timer = setInterval(() => void check("supplier-discovery"), 5000);
    return () => {controller.abort(); clearInterval(timer);};
  }, []);

  const selected = groups.find(group => group.name === tab)!;
  return <>
    <div role="tablist" aria-label="Agent groups" className="mb-6 flex gap-1 border-b border-line">
      {groups.map(group => <button key={group.name} role="tab" id={`tab-${group.name}`} aria-controls="agent-cards" aria-selected={tab === group.name} onClick={() => setTab(group.name)} className={`border-b-2 px-3 py-3 text-sm transition-colors sm:px-5 ${tab === group.name ? "border-accent font-semibold text-accent" : "border-transparent text-stone hover:text-ink"}`}>{group.name} ({group.count})</button>)}
    </div>
    <section role="tabpanel" id="agent-cards" aria-labelledby={`tab-${tab}`} className="grid gap-4 md:grid-cols-2">
      {AGENT_DEMOS.filter(agent => agent.group === selected.group).map(agent => {
        const runtime = statuses[agent.id as AgentId];
        const Icon = agent.id === "supplier-discovery" ? Search : tab === "Supplier" ? Boxes : tab === "Buyer" ? Users : Settings2;
        const tone = runtime?.status === "Failed" ? "bad" : runtime?.status === "Active" ? "good" : runtime?.status === "Needs Review" ? "warn" : "info";
        return <Link data-testid="agent-card" data-agent-id={agent.id} key={agent.id} href={`/console/admin/agents/${agent.id}`} className="group rounded-xl border border-line bg-paper p-5 transition hover:border-accent/50 hover:shadow-sm sm:p-6">
          <div className="flex items-center justify-between"><span className="rounded-lg bg-bone p-2.5 text-accent"><Icon size={21} strokeWidth={1.6} /></span><Pill tone={tone}>{runtime?.status ?? "Checking backend"}</Pill></div>
          <h2 className="mt-5 text-lg font-semibold">{agent.name}</h2><p className="mt-2 text-sm leading-6 text-stone">{agent.purpose}</p>
          <div className="mt-5 flex items-center justify-between gap-3 border-t border-line pt-4 text-xs text-stone"><span className="line-clamp-2">{runtime?.detail ?? "Loading shared backend status"}</span><ArrowUpRight className="shrink-0 text-accent transition group-hover:translate-x-0.5" size={18} /></div>
        </Link>;
      })}
    </section>
    <p className="mt-6 text-xs text-stone">Supplier discoveries go to Pending Review. Approval stays with your team.</p>
  </>;
}
