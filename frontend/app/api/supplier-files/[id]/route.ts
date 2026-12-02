import { portal } from "@/lib/trade/supplier-portal";

export async function GET(request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^\d{1,12}$/.test(id)) return new Response(null, { status: 404 });
  const url = new URL(request.url);
  const isAdmin = url.searchParams.get("admin") === "1";
  const inline = isAdmin && url.searchParams.get("inline") === "1";
  const response = await portal(`${isAdmin ? "/admin" : ""}/files/${id}${inline ? "?inline=true" : ""}`, undefined, isAdmin ? "admin" : "supplier").catch(() => null);
  if (!response?.ok) return new Response(null, { status: response?.status ?? 503 });
  const headers: Record<string, string> = {
    "Content-Type": response.headers.get("content-type") ?? "application/octet-stream", "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
    "Content-Disposition": response.headers.get("content-disposition") ?? "attachment",
  };
  if (inline) headers["Content-Security-Policy"] = "sandbox";
  return new Response(response.body, { headers });
}
