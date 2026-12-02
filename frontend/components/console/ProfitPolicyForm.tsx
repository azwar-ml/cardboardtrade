"use client";

import { useState } from "react";

/**
 * The owner's pricing policy (D-009, decided 2026-12-02): gross margin, price = cost ÷ (1 − m), with m between 7 and 12
 * percent, after all door-to-door costs. It is shown here read-only, with a small calculator; it cannot be changed in the app.
 */
export default function ProfitPolicyForm({ marginPct, settingsConflict }: { marginPct: number; settingsConflict: boolean }) {
  const [cost, setCost] = useState("100");
  const [pct, setPct] = useState(String(marginPct));
  const c = Number(cost), p = Number(pct);
  const valid = Number.isFinite(c) && c > 0 && Number.isFinite(p) && p >= 0 && p < 100;
  const inBand = valid && p >= 7 && p <= 12;
  const price = valid ? c / (1 - p / 100) : null;
  const fmt = (n: number | null) => (n == null ? "—" : n.toFixed(2));
  return (
    <div className="space-y-3" data-testid="profit-policy-form">
      <p className="font-medium">Pricing policy (owner decision)</p>
      <p className="text-[13px] text-stone">
        Gross margin of <strong className="text-ink">7–12%</strong>, worked out after every door-to-door cost: product, inland transport, export
        clearance, freight, insurance, destination customs, duties and final delivery. The website and the backend use the same rule. The margin % below must sit inside the band.
      </p>
      {settingsConflict && <p className="rounded-[6px] border border-[#e8c4b5] bg-[#fdf3ee] px-3 py-2 text-[12.5px] text-[#8a3a1b]">Older pricing-method settings are stored in the database. They are ignored; the owner policy above applies.</p>}
      <div className="rounded-[8px] border border-line bg-bone p-3 text-sm" data-testid="profit-example">
        <p className="text-[13px]"><span className="font-medium">Selling price</span> = total delivered cost ÷ (1 − m)</p>
        <div className="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="grid min-w-0 gap-1 text-[12px] text-stone">Example delivered cost<input value={cost} onChange={(e) => setCost(e.target.value)} className="field !min-h-[34px] text-right text-sm tabular-nums" inputMode="decimal" /></label>
          <label className="grid min-w-0 gap-1 text-[12px] text-stone">Example margin %<input value={pct} onChange={(e) => setPct(e.target.value)} className="field !min-h-[34px] text-right text-sm tabular-nums" inputMode="decimal" /></label>
        </div>
        <dl className="mt-2 space-y-1 tabular-nums">
          <div className="flex justify-between font-medium"><dt>Selling price</dt><dd>{fmt(price)}</dd></div>
          <div className="flex justify-between text-stone"><dt>Gross profit</dt><dd>{price != null ? fmt(price - c) : "—"}</dd></div>
          <div className={`flex justify-between ${inBand ? "text-stone" : "text-[#8a3a1b]"}`}><dt>Inside the 7–12% band</dt><dd>{valid ? (inBand ? "Yes" : "No") : "—"}</dd></div>
        </dl>
      </div>
    </div>
  );
}
