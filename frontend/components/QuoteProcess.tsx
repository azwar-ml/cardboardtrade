import SectionHead from "./SectionHead";
import { quoteSteps } from "@/lib/content";

export default function QuoteProcess() {
  return (
    <section id="how-it-works" className="py-24 lg:py-32">
      <div className="wrap">
        <SectionHead n="03" label="How it works" title="From enquiry to delivery" />
        <ol className="mt-12 grid gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-3">
          {quoteSteps.map((step) => (
            <li key={step.title} className="bg-paper p-6">
              <h3 className="text-lg leading-snug text-ink">{step.title}</h3>
              <p className="mt-2 text-stone">{step.body}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
