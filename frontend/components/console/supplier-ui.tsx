import Link from "next/link";
import { Pill } from "./ui";
import { StatusBadge } from "./workspace";

/** Success or error message after a form action. Both come from the URL, so they survive a refresh. */
export function Flash({ ok, err }: { ok?: string; err?: string }) {
  if (!ok && !err) return null;
  return err
    ? <div role="alert" className="mb-4 rounded-[8px] border border-[#f1bfb3] bg-[#fbe6e1] px-4 py-3 text-sm text-[#a12d16]"><b>Not saved.</b> {err}</div>
    : <div role="status" className="mb-4 rounded-[8px] border border-[#bfdcc8] bg-[#e6f2ea] px-4 py-3 text-sm text-[#1f6b3a]">{ok}</div>;
}

/** One label and value line for detail pages. */
export function Fact({ label, children }: { label: string; children?: React.ReactNode }) {
  const empty = children === null || children === undefined || children === "";
  return (
    <div className="grid grid-cols-[10rem_1fr] gap-3 border-b border-line/70 py-2 text-sm last:border-0">
      <dt className="text-stone">{label}</dt>
      <dd className="min-w-0 whitespace-pre-wrap break-words">{empty ? <span className="text-stone">Not provided</span> : children}</dd>
    </div>
  );
}

export function Section({ title, note, children, className = "" }: { title: string; note?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <section className={`rounded-[8px] border border-line bg-paper ${className}`}>
      <div className="border-b border-line px-5 py-3">
        <h2 className="text-[15px] font-medium">{title}</h2>
        {note && <p className="mt-0.5 text-[12.5px] text-stone">{note}</p>}
      </div>
      <div className="p-5">{children}</div>
    </section>
  );
}

export const fieldClass = "w-full rounded border border-line bg-white px-3 py-2 text-[13.5px] text-ink";
export const smallBtn = "btn !h-9 !px-3 border border-line bg-paper text-sm hover:bg-bone";

export const kindLabel: Record<string, string> = {
  company: "Company identity", document: "Business document", product: "Product", catalog: "Catalog submission", stock: "Stock and pricing",
};

export const kindHelp: Record<string, string> = {
  company: "Registration, facility and contact details of the supplier",
  document: "PDF evidence such as registration or tax documents",
  product: "A product the supplier can make or sell",
  catalog: "A catalog file queued for extraction and review",
  stock: "Quantity, price, dimensions and confirmation evidence for one lot",
};

export const sourceLabel: Record<string, string> = { manual: "Manual or imported", discovery: "Discovered", application: "Public application" };
export const portalLabel: Record<string, string> = { none: "No portal account", account_opened: "Account opened", invited: "Invited", active: "Active", suspended: "Suspended" };
export const verificationLabel: Record<string, string> = { not_submitted: "Not submitted", pending: "Pending review", verified: "Verified", rejected: "Rejected", changes_requested: "Changes requested" };

export function VerifiedBadge({ state }: { state: string }) {
  return <StatusBadge status={state === "verified" ? "verified" : state === "not_submitted" ? "unverified" : state} />;
}

export function Back({ href, children }: { href: string; children: React.ReactNode }) {
  return <Link href={href} className="text-sm text-stone hover:text-ink">← {children}</Link>;
}

export { Pill };

const appTone: Record<string, string> = {
  "Enquiry received": "info", "Under initial review": "warn", Contacted: "warn", "More information requested": "warn",
  "Changes requested": "warn", Approved: "good", Rejected: "bad",
};
export function ApplicationStatus({ status }: { status: string }) {
  return <Pill tone={appTone[status] ?? "info"}>{status}</Pill>;
}
