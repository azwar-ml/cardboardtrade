// Run: node --test scripts/pricing-math.test.mjs   (Node 22.18+ strips TypeScript types by default)
import test from "node:test";
import assert from "node:assert/strict";
import { applyProfit, bandedMargin, profitPolicyState, policyNote, fxState, outsideBand, CFR_ESTIMATE_LABEL } from "../lib/trade/pricing-math.ts";

const near = (a, b) => assert.ok(Math.abs(a - b) < 0.005, `${a} != ${b}`);

// D-009 (2026-12-02): gross margin, 7-12 %, identical to backend/core/profit_policy.py.
test("policy is fixed: gross margin 7-12, never pending, settings rows ignored", () => {
  for (const raw of [{}, { method: "markup", bandMin: "0", bandMax: "50" }, { method: "gross_margin", bandMin: "7", bandMax: "12" }]) {
    const p = profitPolicyState(raw);
    assert.equal(p.method, "gross_margin");
    assert.equal(p.methodInUse, "gross_margin");
    assert.equal(p.pending, false);
    assert.deepEqual([p.bandMin, p.bandMax], [7, 12]);
  }
  assert.equal(profitPolicyState({}).settingsConflict, false);
  assert.equal(profitPolicyState({ method: "markup" }).settingsConflict, true);
  assert.equal(profitPolicyState({ method: "gross_margin", bandMin: "7", bandMax: "12" }).settingsConflict, false);
  assert.match(policyNote(profitPolicyState({})), /^Pricing policy \(owner decision\): gross margin.*band 7–12%/);
});

test("gross margin method: cost / (1-m), same numbers as the backend", () => {
  near(applyProfit(7900, 10, "gross_margin", 0), 8777.78);   // E2E record #4
  near(applyProfit(3814.29, 12, "gross_margin", 0), 4334.42);
});

test("banded margin holds the saved margin inside 7-12", () => {
  assert.equal(bandedMargin(12), 12);
  assert.equal(bandedMargin(20), 12);
  assert.equal(bandedMargin(3), 7);
  assert.equal(bandedMargin(Number.NaN), 12);
});

test("the per-piece floor can raise the price but never above the 12 % ceiling", () => {
  near(applyProfit(1, 7, "gross_margin", 0.1), 1.1);              // floor wins (9.1 %), still under the 12 % ceiling
  near(applyProfit(0.1, 7, "gross_margin", 0.05), 0.1 / 0.88);    // floor would be 33 %; capped at 12 %
});

test("band check", () => {
  const p = profitPolicyState({});
  assert.equal(outsideBand(10, p), false);
  assert.equal(outsideBand(12.1, p), true);
  assert.equal(outsideBand(6.9, p), true);
});

test("fx status keeps fallback 280 but reports it", () => {
  assert.deepEqual(fxState("281.5"), { value: 281.5, status: "ok", fallbackUsed: false });
  assert.deepEqual(fxState(undefined), { value: 280, status: "missing", fallbackUsed: true });
  assert.deepEqual(fxState(""), { value: 280, status: "missing", fallbackUsed: true });
  assert.deepEqual(fxState("abc"), { value: 280, status: "invalid", fallbackUsed: true });
  assert.deepEqual(fxState("-3"), { value: 280, status: "invalid", fallbackUsed: true });
});

test("estimate label text", () => {
  assert.equal(CFR_ESTIMATE_LABEL, "CFR (estimate — freight not confirmed)");
});
