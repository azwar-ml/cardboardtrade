import Link from "next/link";
import { cookies } from "next/headers";
import { notFound, redirect } from "next/navigation";
import { portal, supplierCookie } from "@/lib/trade/supplier-portal";

export const metadata = { title: "Supplier Portal | Cardboard Package", referrer: "no-referrer" };

/** The backend message for a failed call, so the person sees the real reason instead of a generic line. */
async function detailOf(response: Response | null): Promise<string> {
  if (!response) return "The service could not be reached. Try again in a moment.";
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return body.detail.slice(0, 200);
    if (Array.isArray(body.detail)) return "Check the highlighted values: a required field is missing or invalid.";
  } catch { /* no body */ }
  return `The service answered with status ${response.status}.`;
}

const authPages = {
  login: "Supplier sign-in",
  register: "Activate supplier account",
  "forgot-password": "Request password reset",
  "reset-password": "Set a new password",
} as const;

const sections = {
  dashboard: "Dashboard", profile: "Company profile", documents: "Business documents", products: "Products",
  catalogs: "Catalog uploads", inventory: "Stock and pricing", messages: "Communications", settings: "Account settings",
} as const;

const kinds: Record<string, string> = {
  profile: "company", documents: "document", products: "product", catalogs: "catalog", inventory: "stock", messages: "message",
};

async function authenticate(section: keyof typeof authPages, form: FormData) {
  "use server";
  if (!Object.hasOwn(authPages, section)) notFound();
  const body = Object.fromEntries(["email", "password", "token"].filter((key) => form.has(key)).map((key) => [key, form.get(key)]));
  const response = await portal(`/${section}`, body, "public").catch(() => null);
  if (!response?.ok) {
    const token = String(body.token ?? "");
    const query = new URLSearchParams({ error: "1", msg: await detailOf(response) });
    if (/^[A-Za-z0-9_-]{43}$/.test(token)) query.set("token", token);
    redirect(`/supplier/${section}?${query}`);
  }
  if (section === "login") {
    const token = response.headers.get("set-cookie")?.match(/^cp_supplier_session=([A-Za-z0-9_-]{43});/)?.[1];
    if (!token) redirect("/supplier/login?error=1");
    (await cookies()).set(supplierCookie, token, { httpOnly: true, sameSite: "strict", secure: process.env.NODE_ENV === "production", path: "/", maxAge: 43200 });
    redirect("/supplier/dashboard");
  }
  if (section === "forgot-password") redirect("/supplier/forgot-password?sent=1");
  redirect("/supplier/login?ready=1");
}

async function signOut() {
  "use server";
  await portal("/logout", {}).catch(() => null);
  (await cookies()).delete(supplierCookie);
  redirect("/supplier/login");
}

async function submit(section: string, form: FormData) {
  "use server";
  const kind = kinds[section];
  if (!kind || !Object.hasOwn(kinds, section)) notFound();
  let endpoint = `/records/${kind}`;
  let body: Record<string, unknown>;
  if (kind === "document" || kind === "catalog") {
    const file = form.get("file");
    if (!(file instanceof File) || file.size < 1 || file.size > 2 * 1024 * 1024) redirect(`/supplier/${section}?error=1`);
    body = { name: file.name, content: Buffer.from(await file.arrayBuffer()).toString("base64") };
    endpoint = `/files/${kind}`;
  } else {
    body = Object.fromEntries([...form.entries()].filter(([key, value]) => !key.startsWith("$") && typeof value === "string" && value !== ""));
    if (section === "profile") body.key = "profile";
    if (section === "messages") body.key = crypto.randomUUID();
  }
  const response = await portal(endpoint, body).catch(() => null);
  if (response?.ok) redirect(`/supplier/${section}?saved=1`);
  if (response?.status === 401) redirect("/supplier/login");
  redirect(`/supplier/${section}?${new URLSearchParams({ error: "1", msg: await detailOf(response) })}`);
}

const productFamilies = ["Corrugated cartons / RSC", "Mailer boxes", "Folding cartons", "Duplex board boxes", "Die-cut boxes", "Trays and dividers", "Other"];
const input = "w-full rounded border border-line bg-paper px-3 py-2";
type RecordRow = { id: number; kind: string; revision_id: number; natural_key: string; decision: string | null; reason: string | null; payload: Record<string, string | number> };
type List = { items: RecordRow[]; more: boolean };

export default async function SupplierPage({ params, searchParams }: {
  params: Promise<{ section: string }>; searchParams: Promise<{ token?: string; msg?: string; error?: string; ready?: string; sent?: string; saved?: string; page?: string }>;
}) {
  const { section } = await params;
  const query = await searchParams;
  if (Object.hasOwn(authPages, section)) {
    const auth = section as keyof typeof authPages;
    const needsToken = auth === "register" || auth === "reset-password";
    const token = typeof query.token === "string" && /^[A-Za-z0-9_-]{43}$/.test(query.token) ? query.token : "";
    return <main className="wrap max-w-xl py-12">
      <Link href="/" className="underline">Cardboard Package</Link>
      <h1 className="my-6 font-display text-3xl font-semibold">{authPages[auth]}</h1>
      {query.error && <p role="alert" className="mb-4 text-red-800">{query.msg ? query.msg.slice(0, 200) : "The request could not be completed."} Check your details or ask for a new link.</p>}
      {query.sent && <p role="status" className="mb-4">If the email is registered, a reset link will be sent.</p>}
      {query.ready && <p role="status" className="mb-4">Your password is set. Sign in to continue.</p>}
      {needsToken && !token ? <p>Open the secure link from your supplier email.</p> :
        <form action={authenticate.bind(null, auth)} className="grid gap-4 rounded-lg border border-line bg-paper p-6">
          {needsToken ? <input type="hidden" name="token" value={token} /> : <label>Email<input name="email" type="email" className={input} required maxLength={254} autoComplete="username" /></label>}
          {auth !== "forgot-password" && <label>Password<input type="password" name="password" className={input} required minLength={needsToken ? 12 : undefined} maxLength={128} autoComplete={needsToken ? "new-password" : "current-password"} /></label>}
          <button className="btn btn-ink justify-self-start">Continue</button>
        </form>}
      <Link className="mt-4 inline-block underline" href={auth === "login" ? "/supplier/forgot-password" : "/supplier/login"}>{auth === "login" ? "Forgot password" : "Supplier sign-in"}</Link>
    </main>;
  }
  if (!Object.hasOwn(sections, section)) notFound();
  const account = await portal("/me").catch(() => null);
  if (account?.status === 401) redirect("/supplier/login");
  if (!account?.ok) return <main className="wrap py-12"><p role="alert" className="text-red-800">The Supplier Portal could not load your account. {await detailOf(account ?? null)}</p><Link className="mt-3 inline-block underline" href={`/supplier/${section}`}>Retry</Link></main>;
  const supplier = await account.json() as { name: string; email: string; verification: string; profile_completion: number; products: number; approved_products: number; changes_requested: number };
  const page = Math.min(100000, Math.max(1, Number.parseInt(query.page ?? "", 10) || 1));
  const kind = kinds[section];
  const recordResponse = section === "settings" ? null : await portal(`/records?${new URLSearchParams({ ...(kind ? { kind } : {}), page: String(page) })}`).catch(() => null);
  const list = recordResponse?.ok ? await recordResponse.json() as List : null;
  const productsResponse = section === "inventory" ? await portal("/records?kind=product").catch(() => null) : null;
  const products = productsResponse?.ok ? (await productsResponse.json() as List).items : [];
  const feedbackResponse = section === "dashboard" ? await portal("/records").catch(() => null) : null;
  const feedback = feedbackResponse?.ok ? (await feedbackResponse.json() as List).items.filter((row) => row.decision === "Changes requested" || row.decision === "Rejected") : [];
  const isFile = section === "documents" || section === "catalogs";
  const company = section === "profile" ? list?.items[0] : undefined;
  return <main className="wrap grid min-h-screen items-start gap-6 py-8 lg:grid-cols-[220px_1fr]">
    <aside className="rounded-lg border border-line bg-paper p-4">
      <Link href="/supplier/dashboard" className="font-display text-lg font-semibold">Cardboard Package</Link>
      <nav aria-label="Supplier Portal" className="my-4 flex flex-wrap gap-1 lg:grid">
        {Object.entries(sections).map(([slug, label]) => <Link key={slug} aria-current={slug === section ? "page" : undefined} href={`/supplier/${slug}`} className={`rounded px-2 py-2 text-sm ${slug === section ? "bg-bone font-semibold" : "hover:bg-bone"}`}>{label}</Link>)}
      </nav>
      <form action={signOut}><button className="underline">Sign out</button></form>
    </aside>
    <section className="min-w-0">
      <h1 className="font-display text-3xl font-semibold">{sections[section as keyof typeof sections]}</h1>
      <p className="mt-1 text-stone">{supplier.name}</p>
      {section === "dashboard" && <dl className="mt-4 grid gap-3 rounded border border-line bg-paper p-4 sm:grid-cols-2">
        <div><dt>Profile completion</dt><dd>{supplier.profile_completion}%</dd></div>
        <div><dt>Company verification</dt><dd>{supplier.verification}</dd></div>
        <div><dt>Approved products</dt><dd>{supplier.approved_products} of {supplier.products}</dd></div>
        <div><dt>Submissions with changes requested</dt><dd>{supplier.changes_requested}</dd></div>
      </dl>}
      {section === "dashboard" && <div className="mt-4 rounded border border-line bg-paper p-4">
        <h2 className="font-semibold">Feedback from our review team</h2>
        {feedback.length === 0 ? <p className="mt-1 text-sm text-stone">Nothing needs your attention.</p> : <ul className="mt-2 grid gap-2">{feedback.map((row) => <li key={row.id} className="text-sm"><b className="font-medium">{row.payload.title}</b> ({row.kind}): {row.decision}. <span className="whitespace-pre-wrap">{row.reason}</span> <Link className="underline" href={`/supplier/${Object.entries(kinds).find(([, k]) => k === row.kind)?.[0] ?? "dashboard"}`}>Open</Link></li>)}</ul>}
      </div>}
      {query.error && <p role="alert" className="mt-3 text-red-800">Not saved. {query.msg ? query.msg.slice(0, 200) : "Check the required fields and file limits."}</p>}
      {query.saved && <p role="status" className="mt-3">Submission saved.</p>}
      {section === "settings" ? <p className="mt-4">{supplier.email} · Email verified · <Link href="/supplier/forgot-password" className="underline">Reset password</Link></p> : <>
        {!list && <p role="alert" className="mt-4 text-red-800">Records could not be loaded ({recordResponse ? `status ${recordResponse.status}` : "service not reachable"}). <Link className="underline" href={`/supplier/${section}`}>Retry</Link></p>}
        {section === "catalogs" && <p className="mt-4"><Link href="/api/supplier-template" className="underline">Download supplier template</Link></p>}
        {kind && <form action={submit.bind(null, section)} className="my-5 grid gap-3 rounded-lg border border-line bg-paper p-5">
          {isFile ? <label>{section === "documents" ? "Company evidence PDF" : "CSV, XLSX, or PDF catalog"} up to 2 MB<input className={input} type="file" name="file" required accept={section === "documents" ? ".pdf" : ".csv,.xlsx,.pdf"} /></label> : <>
            <label>{section === "profile" ? "Company name" : "Title"}<input className={input} name="title" required maxLength={160} defaultValue={company?.payload.title ?? (section === "profile" ? supplier.name : undefined)} /></label>
            {section !== "profile" && section !== "messages" && <label>{section === "products" ? "Product SKU" : "Stock lot reference"}<input className={input} name="key" required maxLength={100} /></label>}
            <label>{section === "profile" ? "Registration, locations, capacity, certifications and export experience" : "Details"}<textarea className={input} name="details" rows={4} maxLength={4000} defaultValue={company?.payload.details} /></label>
            {section === "profile" && <div className="grid gap-3 sm:grid-cols-2">
              <label>Operating country<select className={input} name="country" required defaultValue="Pakistan"><option value="Pakistan">Pakistan</option></select></label>
              <label>Facility address in Pakistan<input className={input} name="facility_address" required minLength={5} maxLength={300} defaultValue={company?.payload.facility_address} /></label>
              {[["registration", "Company registration", 100], ["tax_registration", "NTN or STRN", 100], ["city", "City", 100], ["representative", "Representative", 120], ["phone", "Business phone", 40], ["website", "Website", 250]].map(([name, label, max]) =>
                <label key={name}>{label}<input className={input} name={String(name)} maxLength={Number(max)} defaultValue={company?.payload[String(name)]} /></label>)}
            </div>}
            {section === "products" && <div className="grid gap-3 sm:grid-cols-2">
              <label>Product category<select className={input} name="category" defaultValue=""><option value="">Select (optional)</option>{productFamilies.map((family) => <option key={family}>{family}</option>)}</select></label>
              <label>Material<input className={input} name="material" maxLength={120} placeholder="e.g. Kraft liner, duplex board" /></label>
              <label>Board build<input className={input} name="board_build" maxLength={60} placeholder="e.g. K150/T125/K150" /></label>
              <label>Flute<select className={input} name="flute" defaultValue=""><option value="">None or unknown</option>{["A", "B", "C", "E", "F", "BC", "EB"].map((flute) => <option key={flute}>{flute}</option>)}</select></label>
              <label>Ply<select className={input} name="ply" defaultValue=""><option value="">Unknown</option>{[3, 5, 7].map((ply) => <option key={ply}>{ply}</option>)}</select></label>
              <label>GSM<input className={input} name="gsm" type="number" min={1} max={10000} /></label>
              <fieldset className="grid gap-3 sm:col-span-2 sm:grid-cols-4"><legend className="text-sm">Size (optional)</legend>
                {[["length", "Length"], ["width", "Width"], ["height", "Height"]].map(([name, label]) =>
                  <label key={name}>{label}<input className={input} name={name} type="number" step="any" min={0.1} max={100000} /></label>)}
                <label>Unit<select className={input} name="dim_unit" defaultValue="mm"><option>mm</option><option>cm</option><option>in</option></select></label>
              </fieldset>
              <label>Weight per piece in grams<input className={input} name="unit_g" type="number" min={1} max={100000} /></label>
            </div>}
            {section === "inventory" && <div className="grid gap-3 sm:grid-cols-2">
              <label>Product<select className={input} name="parent_id" required><option value="">Select a product</option>{products.map((product) => <option key={product.id} value={product.id}>{product.payload.title}</option>)}</select></label>
              <label>Availability<select className={input} name="availability"><option>Ready stock</option><option>Made to order</option></select></label>
              <label>Quantity unit<select className={input} name="unit" defaultValue="pieces"><option value="pieces">Pieces</option><option value="bundles">Bundles</option><option value="kg">Kilograms</option><option value="tonnes">Tonnes</option></select></label>
              {[["quantity", "Quantity or production capacity", 0, true], ["moq", "Minimum order quantity", 1, true], ["lead_days", "Lead time in days", 0, false]].map(([name, label, min, req]) =>
                <label key={String(name)}>{label}<input className={input} type="number" name={String(name)} min={Number(min)} required={Boolean(req)} /></label>)}
              <label>Weight in kg<input className={input} name="weight_kg" type="number" step="any" min={0.001} /></label>
              <label>Weight is<select className={input} name="weight_basis" defaultValue="per_unit"><option value="per_unit">kg per unit</option><option value="per_1000">kg per 1000 units</option></select></label>
              <label>Volume in CBM per 1000 (or give carton size below)<input className={input} name="cbm_per_1000" type="number" step="any" min={0.001} /></label>
              {[["length_mm", "Carton length in mm"], ["width_mm", "Carton width in mm"], ["height_mm", "Carton height in mm"]].map(([name, label]) =>
                <label key={name}>{label}<input className={input} type="number" name={name} min={1} /></label>)}
              <label>Unit price<input className={input} name="price" required inputMode="decimal" /></label>
              <label>Price currency<select name="currency" required className={input}>{["PKR", "USD", "EUR", "GBP", "AED"].map((currency) => <option key={currency}>{currency}</option>)}</select></label>
              <label>Price valid through<input className={input} name="valid_until" type="date" required /></label>
              <label>Stock confirmed on<input className={input} name="confirmed" type="date" required /></label>
              <label>Warehouse location<input className={input} name="warehouse" required maxLength={160} /></label>
              <label>Confirmation evidence<input className={input} name="evidence" required maxLength={1000} /></label>
            </div>}
          </>}
          <button className="btn btn-ink justify-self-start">Save submission</button>
        </form>}
        {list && !list.items.length && <p className="mt-4 text-stone">No records have been submitted here.</p>}
        <ul className="mt-4 grid gap-3">{list?.items.map((row) => <li key={row.id} className="rounded border border-line bg-paper p-4">
          <div className="font-semibold">{row.payload.title}</div>
          <p className="text-sm text-stone">{row.kind === "message" ? "Recorded" : row.decision ?? "Pending review"}</p>
          {row.reason && <p className="whitespace-pre-wrap text-sm">{row.reason}</p>}
          {row.kind === "stock" && <p className="text-sm text-stone">{row.payload.quantity} {row.payload.unit ?? "pieces"}{row.payload.price ? ` · ${row.payload.price} ${row.payload.currency ?? ""}` : ""}{row.payload.warehouse ? ` · ${row.payload.warehouse}` : ""}</p>}
          {row.kind === "product" && <p className="text-sm text-stone">{[row.payload.category, row.payload.board_build, row.payload.flute && `${row.payload.flute}-flute`, row.payload.ply && `${row.payload.ply}-ply`, row.payload.gsm && `${row.payload.gsm} gsm`, row.payload.length && `${row.payload.length}×${row.payload.width ?? "?"}×${row.payload.height ?? "?"} ${row.payload.dim_unit ?? "mm"}`].filter(Boolean).join(" · ")}</p>}
          {row.payload.details && <p className="whitespace-pre-wrap text-sm">{row.payload.details}</p>}
          {row.payload.sha256 && <a className="underline" href={`/api/supplier-files/${row.revision_id}`}>Download file</a>}
        </li>)}</ul>
        <nav aria-label="Supplier record pages" className="mt-4 flex gap-4">
          {page > 1 && <Link href={`?page=${page - 1}`} className="underline">Previous</Link>}
          {list?.more && <Link href={`?page=${page + 1}`} className="underline">Next</Link>}
        </nav>
      </>}
    </section>
  </main>;
}
