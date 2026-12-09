import Link from "next/link";
import { PageHead, Panel, Td, Th } from "@/components/console/ui";
import { financeRequest, type FinanceQuote } from "@/lib/trade/finance";

export const metadata = { title: "Invoices & Payments" };

export default async function FinancePage({ searchParams }: { searchParams: Promise<{ page?: string }> }) {
  const query = await searchParams;
  const page = typeof query.page === "string" && /^[1-9][0-9]{0,5}$/.test(query.page)
    ? Math.min(100000, Number(query.page)) : 1;
  const response = await financeRequest(`?page=${page}`);
  const data = response?.ok ? await response.json() as { items: FinanceQuote[]; has_more: boolean } : null;

  return <>
    <PageHead title="Invoices & Payments" sub="Record buyer invoices and confirmed receipts against accepted quotations." />
    {!data ? <p role="alert">Could not load Finance. Try again.</p> : <>
      {data.items.length === 0 ? <p>No accepted quotations on this page.</p> : <Panel className="overflow-x-auto">
        <table className="w-full">
          <thead><tr><Th>Buyer and product</Th><Th>Quotation</Th><Th>Invoice</Th><Th>Outstanding</Th></tr></thead>
          <tbody>{data.items.map((quote) => <tr key={quote.reference}>
            <Td>{quote.company}<span className="block text-stone">{quote.product}</span></Td>
            <Td><Link className="underline" href={`/console/finance/${quote.reference}`}>{quote.reference}</Link></Td>
            <Td>{quote.invoice?.number ?? "Awaiting invoice"}</Td>
            <Td>{quote.invoice ? `${quote.invoice.currency} ${quote.invoice.balance}` : "—"}</Td>
          </tr>)}</tbody>
        </table>
      </Panel>}
      <div className="mt-4 flex gap-4">
        {page > 1 && <Link className="underline" href={`/console/finance?page=${page - 1}`}>Previous page</Link>}
        {data.has_more && page < 100000 && <Link className="underline" href={`/console/finance?page=${page + 1}`}>Next page</Link>}
      </div>
    </>}
  </>;
}
