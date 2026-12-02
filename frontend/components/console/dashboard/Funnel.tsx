import Link from "next/link";
import { Panel } from "../ui";
import type { Stage } from "@/lib/trade/dashboard";

/** A stage-by-stage list. Each row is a real count from the source named under it. These are counts per stage, not conversion rates. */
export default function Funnel({ id, title, intro, stages }: { id: string; title: string; intro: string; stages: Stage[] }) {
  const max = Math.max(1, ...stages.map((s) => s.value ?? 0));
  return (
    <Panel className="min-w-0">
      <div className="border-b border-line px-4 py-3"><h2 className="text-base font-medium">{title}</h2><p className="mt-0.5 text-[12px] text-stone">{intro}</p></div>
      <ol className="divide-y divide-line/70">
        {stages.map((s, i) => {
          const row = (
            <div className="grid grid-cols-[1.5rem_minmax(0,1fr)_auto] items-center gap-x-3 px-4 py-2.5">
              <span className="text-[12px] text-stone tabular-nums">{i + 1}</span>
              <div className="min-w-0">
                <p className="text-sm">{s.label} <span className="text-[12px] text-stone">({s.unit})</span></p>
                <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-bone" aria-hidden><div className="h-full rounded-full bg-accent/70" style={{ width: `${s.value ? Math.max(3, (s.value / max) * 100) : 0}%` }} /></div>
                <p className="mt-1 text-[11.5px] text-stone">{s.note ? `${s.note}. ` : ""}Source: {s.source}</p>
              </div>
              <span data-stage={`${id}:${s.label}`} data-value={s.value == null ? "unreadable" : String(s.value)} className={`text-lg tabular-nums ${s.value == null ? "text-stone" : ""}`}>{s.value == null ? "—" : s.value.toLocaleString("en-US")}</span>
            </div>
          );
          return <li key={s.label}>{s.href ? <Link href={s.href} className="block hover:bg-bone">{row}</Link> : row}</li>;
        })}
      </ol>
      {(() => {
        const stop = stages.findIndex((s) => s.value === 0);
        if (stop < 0) return null;
        const s = stages[stop];
        return <p className="border-t border-line px-4 py-2.5 text-[12.5px] text-stone">The flow stops at step {stop + 1}, {s.label.toLowerCase()}: nothing has reached it yet.{s.href && <> <Link href={s.href} className="font-medium text-accent hover:underline">Open it</Link></>}</p>;
      })()}
    </Panel>
  );
}
