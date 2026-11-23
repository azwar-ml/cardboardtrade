"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Panel, Pill, fmtDateTime } from "./ui";

type Evidence = {
  id: number;
  job_id: number;
  vendor_id: number;
  company: string;
  url: string;
  classification: string;
  retrieved_at: string;
  summary: string;
  workbook?: string;
  workbook_reference?: string;
  catalog_row?: { id: number; ordinal: number; source: string };
  product_family?: string;
  missing_fields?: string[];
};

function workbookLocation(source?: string) {
  if (!source) return "";
  try {
    const location = JSON.parse(source);
    if (typeof location.worksheet === "string" && Number.isInteger(location.row)) {
      return ` · ${location.worksheet}, row ${location.row}`;
    }
  } catch {
    return "";
  }
  return "";
}

export default function SupplierPublicEvidence({ productFamilies = false, qualificationLink = false }: {
  productFamilies?: boolean;
  qualificationLink?: boolean;
}) {
  const [items, setItems] = useState<Evidence[]>();
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const response = await fetch("/api/console/discovery/public-evidence", {
          cache: "no-store", signal: controller.signal,
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || "Supplier evidence could not be loaded.");
        setItems(result.items);
      } catch (failure) {
        if (!controller.signal.aborted) setError(String(failure));
      }
    })();
    return () => controller.abort();
  }, []);

  const visible = items?.filter(item => !productFamilies || item.product_family);
  return <Panel className="mb-5 p-5">
    <h2 className="font-semibold">{productFamilies ? "Public product families" : "Public supplier evidence"}</h2>
    {error && <p role="alert" className="mt-3 text-sm text-red-800">{error}</p>}
    {!items && !error && <p role="status" className="mt-3 text-sm text-stone">Loading public evidence…</p>}
    {visible?.length === 0 && <p className="mt-3 text-sm text-stone">No corroborated public sources are recorded.</p>}
    {visible?.map(item => <article key={item.id} className="mt-3 rounded-lg border border-line p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-medium">{item.company}{item.product_family && ` · ${item.product_family}`}</h3>
        <Pill tone="info">{item.classification}</Pill>
      </div>
      <p className="mt-2">{item.summary}</p>
      <p className="mt-2 break-all"><a className="underline" href={item.url} target="_blank" rel="noreferrer">{item.url}</a></p>
      <p className="mt-2 text-xs text-stone">Vendor #{item.vendor_id} · Research #{item.job_id} · Evidence #{item.id} · {fmtDateTime(item.retrieved_at)}</p>
      {item.workbook && <p className="mt-2 break-words">Workbook {item.workbook} · {item.workbook_reference} · Extracted row #{item.catalog_row?.id}{workbookLocation(item.catalog_row?.source)}</p>}
      {item.missing_fields && <p className="mt-2">Commercial evidence still required for {item.missing_fields.join(", ")}. An attributable offer and Admin review are required for publication.</p>}
      {!item.product_family && <p className="mt-2">Qualification still requires independent evidence and an Admin decision. Stock monitoring also requires a verified contact and monitoring policy.</p>}
    </article>)}
    {qualificationLink && <Link className="mt-3 inline-block text-sm underline" href="/console/admin/agents/supplier-qualification">Open supplier qualification</Link>}
  </Panel>;
}
