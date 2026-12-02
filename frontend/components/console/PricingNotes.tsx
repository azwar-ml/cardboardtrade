import Link from "next/link";
import { pricingSettings, CFR_ESTIMATE_NOTE, FX_WARNING, VOLUME_ASSUMPTION_NOTE } from "@/lib/trade/pricing";

/**
 * Small notices shown on every screen that prints a price (server component).
 * - policy note: the owner has not decided gross margin vs markup (OQ-047)
 * - FX warning: fx_pkr_per_usd is missing or invalid, so the fallback 280 is in use
 * - CFR estimate note: freight lanes are not confirmed (OQ-048)
 * - volume footnote: carton volume assumption (OQ-051)
 */
export default function PricingNotes({ cfr = false, volume = false, settingsLink = true }: { cfr?: boolean; volume?: boolean; settingsLink?: boolean }) {
  const s = pricingSettings();
  return (
    <div className="mb-4 grid gap-2" data-testid="pricing-notes">
      {s.fx.fallbackUsed && (
        <p role="alert" data-testid="fx-warning" className="rounded-[6px] border border-[#e3b9a8] bg-[#fdf1ec] px-4 py-2.5 text-sm text-[#8a3a1b]">
          {FX_WARNING}.{settingsLink && <> <Link className="underline" href="/console/admin/pricing">Open Pricing settings</Link></>}
        </p>
      )}
      <p data-testid="policy-note" className={`rounded-[6px] border px-4 py-2 text-[13px] ${s.policy.pending ? "border-line bg-bone text-stone" : "border-line bg-paper text-stone"}`}>
        {s.policyNote}
        {s.marginOutsideBand && <span className="ml-1 text-[#8a3a1b]"> Margin {s.marginPct}% is outside the band.</span>}
      </p>
      {cfr && <p data-testid="cfr-note" className="text-[12px] text-stone">{CFR_ESTIMATE_NOTE}</p>}
      {volume && <p data-testid="volume-note" className="text-[12px] text-stone">{VOLUME_ASSUMPTION_NOTE}</p>}
    </div>
  );
}
