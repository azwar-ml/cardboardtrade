"use client";

import { useEffect, useState } from "react";
import { AGENTS } from "@/lib/trade/agents";
import { buildStatus, fetchAgent, fetchPlatform, type AgentStatus } from "@/lib/trade/agent-status";
import { Pill } from "./ui";

/**
 * Header pill for an agent dashboard. It shows the REAL state from the same data as the status card:
 * not connected, a backend error, or the agent's setup (for example "Live research off" or "AI provider ready").
 * It never shows a fixed "Live".
 */
export default function AgentConnectionBadge({ endpoint }: { endpoint: string }) {
  const [status, setStatus] = useState<AgentStatus | null>(null);
  useEffect(() => {
    let active = true;
    const agent = AGENTS.find((a) => endpoint === `/api/console/${a.route}/summary`);
    async function check() {
      const route = agent?.route ?? endpoint.replace("/api/console/", "").replace(/\/summary$/, "");
      const [result, platform] = await Promise.all([fetchAgent(route), agent ? fetchPlatform() : Promise.resolve(null)]);
      if (!active) return;
      if (agent) setStatus(buildStatus(agent, result, platform));
      else setStatus({ connection: result.ok ? { label: "Connected", tone: "good", detail: "The backend answered." } : { label: result.status ? `Backend error ${result.status}` : "Not connected", tone: "bad", detail: result.detail }, setup: { label: "", tone: "muted" }, worker: { label: "", tone: "muted" }, execution: { label: "", tone: "muted" }, reviews: null, failure: null, counts: [], notes: [] });
    }
    void check();
    const timer = window.setInterval(() => void check(), 30000);
    return () => { active = false; window.clearInterval(timer); };
  }, [endpoint]);

  if (!status) return <Pill tone="muted" title="Checking backend.">Checking</Pill>;
  if (status.connection.tone !== "good") return <Pill tone={status.connection.tone} title={status.connection.detail}>{status.connection.label}</Pill>;
  if (!status.setup.label) return <Pill tone="good" title={status.connection.detail}>Backend connected</Pill>;
  const title = [status.connection.label, `Setup: ${status.setup.label}${status.setup.detail ? ` - ${status.setup.detail}` : ""}`, `Worker: ${status.worker.label}`, `Execution: ${status.execution.label}`].join(". ");
  return <Pill tone={status.setup.tone} title={title}>{status.setup.label}</Pill>;
}
