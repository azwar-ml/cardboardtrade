import Link from "next/link";
import Header from "@/components/Header";
import Footer from "@/components/Footer";
import { portal } from "@/lib/trade/supplier-portal";

export const metadata = { title: "Packaging catalog | Cardboard Package" };

type BuyerListing = { reference: string; title: string; size_mm: number[] | null; ply: number | null; gsm: number | null };

export default async function BuyerCatalog() {
  const response = await portal("/public/buyer-listings", undefined, "public").catch(() => null);
  const catalog = response?.ok ? await response.json() as { items: BuyerListing[] } : null;
  return <>
    <Header lightSurface />
    <main id="main" className="wrap py-20">
      <h1 className="font-display text-4xl font-semibold text-ink md:text-5xl">Packaging catalog</h1>
      <p className="mt-3 text-stone">Browse selected stock and ask CardboardTrade for current quantities, pricing and delivery.</p>
      {!catalog ? <p role="status" className="mt-8">The catalog is temporarily unavailable. <Link href="/#contact" className="underline">Tell us what you need</Link>.</p>
        : catalog.items.length === 0 ? <p className="mt-8">There are no listings right now. <Link href="/#contact" className="underline">Tell us what you need</Link>.</p>
          : <ul className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {catalog.items.map((item) => <li key={item.reference} className="flex flex-col rounded-lg border border-line bg-paper p-6">
              <h2 className="font-display text-2xl font-semibold">{item.title}</h2>
              <dl className="my-4 grid gap-2 text-sm">
                {item.size_mm && <div className="flex justify-between gap-3"><dt>Dimensions</dt><dd>{item.size_mm.join(" × ")} mm</dd></div>}
                {item.ply != null && <div className="flex justify-between gap-3"><dt>Ply</dt><dd>{item.ply}</dd></div>}
                {item.gsm != null && <div className="flex justify-between gap-3"><dt>GSM</dt><dd>{item.gsm}</dd></div>}
              </dl>
              <Link href={`/buyer?item=${item.reference}`} className="mb-2 self-start underline">Add to quote cart</Link>
              <Link href={`/?offer=${item.reference}#contact`} className="btn btn-ink mt-auto self-start">Request a quote</Link>
            </li>)}
          </ul>}
    </main>
    <Footer />
  </>;
}
