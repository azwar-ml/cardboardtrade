import { buyerDeal, staffDeal, validDealId } from "@/lib/trade/deal-thread";
import { currentUser } from "@/lib/trade/auth";
import { permits } from "@/lib/trade/roles";

export async function GET(request: Request, { params }: { params: Promise<{ rfq: string; id: string }> }) {
  const { rfq, id } = await params;
  if (!validDealId(rfq) || !/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(id)) {
    return new Response(null, { status: 404 });
  }
  const staff = new URL(request.url).searchParams.get("staff") === "1";
  if (staff) {
    const user = await currentUser();
    if (!user || !permits(user.role, "buyerConversation")) return new Response(null, { status: user ? 403 : 401 });
  }
  const response = await (staff ? staffDeal : buyerDeal)(`/${rfq}/documents/${id}`).catch(() => null);
  if (!response?.ok) return new Response(null, { status: response?.status ?? 503 });
  return new Response(response.body, { headers: {
    "Cache-Control": "private, no-store",
    "Content-Type": "application/pdf",
    "Content-Disposition": response.headers.get("Content-Disposition") ?? 'attachment; filename="document.pdf"',
    "X-Content-Type-Options": "nosniff",
  } });
}
