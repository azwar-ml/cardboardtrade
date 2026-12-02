/**
 * Pure pricing helpers with no database or server-only imports, so they can be unit tested with `node --test`.
 * pricing.ts (server-only) wraps these with settings read from the shared database.
 *
 * Owner decision D-009 (2026-12-02): gross margin, price = cost / (1 - m), m between 7 and 12 percent, the same rule as
 * backend/core/profit_policy.py. The old profit_* settings rows are ignored. Console price lists are INDICATIVE
 * (FOB / CFR estimate): binding door-to-door quotes are made in Export Quotes with verified freight, customs and
 * delivery costs (D-010).
 */

export type ProfitMethod = "gross_margin" | "markup";
export const FX_FALLBACK = 280;
/** Label for any CFR price built from freight_lanes. Those rates are not confirmed by a forwarder (OQ-048). */
export const CFR_ESTIMATE_LABEL = "CFR (estimate — freight not confirmed)";
export const CFR_ESTIMATE_NOTE = "CFR prices use planning freight rates that are not confirmed by a forwarder, and exclude destination customs and delivery. They are indicative estimates, not a binding quotation. Binding door-to-door quotes are prepared in Export Quotes with verified costs.";
/** The volume footnote shown on price lists (OQ-051). The formula is unchanged until the owner decides. */
export const VOLUME_ASSUMPTION_NOTE = "Volume assumption pending (OQ-051): when a vendor gives no bundle size, the carton volume is estimated from half the flat blank area. This may understate CBM and freight per piece by up to 2×.";

export type RawProfitSettings = { method?: string | null; bandMin?: string | null; bandMax?: string | null };
export type ProfitPolicyState = {
  /** Method chosen by the owner, or null while unset. */
  method: ProfitMethod | null;
  bandMin: number | null;
  bandMax: number | null;
  /** The method this app actually uses right now (frontend default is markup). */
  methodInUse: ProfitMethod;
  /** Always false since D-009; kept so callers keep compiling. */
  pending: boolean;
  /** Old profit_* settings rows disagree with the decided policy (they are ignored). */
  settingsConflict?: boolean;
};

const parseNumber = (v: string | null | undefined) => {
  if (v == null || String(v).trim() === "") return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
};

export const BAND_MIN = 7;
export const BAND_MAX = 12;

/** The decided policy (D-009). `raw` is only used to report stale settings rows that disagree with it. */
export function profitPolicyState(raw: RawProfitSettings): ProfitPolicyState {
  const stored = [raw.method ?? null, parseNumber(raw.bandMin), parseNumber(raw.bandMax)];
  const settingsConflict = stored.some((v) => v != null && v !== "") && !(stored[0] === "gross_margin" && stored[1] === BAND_MIN && stored[2] === BAND_MAX);
  return { method: "gross_margin", bandMin: BAND_MIN, bandMax: BAND_MAX, methodInUse: "gross_margin", pending: false, settingsConflict };
}

export function policyNote(p: ProfitPolicyState): string {
  const name = p.methodInUse === "gross_margin" ? "gross margin, price = cost ÷ (1 − m)" : "markup, price = cost × (1 + m)";
  const band = p.bandMin != null && p.bandMax != null ? `band ${p.bandMin}–${p.bandMax}%` : "no band";
  return `Pricing policy (owner decision): ${name}, ${band}, after all delivery costs`;
}

export type FxState = { value: number; status: "ok" | "missing" | "invalid"; fallbackUsed: boolean };
/** Reads the raw fx setting text. The numeric fallback (280) is unchanged; the state makes the fallback visible. */
export function fxState(raw: string | null | undefined): FxState {
  if (raw == null || raw.trim() === "") return { value: FX_FALLBACK, status: "missing", fallbackUsed: true };
  const n = Number(raw);
  if (Number.isFinite(n) && n > 0) return { value: n, status: "ok", fallbackUsed: false };
  return { value: FX_FALLBACK, status: "invalid", fallbackUsed: true };
}
export const FX_WARNING = `FX rate missing or invalid; using fallback ${FX_FALLBACK} — set it in Pricing settings`;

/** The margin actually used: the saved margin_pct held inside the owner band. */
export function bandedMargin(pct: number): number {
  return Math.min(BAND_MAX, Math.max(BAND_MIN, Number.isFinite(pct) ? pct : BAND_MAX));
}

/** Selling price from a cost. gross margin: c/(1−m) (markup kept only for old callers). The minimum USD per piece floor
 * can raise the price, but never above the band maximum (D-009). */
export function applyProfit(cost: number, pct: number, method: ProfitMethod, minUsdPerPc: number): number {
  const m = pct / 100;
  const priced = method === "gross_margin" && m < 1 ? cost / (1 - m) : cost * (1 + m);
  const ceiling = method === "gross_margin" ? cost / (1 - BAND_MAX / 100) : Infinity;
  return Math.min(Math.max(priced, cost + minUsdPerPc), ceiling);
}

/** Margin outside the band set by the owner (only checked once a band is set). */
export function outsideBand(pct: number, p: ProfitPolicyState): boolean {
  return p.bandMin != null && p.bandMax != null && (pct < p.bandMin || pct > p.bandMax);
}
