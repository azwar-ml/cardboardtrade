import { NextResponse } from "next/server";
import { portal } from "@/lib/trade/supplier-portal";
import { templateWorkbook } from "@/lib/trade/template";

export async function GET() {
  const supplier = await portal("/me").catch(() => null);
  if (!supplier?.ok) return new Response(null, { status: supplier?.status ?? 503 });
  const workbook = await templateWorkbook();
  const content = Buffer.from(await workbook.xlsx.writeBuffer());
  return new NextResponse(content, { headers: {
    "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "Content-Disposition": 'attachment; filename="Cardboard_Package_Supplier_Inventory_Template.xlsx"',
    "Cache-Control": "private, no-store",
  } });
}
