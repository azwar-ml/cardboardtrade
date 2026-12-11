import { requireUser } from "@/lib/trade/auth";
import { PageHead } from "@/components/console/ui";
import ProductMargins from "@/components/console/ProductMargins";

export const metadata = { title: "Product margins" };

export default async function ProductMarginsPage() {
  await requireUser("supplierReview");
  return <>
    <PageHead title="Product margins" sub="Set the minimum gross margin for each published catalog product." />
    <ProductMargins />
  </>;
}
