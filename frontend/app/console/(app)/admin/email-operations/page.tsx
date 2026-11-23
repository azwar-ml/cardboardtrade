import { requireUser } from "@/lib/trade/auth";
import EmailOperationsDashboard from "@/components/console/EmailOperationsDashboard";

export const metadata={title:"Email Operations"};
export default async function EmailOperationsPage(){await requireUser("admin");return <EmailOperationsDashboard/>}
