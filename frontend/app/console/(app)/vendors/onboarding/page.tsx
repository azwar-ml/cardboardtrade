import Link from "next/link";
import { redirect } from "next/navigation";
import { requireUser } from "@/lib/trade/auth";
import { portal } from "@/lib/trade/supplier-portal";
import { PageHead, Panel } from "@/components/console/ui";

async function openSupplier(discovery: string, form: FormData) {
  "use server";
  await requireUser("admin");
  const vendor = String(form.get("vendor") ?? "").trim();
  const query = new URLSearchParams(discovery ? { discovery, error: "1" } : { error: "1" });
  const error = `/console/vendors/onboarding?${query}`;
  if ((vendor && !/^\d{1,12}$/.test(vendor)) || (discovery && !/^\d{1,12}$/.test(discovery))) redirect(error);
  const response = await portal("/admin/link", {
    company: form.get("company"), email: form.get("email"),
    ...(vendor ? { vendor_id: Number(vendor) } : {}),
    ...(discovery ? { discovery_id: Number(discovery) } : {}),
  }, "admin").catch(() => null);
  if (!response?.ok) redirect(error);
  const result = await response.json() as { vendor_id: number };
  redirect(`/console/vendors/${result.vendor_id}/management`);
}

export default async function OpenSupplier({ searchParams }: { searchParams: Promise<{ discovery?: string; error?: string }> }) {
  await requireUser("admin");
  const query = await searchParams;
  const discovery = typeof query.discovery === "string" && /^\d{1,12}$/.test(query.discovery) ? query.discovery : "";
  const input = "rounded border border-line px-3 py-2";
  return <>
    <Link href="/console/vendors" className="underline">Suppliers</Link>
    <PageHead title="Open supplier onboarding" sub={discovery ? `Discovery candidate #${discovery}` : "Add a supplier or open an existing vendor account."} />
    <Panel className="max-w-xl p-5">
      {query.error && <p role="alert" className="mb-3 text-red-800">Could not open onboarding. Check the account email or select the matching supplier ID.</p>}
      <form action={openSupplier.bind(null, discovery)} className="grid gap-3">
        <label className="grid gap-1">Existing supplier ID<input name="vendor" inputMode="numeric" pattern="[0-9]+" className={input} /></label>
        <label className="grid gap-1">Company name<input name="company" maxLength={160} className={input} /></label>
        <label className="grid gap-1">Business email<input name="email" type="email" maxLength={254} className={input} /></label>
        <button className="btn btn-ink justify-self-start">Open onboarding</button>
      </form>
    </Panel>
  </>;
}
