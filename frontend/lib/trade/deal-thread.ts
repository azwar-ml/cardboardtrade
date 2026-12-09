import "server-only";
import { Buffer } from "node:buffer";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { backendBase } from "./backend-proxy";
import { buyerPortal } from "./buyer-portal";
import { requireUser } from "./auth";

export type DealEvent = {
  id: number;
  sender: "buyer" | "staff";
  kind: "message" | "appointment_requested" | "appointment_confirmed" | "appointment_cancelled";
  created_at: string;
  payload: { text?: string; starts_at?: string; method?: "call" | "meeting"; duration?: number; note?: string; link?: string };
};

export type BuyerQuote = {
  reference: string; response: "accepted" | "declined" | null;
  payload: { product: string; quantity: number; unit: string; delivery_location: string; incoterm: string;
    ship_date: string; currency: string; total: string; valid_until: string };
};

export type ShipmentBooking = {
  quote_reference: string; provider_name: string; booking_number: string;
  origin_hub: string; confirmed_on: string; destination: string; evidence_reference: string;
  stage: string; next_stage: string | null;
  handoffs: { status: string; created_at: string; evidence_reference: string; carrier_release_reference: string }[];
};

export type Deal = {
  rfq_id: string; company: string; state: string; message: string; contact: string;
  events: DealEvent[]; appointment: DealEvent | null;
  staff_id?: number | null; assignees?: { id: number; name: string }[]; can_publish_quote?: boolean;
  quotes?: BuyerQuote[]; quote?: BuyerQuote | null;
  shipments?: ShipmentBooking[];
  documents: { id: string; name: string; sender: "buyer" | "staff"; created_at: string;
    review_id: number | null; decision: "approved" | "changes_requested" | null;
    review_note: string | null; reviewed_at: string | null }[];
  delivery: { status: string; expected_date: string | null; tracking_reference: string; note: string;
    created_at: string; proof_document_id: string | null; proof_document_name: string | null;
    shipment_reference: string | null }[];
};

export function dealQuotes(deal: Deal) {
  return deal.quotes ?? (deal.quote ? [deal.quote] : []);
}

export const validDealId = (id: string) => /^RFQ-[A-F0-9]{16}$/.test(id);

export async function staffDeal(path: string, body?: object, extraHeaders: Record<string, string> = {}) {
  await requireUser("buyerConversation");
  const token = (await cookies()).get("cp_session")?.value ?? "";
  return fetch(backendBase("buyer-rfq") + "/api/v1/buyer-rfq/deal-threads" + path, {
    method: body === undefined ? "GET" : "POST",
    headers: { Cookie: `cp_session=${encodeURIComponent(token)}`, ...(body === undefined ? {} : { "Content-Type": "application/json" }), ...extraHeaders },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
    signal: AbortSignal.timeout(10000),
  });
}

export async function buyerDeal(path: string, body?: object) {
  return buyerPortal("/requests" + path, body === undefined ? "GET" : "POST", body);
}

export async function saveDeal(scope: "buyer" | "staff", id: string, path: string, body: object) {
  if (!validDealId(id)) throw new Error("Invalid RFQ reference");
  if (scope === "staff") await requireUser("buyerConversation");
  const fetchDeal = scope === "staff" ? staffDeal : buyerDeal;
  const back = scope === "staff" ? "/console/buyer-conversations" : "/buyer/requests";
  const response = await fetchDeal(`/${id}${path}`, body).catch(() => null);
  const result = await response?.json().catch(() => null);
  if (!response?.ok) {
    const message = typeof result?.detail === "string" ? result.detail : "Unable to save. Check the information and retry.";
    redirect(`${back}/${id}?${new URLSearchParams({ error: message.slice(0, 280) })}`);
  }
  redirect(`${back}/${id}`);
}

export const formText = (form: FormData, name: string) => String(form.get(name) ?? "");

export async function shareDocument(scope: "buyer" | "staff", id: string, form: FormData) {
  if (!validDealId(id)) throw new Error("Invalid RFQ reference");
  if (scope === "staff") await requireUser("buyerConversation");
  const file = form.get("document");
  if (!(file instanceof File) || !file.size || file.size > 5 * 1024 * 1024) {
    const root = scope === "staff" ? "/console/buyer-conversations" : "/buyer/requests";
    redirect(`${root}/${id}?error=${encodeURIComponent("Choose a PDF no larger than 5 MB.")}`);
  }
  await saveDeal(scope, id, "/documents", {
    id: formText(form, "document_id"), name: file.name, content: Buffer.from(await file.arrayBuffer()).toString("base64"),
  });
}

export function appointmentForm(form: FormData) {
  const local = formText(form, "starts_at");
  return { action_key: formText(form, "action_key"), expected_id: Number(form.get("expected_id")) || null,
    method: formText(form, "method"), starts_at: /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(local) ? local + ":00Z" : "",
    duration: Number(form.get("duration")), note: formText(form, "note"), link: formText(form, "link") };
}
