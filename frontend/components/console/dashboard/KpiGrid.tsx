import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { Pill } from "../ui";
import type { Kpi } from "@/lib/trade/dashboard";

/*
 * Grouped number cards for the console home. Each card shows one real value, links to its records page, and,
 * when the value is zero or could not be read, says why and what to do next.
 */
const shown = (v: Kpi["value"]) => (typeof v === "number" ? Math.round(v).toLocaleString("en-US") : v ?? "—");

function Card({ k }: { k: Kpi }) {
  const unread = k.value == null;
  const zero = k.value === 0;
  const body = (
    <>
      <div className="flex items-start justify-between gap-2">
        <p className="label-mono text-stone">{k.label}</p>
        {k.demo && <Pill tone="muted">{k.key === "test-records" ? "Test" : "Demo"}</Pill>}
      </div>
      <p data-metric={k.key} data-value={unread ? "unreadable" : String(k.value)} className={`mt-1 text-[1.75rem] leading-none tabular-nums ${unread ? "text-stone" : ""}`}>{shown(k.value)}</p>
      {k.sub && <p className="mt-1.5 text-[12px] leading-snug text-stone">{k.sub}</p>}
    </>
  );
  return (
    <li className="flex min-w-0 flex-col rounded-[8px] border border-line bg-paper">
      {k.href ? <Link href={k.href} className="block rounded-t-[8px] px-4 pb-2 pt-3 hover:bg-bone">{body}</Link> : <div className="px-4 pb-2 pt-3">{body}</div>}
      {(zero || unread) && (
        <div className="mt-auto border-t border-line/70 px-4 py-2.5 text-[12px] leading-snug">
          {unread
            ? <p className="text-[#a12d16]" role="alert">{k.error ?? "This number could not be read. It is not zero."}</p>
            : k.why && <p className="text-stone">{k.why}</p>}
          {k.next && <Link href={k.next.href} className="mt-1.5 inline-flex items-center gap-1 font-medium text-accent hover:underline">{k.next.label}<ArrowRight className="size-3" aria-hidden /></Link>}
        </div>
      )}
    </li>
  );
}

export default function KpiGrid({ kpis }: { kpis: Kpi[] }) {
  const groups = [...new Set(kpis.map((k) => k.group))];
  return (
    <div className="grid gap-6">
      {groups.map((g) => (
        <section key={g} aria-label={g}>
          <h2 className="label-mono mb-2 text-stone">{g}</h2>
          <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {kpis.filter((k) => k.group === g).map((k) => <Card key={k.key} k={k} />)}
          </ul>
        </section>
      ))}
    </div>
  );
}
