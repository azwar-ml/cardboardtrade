import { randomUUID } from "node:crypto";
import Link from "next/link";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import BoxDimensions from "@/components/BoxDimensions";
import { buyerCookie, buyerPortal } from "@/lib/trade/buyer-portal";

export const metadata = { title: "Customer workspace | Cardboard Package", robots: { index: false, follow: false } };
const route = "/buyer";
const field = (form: FormData, key: string) => String(form.get(key) ?? "");

type Account = { company: string; country: string; requests: { id: string; state: string }[] };

function finish(key: "error" | "notice", message: string): never {
  const query = new URLSearchParams({ [key]: message.slice(0, 280) });
  redirect(`${route}?${query}`);
}

async function write(path: string, method: string, payload?: object) {
  const response = await buyerPortal(path, method, payload).catch(() => null);
  if (!response) finish("error", "The buyer service is temporarily unavailable.");
  const result = await response.json().catch(() => ({}));
  if (!response.ok) finish("error", typeof result.detail === "string" ? result.detail : "Check the entered information and try again.");
  return result;
}

async function signOut() {
  "use server";
  const response = await buyerPortal("/logout", "POST").catch(() => null);
  if (response && !response.ok && response.status !== 401) finish("error", "Could not sign out. Try again.");
  (await cookies()).delete(buyerCookie);
  redirect("/login?account=buyer");
}

async function submit(form: FormData) {
  "use server";
  const custom = form.get("mode") === "box";
  const quantity = field(form, "quantity");
  const data = await write("/requests", "POST", {
    specification: {
      product: field(form, "product"), material: field(form, "material"),
      quantity: quantity ? Number(quantity) : null,
      dimensions_mm: custom ? ["length", "width", "height"].map(axis => Number(form.get(axis))) : null,
    },
    request_key: field(form, "request_key"), delivery_location: field(form, "delivery_location"),
    delivery_date: field(form, "delivery_date") || null, message: field(form, "message"), contact: field(form, "contact"),
  });
  finish("notice", `Quote request ${data.rfq_id} received.`);
}

function RequestForm({ custom, country }: { custom: boolean; country: string }) {
  return <form action={submit} className="grid content-start gap-3 rounded-lg border border-line bg-paper p-5">
    <h2 className="font-display text-2xl">{custom ? "Design a box in 3D" : "Describe what you need"}</h2>
    <input name="mode" type="hidden" value={custom ? "box" : "description"} />
    <input name="request_key" type="hidden" value={randomUUID()} />
    <label className="grid gap-1 text-sm">Packaging type<input name="product" className="field" maxLength={160} required /></label>
    <label className="grid gap-1 text-sm">Material, if known<input name="material" className="field" maxLength={100} /></label>
    {custom && <BoxDimensions />}
    <label className="grid gap-1 text-sm">Quantity (pieces)<input name="quantity" className="field" type="number" min={1} max={100000000} required={custom} /></label>
    <label className="grid gap-1 text-sm">Full delivery address including country<input name="delivery_location" className="field" maxLength={250} placeholder={`Street, City, ${country}`} required /></label>
    <label className="grid gap-1 text-sm">Requested delivery date<input name="delivery_date" className="field" type="date" /></label>
    <label className="grid gap-1 text-sm">Requirements or questions<textarea name="message" className="field" maxLength={3000} /></label>
    <label className="grid gap-1 text-sm">Contact preference<select name="contact" className="field">
      <option value="in_app">Reply here</option><option value="call">Request a call</option><option value="meeting">Request a meeting</option>
    </select></label>
    <button className="btn btn-ink justify-self-start">Submit quote request</button>
  </form>;
}

export default async function BuyerPage({ searchParams }: { searchParams: Promise<{ error?: string; notice?: string }> }) {
  const hasSession = Boolean((await cookies()).get(buyerCookie));
  if (!hasSession) redirect("/#contact");
  const [response, q] = await Promise.all([buyerPortal("/account").catch(() => null), searchParams]);
  if (response?.status === 401) redirect("/login?account=buyer");
  const account = response?.ok ? await response.json() as Account : null;
  return <main id="main" className="wrap grid gap-5 py-12">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="font-display text-4xl font-semibold">Your packaging requests</h1>
      <form action={signOut}><button className="btn btn-line">Sign out</button></form>
    </div>
    {q.error && <p role="alert" className="text-red-800">{q.error.slice(0, 280)}</p>}
    {q.notice && <p role="status">{q.notice.slice(0, 280)}</p>}
    {account ? <>
      <section className="rounded-lg border border-line p-4">
        <h2 className="font-display text-2xl">Conversations and deliveries</h2>
        {account.requests.length ? <ul className="mt-3 space-y-2">{account.requests.map((request) =>
          <li key={request.id}><Link href={`/buyer/requests/${request.id}`} className="underline">{request.id} · {request.state}</Link></li>)}</ul>
          : <p className="mt-2">Send your requirements to start a conversation with your account manager.</p>}
      </section>
      <div className="grid gap-4 lg:grid-cols-2">
        <RequestForm custom={false} country={account.country} />
        <RequestForm custom country={account.country} />
      </div>
    </> : <p role="alert">The account service is temporarily unavailable.</p>}
  </main>;
}
