"use client";
import { useCallback, useEffect, useState } from "react";
type Summary = { total: number; counts: Record<string, number>; jobs: number; status: string; provider: { reason: string; search_provider: string; configured: boolean; automatic_ready: boolean; usage?: { used: number; limit: number; reserved: number } } };
type Lead = { id: number; company: string; website: string; city: string; industry: string; relevance: string; status: string };
const api = async <T,>(path: string): Promise<T> => { const r = await fetch(`/api/console/buyer-discovery/${path}`, { cache: "no-store" }); if (!r.ok) throw new Error("Buyer Discovery unavailable"); return r.json(); };
function BuyerDiscoveryOverview() {
  const [summary, setSummary] = useState<Summary>(); const [leads, setLeads] = useState<Lead[]>([]); const [error, setError] = useState("");
  const refresh = useCallback(async () => { const [s, l] = await Promise.all([api<Summary>("summary"), api<{ items: Lead[] }>("leads")]); setSummary(s); setLeads(l.items); }, []);
  useEffect(() => { void refresh().catch((e: Error) => setError(e.message)); }, [refresh]);
  const stats = [["All leads", summary?.total ?? 0], ["Pending review", summary?.counts?.["Pending Review"] ?? 0], ["Approved", summary?.counts?.Approved ?? 0], ["Duplicates", summary?.counts?.Duplicate ?? 0], ["Research jobs", summary?.jobs ?? 0]];
  return <article data-testid="buyer-discovery-dashboard" className="min-w-0"><h1 className="mb-2 text-3xl font-semibold">Buyer Discovery</h1><p className="mb-6 text-sm text-stone">Evidence-backed public buyer research with Admin review.</p>{error && <p role="alert" className="mb-4 rounded border border-red-200 bg-red-50 p-3 text-sm">{error}</p>}<div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-5">{stats.map(([label, value]) => <div key={String(label)} className="rounded-lg border border-line bg-paper p-4"><p className="text-xs uppercase tracking-wider text-stone">{label}</p><p className="mt-2 text-2xl font-semibold">{value}</p></div>)}</div><div className="mb-5 rounded-lg border border-line bg-paper p-4 text-sm"><p className="font-semibold">{summary?.status === "Ready" ? "Configured, awaiting authorization" : "Automation disabled"}</p><p className="mt-1 text-stone">Provider: {summary?.provider.search_provider ?? "Loading"} · {summary?.provider.configured ? "Configured" : "Not configured"}. {summary?.provider.reason ?? "Buyer research is loading."}</p><p className="mt-1 text-xs text-stone">Search usage: {summary?.provider.usage?.used ?? 0} / {summary?.provider.usage?.limit ?? 0}; reserved: {summary?.provider.usage?.reserved ?? 0}. No live search or external provider credits are used by this page.</p></div><section className="rounded-lg border border-line bg-paper p-5"><div className="flex justify-between"><h2 className="font-semibold">Buyer leads</h2><button className="btn btn-line !h-9" onClick={() => void refresh()}>Refresh</button></div>{!leads.length ? <p className="py-8 text-sm text-stone">No buyer leads yet. Admin-authorized seed research can be queued when a permitted public source is available.</p> : <table className="mt-4 w-full text-sm"><thead><tr className="text-left text-xs uppercase text-stone"><th className="p-2">Company</th><th className="p-2">Location</th><th className="p-2">Relevance</th><th className="p-2">Status</th></tr></thead><tbody>{leads.map((lead) => <tr key={lead.id} className="border-t border-line"><td className="p-2">{lead.company}<div className="text-xs text-stone">{lead.website}</div></td><td className="p-2">{lead.city || "Unknown"}<div className="text-xs text-stone">{lead.industry || "Unknown industry"}</div></td><td className="p-2">{lead.relevance}</td><td className="p-2">{lead.status}</td></tr>)}</tbody></table>}</section></article>;
}
type ResearchJob = {id:number;status:string;created_at:string;found:number;error:string;filters:Record<string,string>};
export default function BuyerDiscovery() {
  const [jobs,setJobs]=useState<ResearchJob[]>([]);
  const [error,setError]=useState('');
  async function refresh() {
    try {
      const response=await fetch('/api/console/buyer-discovery/jobs',{cache:'no-store'});
      const body=await response.json();
      if(!response.ok) throw new Error(`Research history: HTTP ${response.status}: ${body.detail || 'Check backend service'}`);
      setJobs(body.items);setError('');
    } catch(e) {setError(e instanceof Error?e.message:'History unavailable');}
  }
  useEffect(()=>{void refresh();},[]);
  return <><BuyerDiscoveryOverview/><section className="mt-5 rounded-lg border border-line bg-paper p-5"><h2 className="font-semibold">Research history</h2><button className="btn btn-line" onClick={()=>void refresh()}>Retry history</button>{error && <p role="alert">{error}</p>}{jobs.map(job=><div key={job.id} className="my-4 border-t border-line py-3"><h3>Job #{job.id} · {job.status}</h3><p>{job.created_at} · Leads created: {job.found}</p><p>Saved scope: {JSON.stringify(job.filters)}</p><p className="break-words">Errors and exclusions: {job.error || 'None recorded'}</p></div>)}</section></>;
}
