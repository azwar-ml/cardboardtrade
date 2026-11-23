"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Panel } from "./ui";

type Candidate = { id: number; company: string };

export default function BuyerResearchReadiness({ eligibleEnquiries, reviewedRfqs, processedSignals }: {
  eligibleEnquiries?: number;
  reviewedRfqs?: number;
  processedSignals?: number;
}) {
  const [research, setResearch] = useState<{ items: Candidate[]; total: number }>();
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const response = await fetch("/api/console/buyer-discovery/leads?status=Pending+Review", {
          cache: "no-store", signal: controller.signal,
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || "Buyer research is unavailable.");
        setResearch(result);
      } catch (failure) {
        if (!controller.signal.aborted) setError(String(failure));
      }
    })();
    return () => controller.abort();
  }, []);
  return <Panel className="p-5">
    <h2 className="font-semibold">Buyer research and intake</h2>
    {error && <p role="alert" className="mt-2 text-sm text-red-800">{error}</p>}
    {!research && !error && <p role="status" className="mt-2 text-sm text-stone">Loading research candidates…</p>}
    {research && <>
      <p className="mt-2 text-sm">{research.total} research candidates awaiting review</p>
      <ul className="mt-2 space-y-1 text-sm">{research.items.map(item => <li key={item.id}>{item.company}</li>)}</ul>
    </>}
    {(eligibleEnquiries !== undefined || reviewedRfqs !== undefined || processedSignals !== undefined) &&
      <p className="mt-3 text-sm">Eligible enquiries {eligibleEnquiries ?? "Unavailable"} · Reviewed eligible RFQs {reviewedRfqs ?? "Unavailable"} · Processed intent records {processedSignals ?? "Unavailable"}</p>}
    <p className="mt-3 text-sm text-stone">A candidate can become a source of buyer enquiries if the company submits an authorized request.</p>
    <Link className="mt-3 inline-block text-sm underline" href="/console/admin/agents/buyer-discovery?tab=Buyer%20Leads">Open research candidates</Link>
  </Panel>;
}
