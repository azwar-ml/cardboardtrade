import { requireUser } from "@/lib/trade/auth";
import Sidebar from "@/components/console/Sidebar";
import { DATA_DIR } from "@/lib/trade/db";
import path from "node:path";

export const dynamic = "force-dynamic";
export const metadata = { title: { default: "Trading · Cardboard Package", template: "%s · Trading" } };

export default async function ConsoleLayout({ children }: { children: React.ReactNode }) {
  const user = await requireUser();
  const qa = path.basename(DATA_DIR).startsWith(".qa-");
  return (
    <div className="flex min-h-dvh flex-col bg-bone text-ink lg:flex-row">
      <Sidebar user={user} />
      <main id="main" className="min-w-0 flex-1 px-4 py-6 sm:px-6 sm:py-7 lg:px-10">
        {qa && <aside aria-label="QA environment" className="mb-5 rounded-lg border border-line bg-paper p-4 text-sm">
          <strong>QA database copy — isolated test environment</strong>
          <p className="mt-1 text-stone">Automation and provider settings here do not describe the normal application. <a className="font-medium text-accent underline" href="http://localhost:3000/console/admin/agents/supplier-discovery">Open normal Supplier Discovery on localhost:3000</a>.</p>
        </aside>}
        {children}
      </main>
    </div>
  );
}
