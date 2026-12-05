import Link from "next/link";
import { notFound } from "next/navigation";
import { ErrorState } from "@/components/console/workspace";
import { Section } from "@/components/console/supplier-ui";
import { requireUser } from "@/lib/trade/auth";
import { portal } from "@/lib/trade/supplier-portal";
import { attempt, finish, portalGet } from "@/lib/trade/supplier-workspace";

type BuyerListing = {
  eligible: boolean; live: boolean; selected: boolean; revision_id: number; approval_id: number | null;
  title: string; reference: string | null;
};

async function setBuyerListing(id: string, returnTo: string, form: FormData) {
  "use server";
  await requireUser("supplierReview");
  if (!/^\d{1,12}$/.test(id)) notFound();
  const visible = form.get("visibility") === "publish";
  const result = await attempt(portal(`/admin/stock/${id}/buyer-listing`, {
    visible, title: form.get("title") ?? "", expected_revision_id: Number(form.get("revision")),
    expected_approval_id: Number(form.get("approval")) || null,
  }, "admin"));
  finish(returnTo, result, visible ? "Published to the buyer catalog." : "Listing hidden from buyers.");
}

export async function BuyerListingControls({ id, returnTo }: { id: string; returnTo: string }) {
  const user = await requireUser("supplierReview");
  const listing = await portalGet<BuyerListing>(`/admin/stock/${id}/buyer-listing`);
  if (!listing.ok && listing.status === 403 && user.role === "supplier_manager") return null;
  return (
    <Section title="Buyer catalog" className="mb-4">
      {listing.ok ? <>
        <p className="text-sm">{listing.data.live ? `Visible to buyers · ${listing.data.reference}`
          : listing.data.selected ? "Hidden because the published approval is no longer current." : "Hidden from buyers."}</p>
        <p className="mt-1 text-sm text-stone">Buyers see the name you enter, approved dimensions, ply and GSM when available. They can request a quote from CardboardTrade.</p>
        {listing.data.eligible && <form action={setBuyerListing.bind(null, id, returnTo)} className="my-3 flex flex-wrap items-end gap-3">
          <input type="hidden" name="revision" value={listing.data.revision_id} />
          <input type="hidden" name="approval" value={listing.data.approval_id ?? ""} />
          <label className="grid gap-1 text-sm">Product name for buyers<input required minLength={3} maxLength={100}
            className="field" name="title" defaultValue={listing.data.title} placeholder="e.g. 400 × 300 mm shipping carton" /></label>
          <button name="visibility" value="publish" className="btn btn-ink">{listing.data.live ? "Update buyer listing" : "Publish to buyer catalog"}</button>
        </form>}
        {listing.data.selected && <form action={setBuyerListing.bind(null, id, returnTo)} className="mt-2 inline-block">
          <input type="hidden" name="revision" value={listing.data.revision_id} />
          <button name="visibility" value="hide" className="btn btn-line">Hide from buyers</button>
        </form>}
        {!listing.data.eligible && <p className="mt-2 text-sm">Verify the current ready-stock lot before publishing it.</p>}
        {listing.data.live && <Link href="/catalog" className="ml-3 underline">Open buyer catalog</Link>}
      </> : <ErrorState what="Buyer visibility" failure={listing} retryHref={returnTo} />}
    </Section>
  );
}
