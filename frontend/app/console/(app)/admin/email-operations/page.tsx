import { requireUser } from "@/lib/trade/auth";
import Link from "next/link";
import EmailOperationsDashboard from "@/components/console/EmailOperationsDashboard";

export const metadata={title:"Email Operations"};
export default async function EmailOperationsPage() {
  await requireUser("admin");
  return <>
    <Link href="/console/supplier-invitations" className="mb-4 inline-block underline">Supplier invitation delivery history</Link>
    <EmailOperationsDashboard />
  </>;
}
