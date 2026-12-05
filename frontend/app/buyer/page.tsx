import { randomUUID } from "node:crypto";
import Link from "next/link";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import Header from "@/components/Header";
import Footer from "@/components/Footer";
import BoxDimensions from "@/components/BoxDimensions";
import { buyerCookie, buyerPortal } from "@/lib/trade/buyer-portal";

export const metadata = { title: "Buyer account | Cardboard Package" };
const route = "/buyer";
const itemRef = (value: unknown) => typeof value === "string" && /^CP-[A-F0-9]{12}$/.test(value) ? value : "";
const field = (form: FormData, key: string) => String(form.get(key) ?? "");

type CartItem = { id: number; reference?: string; product: string; quantity: number; dimensions_mm?: number[] | null };
type Account = { company: string; country: string; cart: CartItem[]; requests: { id: string; state: string }[] };

function finish(key: "error" | "notice", message: string, reference = ""): never {
  const query = new URLSearchParams({ [key]: message.slice(0, 280) });
  if (reference) query.set("item", reference);
  redirect(`${route}?${query}`);
}

async function write(path: string, method: string, payload?: object, reference = "") {
  const response = await buyerPortal(path, method, payload).catch(() => null);
  if (!response) finish("error", "The buyer service is temporarily unavailable.", reference);
  const result = await response.json().catch(() => ({}));
  if (!response.ok) finish("error", typeof result.detail === "string" ? result.detail : "Check the entered information and try again.", reference);
  return result;
}

async function authenticate(form: FormData) {
  "use server";
  const reference = itemRef(form.get("item"));
  const credentials = { email: field(form, "email"), password: field(form, "password") };
  const create = form.get("mode") === "register";
  const result = await write(create ? "/register" : "/login", "POST", create
    ? { ...credentials, company: field(form, "company"), country: field(form, "country") } : credentials, reference);
  if (typeof result.token !== "string") finish("error", "Your account session could not be started.", reference);
  (await cookies()).set(buyerCookie, result.token, { httpOnly: true, sameSite: "lax", secure: process.env.NODE_ENV === "production", maxAge: 604800, path: "/" });
  redirect(reference ? `${route}?item=${reference}` : route);
}

async function signOut() {
  "use server";
  const response = await buyerPortal("/logout", "POST").catch(() => null);
  if (response && !response.ok && response.status !== 401) finish("error", "Could not sign out. Try again.");
  (await cookies()).delete(buyerCookie);
  redirect(route);
}

async function add(form: FormData) {
  "use server";
  const reference = itemRef(form.get("item"));
  const quantity = Number(form.get("quantity"));
  if (form.get("item") && !reference) finish("error", "Select a current catalog item.");
  await write("/cart", "POST", reference ? { reference, quantity } : {
    product: field(form, "product"), material: field(form, "material"), quantity,
    dimensions_mm: ["length", "width", "height"].map((axis) => Number(form.get(axis))),
  }, reference);
  finish("notice", "Added to your quote cart.");
}

async function remove(id: number) {
  "use server";
  await write(`/cart/${id}`, "DELETE");
  finish("notice", "Removed from your quote cart.");
}

async function submit(form: FormData) {
  "use server";
  const data = await write("/requests", "POST", {
    request_key: field(form, "request_key"), delivery_location: field(form, "delivery_location"),
    delivery_date: field(form, "delivery_date") || null, message: field(form, "message"), contact: field(form, "contact"),
  });
  finish("notice", `Quote request ${data.rfq_id} received.`);
}

function AuthForm({ create, reference }: { create: boolean; reference: string }) {
  return <form action={authenticate} className="grid content-start gap-3 rounded-lg border border-line bg-paper p-5">
    <h2 className="font-display text-2xl">{create ? "Create a buyer account" : "Buyer sign in"}</h2>
    <input type="hidden" name="mode" value={create ? "register" : "login"} />
    <input type="hidden" name="item" value={reference} />
    {create && <>
      <label className="grid gap-1 text-sm">Company<input name="company" className="field" maxLength={160} required /></label>
      <label className="grid gap-1 text-sm">Delivery country<input name="country" className="field" maxLength={100} required /></label>
    </>}
    <label className="grid gap-1 text-sm">Email<input name="email" type="email" autoComplete="username" className="field" maxLength={254} required /></label>
    <label className="grid gap-1 text-sm">Password<input name="password" type="password" className="field" autoComplete={create ? "new-password" : "current-password"} minLength={12} maxLength={128} required /></label>
    <button className="btn btn-ink justify-self-start">{create ? "Create account" : "Sign in"}</button>
  </form>;
}

export default async function BuyerPage({ searchParams }: { searchParams: Promise<{ item?: string; error?: string; notice?: string }> }) {
  const q = await searchParams;
  const reference = itemRef(q.item);
  const hasSession = Boolean((await cookies()).get(buyerCookie));
  const response = hasSession ? await buyerPortal("/account").catch(() => null) : undefined;
  const account = response?.ok ? await response.json() as Account : null;
  return <>
    <Header lightSurface />
    <main id="main" className="wrap grid gap-5 py-24">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="font-display text-4xl font-semibold">{account ? "Your quote cart" : "Buyer account"}</h1>
        <div className="flex items-center gap-3"><Link href="/catalog" className="btn btn-line">Browse catalog</Link>
          {account && <form action={signOut}><button className="btn btn-line">Sign out</button></form>}</div>
      </div>
      {q.error && <p role="alert" className="text-red-800">{q.error.slice(0, 280)}</p>}
      {q.notice && <p role="status">{q.notice.slice(0, 280)}</p>}
      {hasSession && (!response || response.status >= 500) ? <p role="alert">The buyer service is temporarily unavailable.</p>
        : !account ? <div className="grid gap-4 md:grid-cols-2"><AuthForm create={false} reference={reference} /><AuthForm create reference={reference} /></div>
        : <>
          {reference && <form action={add} className="flex flex-wrap items-end gap-3 rounded-lg border border-line p-4">
            <input type="hidden" name="item" value={reference} />
            <p className="self-center text-sm">Catalog reference {reference}</p>
            <label className="grid gap-1 text-sm">Catalog quantity<input className="field w-32" name="quantity" type="number" defaultValue={1} min={1} max={100000000} required /></label>
            <button className="btn btn-ink">Add catalog item</button>
          </form>}
          <div className="grid gap-4 lg:grid-cols-2">
            <form action={add} className="grid content-start gap-3 rounded-lg border border-line bg-paper p-5">
              <h2 className="font-display text-2xl">Custom box</h2>
              <label className="grid gap-1 text-sm">Product<input name="product" className="field" maxLength={160} required /></label>
              <label className="grid gap-1 text-sm">Material<input name="material" className="field" maxLength={100} required /></label>
              <BoxDimensions />
              <label className="grid gap-1 text-sm">Custom box quantity<input name="quantity" className="field" type="number" min={1} max={100000000} required /></label>
              <button className="btn btn-ink justify-self-start">Add custom box</button>
            </form>
            <section className="grid content-start gap-4 rounded-lg border border-line p-5">
              <h2 className="font-display text-2xl">Items for quotation</h2>
              {account.cart.length === 0 ? <p>Your quote cart is empty.</p> : <>
                <ul className="grid gap-2">{account.cart.map((line) => <li key={line.id} className="flex items-center justify-between gap-3 border-b border-line py-2">
                  <div><b>{line.product}</b><p className="text-sm">{line.quantity} pcs {line.dimensions_mm && `· ${line.dimensions_mm.join(" × ")} mm`}</p></div>
                  <form action={remove.bind(null, line.id)}><button className="underline" aria-label={`Remove ${line.product}`}>Remove</button></form>
                </li>)}</ul>
                <form action={submit} className="grid gap-3">
                  <input name="request_key" type="hidden" value={randomUUID()} />
                  <label className="grid gap-1 text-sm">Full delivery address including country<input name="delivery_location" className="field" maxLength={250} placeholder={`Street, City, ${account.country}`} required /></label>
                  <label className="grid gap-1 text-sm">Requested delivery date<input name="delivery_date" className="field" type="date" /></label>
                  <label className="grid gap-1 text-sm">Message<textarea name="message" className="field" maxLength={3000} /></label>
                  <label className="grid gap-1 text-sm">Contact preference<select name="contact" className="field">
                    <option value="in_app">Reply in the application</option><option value="call">Request a call</option><option value="meeting">Request a meeting</option>
                  </select></label>
                  <button className="btn btn-ink justify-self-start">Submit quote request</button>
                </form>
              </>}
            </section>
          </div>
          <section className="rounded-lg border border-line p-5">
            <h2 className="font-display text-2xl">Submitted requests</h2>
            {account.requests.length ? <ul className="mt-3 space-y-2">{account.requests.map((request) => <li key={request.id}><Link href={`/buyer/requests/${request.id}`} className="underline">{request.id} · {request.state}</Link></li>)}</ul> : <p className="mt-2">No requests yet.</p>}
          </section>
        </>}
    </main>
    <Footer />
  </>;
}
