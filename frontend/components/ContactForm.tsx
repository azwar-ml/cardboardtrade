"use client";
import { useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { ArrowRight, Check, Loader2, Paperclip } from "lucide-react";
import SectionHead from "./SectionHead";
import BoxDimensions from "./BoxDimensions";
import { countries, productFamilies, site } from "@/lib/content";

type State = { kind: "idle" } | { kind: "sending" } | { kind: "done"; id: string } | { kind: "error"; msg: string };

export default function ContactForm() {
  const [files, setFiles] = useState<File[]>([]);
  const [designBox, setDesignBox] = useState(false);
  const [state, setState] = useState<State>({ kind: "idle" });
  const formRef = useRef<HTMLFormElement>(null);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    fd.delete("files");
    files.forEach((f) => fd.append("files", f));
    setState({ kind: "sending" });
    try {
      const r = await fetch("/api/request", { method: "POST", body: fd });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || "Something went wrong.");
      setState({ kind: "done", id: j.id });
      formRef.current?.reset();
      setFiles([]);
      setDesignBox(false);
    } catch (err) {
      setState({ kind: "error", msg: err instanceof Error ? err.message : "Something went wrong." });
    }
  }


  return (
    <section id="contact" className="py-24 lg:py-32">
      <div className="wrap">
        <SectionHead n="08" label="Contact" title="Request a packaging quote" body="Tell us what packaging you need and include your delivery address and target date." />
        <div className="mt-14 grid gap-12 md:grid-cols-12">
          <dl className="space-y-6 md:col-span-3">
            <div><dt className="label-mono text-stone">Email</dt><dd className="mt-1"><a href={`mailto:${site.email}`} className="text-ink hover:text-accent">{site.email}</a></dd></div>
            <div><dt className="label-mono text-stone">Office</dt><dd className="mt-1 text-ink">{site.address}</dd></div>
            <div><dt className="label-mono text-stone">Hours</dt><dd className="mt-1 text-ink">Mon–Sat, 9:00–18:00 PKT</dd></div>
          </dl>

          <div className="md:col-span-9">
            <AnimatePresence mode="wait">
              {state.kind === "done" ? (
                <motion.div key="done" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="rounded-[8px] border border-line bg-paper p-10" role="status">
                  <span className="grid size-10 place-items-center rounded-full bg-accent text-white"><Check className="size-5" strokeWidth={2} /></span>
                  <h3 className="mt-6 text-3xl text-ink">Request received.</h3>
                  <p className="mt-2 max-w-md text-stone">Reference <span className="font-mono text-ink">{state.id}</span>. Your account manager will be in touch shortly.</p>
                  <button type="button" onClick={() => setState({ kind: "idle" })} className="btn btn-line mt-8 text-ink">Send another request</button>
                </motion.div>
              ) : (
                <motion.form key="form" ref={formRef} onSubmit={submit} initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="grid gap-5 rounded-[8px] border border-line bg-paper p-6 sm:grid-cols-2 md:p-10">
                  <div><label htmlFor="first" className="field-label">First name</label><input id="first" name="firstName" required autoComplete="given-name" className="field" /></div>
                  <div><label htmlFor="last" className="field-label">Last name</label><input id="last" name="lastName" required autoComplete="family-name" className="field" /></div>
                  <div><label htmlFor="email" className="field-label">Work email</label><input id="email" name="email" type="email" required autoComplete="email" className="field" /></div>
                  <div><label htmlFor="company" className="field-label">Company</label><input id="company" name="company" required autoComplete="organization" className="field" /></div>
                  <div>
                    <label htmlFor="country" className="field-label">Country</label>
                    <select id="country" name="country" required defaultValue="" className="field">
                      <option value="" disabled>Select a country</option>
                      {countries.map((c) => <option key={c}>{c}</option>)}
                    </select>
                  </div>
                  <div>
                    <label htmlFor="family" className="field-label">Product</label>
                    <select id="family" name="product" defaultValue="" className="field">
                      <option value="">Not sure yet</option>
                      {productFamilies.map((f) => (
                        <optgroup key={f.id} label={f.name}>
                          {f.items.map((i) => <option key={i.name} value={`${f.name} · ${i.name}`}>{i.name}</option>)}
                        </optgroup>
                      ))}
                    </select>
                  </div>
                  <div><label htmlFor="qty" className="field-label">Quantity</label><input id="qty" name="quantity" placeholder="e.g. 20,000 pcs" className="field" /></div>
                  <div className="grid gap-3 sm:col-span-2">
                    <label className="flex items-center gap-2 text-sm">
                      <input type="checkbox" checked={designBox} onChange={(event) => setDesignBox(event.target.checked)} />
                      Add a 3D box design
                    </label>
                    {designBox && <BoxDimensions />}
                  </div>
                  <div className="sm:col-span-2">
                    <label htmlFor="msg" className="field-label">What do you need?</label>
                    <textarea id="msg" name="message" rows={4} required placeholder="Size, ply, GSM, print, delivery address, target date…" className="field resize-y" />
                  </div>
                  <div className="sm:col-span-2">
                    <label htmlFor="files" className="flex cursor-pointer items-center gap-3 rounded-[6px] border border-dashed border-line bg-white px-4 py-4 text-sm text-stone transition-colors hover:border-ink">
                      <Paperclip className="size-4 text-ink" strokeWidth={1.5} />
                      <span>{files.length ? files.map((f) => f.name).join(", ") : <>Attach spec sheets or reference photos <span className="text-fog">· Excel, PDF, CSV, images · 10 MB max</span></>}</span>
                    </label>
                    <input id="files" name="files" type="file" multiple accept=".xls,.xlsx,.csv,.pdf,.png,.jpg,.jpeg,.webp" className="sr-only" onChange={(e) => setFiles(Array.from(e.target.files ?? []))} />
                  </div>
                  <input type="text" name="website" tabIndex={-1} autoComplete="off" className="hidden" aria-hidden />
                  <div className="flex flex-wrap items-center gap-4 border-t border-line pt-6 sm:col-span-2">
                    <button type="submit" disabled={state.kind === "sending"} className="btn btn-accent min-w-44 disabled:opacity-70">
                      {state.kind === "sending" ? <><Loader2 className="size-4 animate-spin" /> Sending…</> : <>Send request <ArrowRight className="arrow size-4" strokeWidth={1.75} /></>}
                    </button>
                    {state.kind === "error" && <p role="alert" className="text-sm text-accent-deep">{state.msg}</p>}
                  </div>
                </motion.form>
              )}
            </AnimatePresence>
          </div>
        </div>
      </div>
    </section>
  );
}
