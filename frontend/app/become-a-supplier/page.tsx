import Link from "next/link";
import { redirect } from "next/navigation";
import { supplierOnboarding } from "@/lib/trade/supplier-onboarding";

export const metadata = { title: "Become a Supplier | Cardboard Package" };

const fields = [
  ["company", "Company name", 160, true, "text"],
  ["representative", "Representative name", 120, true, "text"],
  ["email", "Business email", 254, true, "email"],
  ["phone", "Business phone", 40, true, "tel"],
  ["whatsapp", "WhatsApp", 40, false, "tel"],
  ["website", "Company website", 250, false, "text"],
  ["address", "Company address", 300, true, "text"],
  ["city", "City", 100, true, "text"],
  ["business_type", "Business type", 100, true, "text"],
  ["categories", "Packaging categories", 300, true, "text"],
  ["registration", "Business registration number", 100, false, "text"],
] as const;

async function submit(form: FormData) {
  "use server";
  const keys = [...fields.map(([name]) => name), "country", "manufacturing", "export", "notes"];
  const body = Object.fromEntries(keys.map((key) => [key, String(form.get(key) ?? "")]));
  const response = await supplierOnboarding("/applications", body, false).catch(() => null);
  if (!response?.ok) redirect(`/become-a-supplier?error=${response?.status === 422 ? "invalid" : "unavailable"}`);
  const result = await response.json() as { id: string };
  redirect(`/become-a-supplier?reference=${encodeURIComponent(result.id)}`);
}

export default async function BecomeASupplier({ searchParams }: { searchParams: Promise<{ reference?: string; error?: string }> }) {
  const { reference, error } = await searchParams;
  return <main className="wrap max-w-4xl py-12 sm:py-20">
    <Link href="/" className="text-sm underline">Cardboard Package</Link>
    <h1 className="mt-5 font-display text-4xl font-semibold">Become a Supplier</h1>
    {reference && /^[a-f0-9]{32}$/.test(reference) ? <div role="status" className="mt-6 border border-line bg-paper p-6">
      <p>Your supplier application has been received for review.</p>
      <p className="mt-2 break-all text-sm text-stone">Reference {reference}</p>
    </div> : <>
      <p className="mt-3 text-stone">For packaging suppliers operating in Pakistan. Tell us about your business and the products you supply.</p>
      {error && <p role="alert" className="mt-4 text-red-800">{error === "invalid" ? "Check the required fields, business email, phone and website." : "We could not submit your application. Please try again."}</p>}
      <form action={submit} className="mt-8 grid gap-5 rounded-lg border border-line bg-paper p-5 sm:grid-cols-2 sm:p-8">
        {fields.map(([name, label, max, required, type]) => <label key={name} className="grid gap-1 text-sm">
          {label}{required && " *"}
          <input name={name} type={type} required={required} maxLength={max} className="rounded border border-line px-3 py-2" />
        </label>)}
        <label className="grid gap-1 text-sm">Operating country *<select name="country" required defaultValue="Pakistan" className="rounded border border-line px-3 py-2"><option value="Pakistan">Pakistan</option></select></label>
        {[["manufacturing", "Manufacturing capabilities"], ["export", "Export capabilities"], ["notes", "Additional information"]].map(([name, label]) => <label key={name} className="grid gap-1 text-sm sm:col-span-2">
          {label}<textarea name={name} maxLength={1000} rows={3} className="rounded border border-line px-3 py-2" />
        </label>)}
        <button className="btn btn-ink justify-self-start" type="submit">Submit application</button>
      </form>
    </>}
  </main>;
}
