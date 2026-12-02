"use client";
import { useState } from "react";
import Link from "next/link";

/** Creates (or returns) the RFQ for one enquiry through the existing RFQ endpoint. Attachments are extracted on the server. */
export default function CreateRfq({ enquiryId, company, email, existingRfq, admin }: { enquiryId: string; company: string; email: string; existingRfq: string | null; admin: boolean }) {
  const [rfq, setRfq] = useState<string | null>(existingRfq);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function create() {
    setBusy(true); setError("");
    try {
      const r = await fetch("/api/console/buyer-rfq/rfqs", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ source_id: enquiryId, company, email, enquiry_id: enquiryId }), cache: "no-store" });
      const d = await r.json();
      if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : `The server answered ${r.status}`);
      setRfq(d.id);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  }
  if (rfq) return <div className="flex flex-wrap items-center gap-3"><span className="text-sm">RFQ <span className="font-mono">{rfq}</span> exists for this enquiry.</span>{admin && <Link href={`/console/admin/agents/buyer-rfq?rfq=${encodeURIComponent(rfq)}`} className="btn btn-ink">Open RFQ review</Link>}</div>;
  return <div className="grid gap-2">
    <div className="flex flex-wrap items-center gap-3"><button className="btn btn-ink" disabled={!admin || busy} onClick={() => void create()}>{busy ? "Creating..." : "Create RFQ from this enquiry"}</button>{!admin && <span className="text-sm text-stone">Only an admin can create an RFQ.</span>}</div>
    <p className="text-[12.5px] text-stone">Attached CSV, XLSX and text PDF files are read and saved as a draft for human review. Nothing is approved or sent.</p>
    {error && <p role="alert" className="text-sm text-[#b3261e]">{error}</p>}
  </div>;
}
