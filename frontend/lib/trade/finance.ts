import "server-only";
import { cookies } from "next/headers";
import { requireUser } from "./auth";
import { backendBase } from "./backend-proxy";

export type FinanceQuote = {
  reference: string;
  company: string;
  product: string;
  quote_currency: string;
  quote_total: string;
  invoice: {
    number: string;
    currency: string;
    total: string;
    paid: string;
    balance: string;
    issued_on: string;
    due_on: string;
  } | null;
};

export type FinanceLedger = FinanceQuote & {
  payments: {
    id: number;
    reference: string;
    amount: string;
    received_on: string;
    reversed_at: string | null;
    reversal_reason: string | null;
  }[];
};

export const isQuoteReference = (reference: string) => /^QUOTE-[A-F0-9]{16}$/.test(reference);

export async function financeRequest(path: string, body?: Record<string, string>) {
  await requireUser("finance");
  const token = (await cookies()).get("cp_session")?.value ?? "";
  return fetch(`${backendBase("buyer-rfq")}/api/v1/buyer-rfq/finance/quotes${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers: { Cookie: `cp_session=${encodeURIComponent(token)}`, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
    signal: AbortSignal.timeout(10000),
  }).catch(() => null);
}
