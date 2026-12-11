"use client";

import { useEffect, useState } from "react";

type Product = { id: number; name: string | null; minimum_margin: string | null };
type Data = { items: Product[]; has_more: boolean };
const endpoint = "/api/console/operations/product-margins";

export default function ProductMargins() {
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Data>();
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState<number>();
  useEffect(() => {
    const controller = new AbortController();
    fetch(`${endpoint}?page=${page}`, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error("Product margins could not be loaded.");
        setData(await response.json() as Data);
      })
      .catch((error) => { if (!controller.signal.aborted) setMessage(error.message); });
    return () => controller.abort();
  }, [page]);

  async function save(id: number, form: FormData) {
    setBusy(id);
    setMessage("");
    try {
      const response = await fetch(`${endpoint}/${id}`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ minimum_margin: form.get("minimum_margin") }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Enter a minimum from 7 to 12%.");
      setData((current) => current && ({
        ...current, items: current.items.map((item) => item.id === id ? { ...item, minimum_margin: result.minimum_margin } : item),
      }));
      setMessage(`Saved product #${id} at ${result.minimum_margin}%.`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "The margin could not be saved.");
    } finally {
      setBusy(undefined);
    }
  }

  return <section className="space-y-3">
    <p role="status">{message}</p>
    {data?.items.length === 0 && <p>Publish a supplier catalog product to set its minimum margin.</p>}
    {data?.items.map((product) => <form key={product.id} onSubmit={(event) => {
      event.preventDefault();
      void save(product.id, new FormData(event.currentTarget));
    }} className="flex flex-wrap items-end gap-3 rounded-lg border border-line bg-paper p-4">
      <div className="min-w-40 flex-1">{product.name || "Catalog product"} <span className="text-stone">#{product.id}</span></div>
      <label className="text-sm">Minimum gross margin (%)
        <input className="field block" name="minimum_margin" type="number" min="7" max="12" step="0.0001"
          placeholder="Policy default" defaultValue={product.minimum_margin ?? ""} required />
      </label>
      <button className="btn btn-line" disabled={busy !== undefined}>Save</button>
    </form>)}
    {data && (page > 1 || data.has_more) && <div className="flex gap-2">
      <button className="btn btn-line" disabled={page === 1 || busy !== undefined} onClick={() => { setData(undefined); setPage(page - 1); }}>Previous</button>
      <button className="btn btn-line" disabled={!data.has_more || busy !== undefined} onClick={() => { setData(undefined); setPage(page + 1); }}>Next</button>
    </div>}
  </section>;
}
