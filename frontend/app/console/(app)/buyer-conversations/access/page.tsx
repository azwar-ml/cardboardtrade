import Link from "next/link";
import { cookies } from "next/headers";
import InviteLink, { type InviteState } from "@/components/console/InviteLink";
import { PageHead, Panel } from "@/components/console/ui";
import { requireUser } from "@/lib/trade/auth";
import { backendBase } from "@/lib/trade/backend-proxy";
import { attempt } from "@/lib/trade/supplier-workspace";

async function issue(_previous: InviteState, form: FormData): Promise<InviteState> {
  "use server";
  await requireUser("buyerAccess");
  const origin = URL.parse(process.env.SUPPLIER_PUBLIC_URL ?? "");
  if (!origin || origin.username || origin.password || (origin.protocol !== "https:" &&
      !(origin.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]"].includes(origin.hostname)))) {
    return { error: "The application URL is unavailable. Check the server configuration." };
  }
  const session = (await cookies()).get("cp_session")?.value ?? "";
  const details = Object.fromEntries(["company", "email", "country"].map((name) => [name, String(form.get(name) ?? "")]));
  const enquiryReference = String(form.get("enquiry_reference") ?? "").trim().toUpperCase();
  const result = await attempt(fetch(backendBase("buyer-rfq") + "/api/v1/buyer-portal/staff/invitations", {
    method: "POST", headers: { "Content-Type": "application/json", Cookie: `cp_session=${encodeURIComponent(session)}` },
    body: JSON.stringify({ ...details, enquiry_reference: enquiryReference || null }), cache: "no-store", signal: AbortSignal.timeout(10000),
  }));
  if (!result.ok) return { error: result.detail };
  const token = result.data.token;
  if (typeof token !== "string" || !/^[A-Za-z0-9_-]{43}$/.test(token)) return { error: "The invitation could not be created." };
  const url = new URL("/buyer/setup", origin);
  url.searchParams.set("token", token);
  return { url: url.href };
}

export default async function BuyerAccessPage() {
  await requireUser("buyerAccess");
  return <>
    <Link className="mb-4 inline-block underline" href="/console/buyer-conversations">Back to buyer conversations</Link>
    <PageHead title="Invite a buyer" sub="Give your customer private access to conversations, documents and delivery updates." />
    <Panel className="max-w-xl p-5">
      <InviteLink action={issue} linkLabel="Buyer invitation link">
        <label className="grid w-full gap-1 text-sm">Company name<input className="field" name="company" required minLength={2} maxLength={160} /></label>
        <label className="grid w-full gap-1 text-sm">Business email<input className="field" name="email" type="email" required maxLength={254} /></label>
        <label className="grid w-full gap-1 text-sm">Delivery country<input className="field" name="country" required minLength={2} maxLength={100} /></label>
        <label className="grid w-full gap-1 text-sm">Quote request reference (optional)<input className="field" name="enquiry_reference" maxLength={20} /></label>
      </InviteLink>
    </Panel>
  </>;
}
