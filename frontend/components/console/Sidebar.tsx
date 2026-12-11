"use client";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useState } from "react";
import { Boxes, Upload, Factory, Users, Send, LineChart, Settings2, UserCog, LayoutDashboard, LogOut, FileSpreadsheet, Bot, Mail, Menu, X } from "lucide-react";
import { Mark } from "@/components/Logo";
import type { User } from "@/lib/trade/auth";

import { roleLabels } from "@/lib/trade/roles";

const groups = (admin: boolean) => [
  { title: "Overview", items: [{ href: "/console", label: "Operational Dashboard", icon: LayoutDashboard, exact: true }] },
  { title: "Supplier Management", items: [
    { href: "/console/vendors", label: "Suppliers", icon: Factory },
    ...(admin ? [
      { href: "/console/supplier-enquiries", label: "Supplier Enquiries", icon: Mail },
      { href: "/console/supplier-invitations", label: "Supplier Invitations", icon: Mail },
      { href: "/console/verification", label: "Verification Center", icon: Factory },
    ] : []),
  ] },
  { title: "Inventory Management", items: [
    ...(admin ? [{ href: "/console/verified-inventory", label: "Verified Virtual Inventory", icon: Boxes }] : []),
    { href: "/console/inventory", label: "Inventory", icon: Boxes },
    { href: "/console/uploads", label: "Catalog & List Uploads", icon: Upload },
    ...(admin ? [
      { href: "/console/verification?kind=product", label: "Pending Product Approvals", icon: Boxes },
      { href: "/console/admin/agents/supplier-stock", label: "Stock Monitoring", icon: Boxes, exact: true },
      { href: "/api/console/template", label: "Supplier template", icon: FileSpreadsheet, external: true },
    ] : []),
  ] },
  { title: "Buyer Management", items: [{ href: "/console/buyer-conversations", label: "Buyer conversations", icon: Mail },{ href: "/console/buyers", label: "Buyers", icon: Users }, { href: "/console/enquiries", label: "Buyer Enquiries", icon: Mail }, { href: "/console/admin/agents/buyer-rfq", label: "Buyer RFQ Triage", icon: Mail }] },
  { title: "Commercial Operations", items: [
    { href: "/console/sendouts/new", label: "Buyer Sendouts", icon: Send, match: /^\/console\/sendouts\/(new|\d+)/ },
    { href: "/console/sendouts", label: "Sendout Tracking", icon: LineChart, exact: true },
    ...(admin ? [
      { href: "/console/admin/pricing", label: "Pricing & Freight", icon: Settings2 },
      { href: "/console/product-margins", label: "Product margins", icon: Settings2 },
      { href: "/console/admin/agents/buyer-discovery?tab=Export%20Quotations", label: "Export Quotations", icon: LineChart },
      { href: "/console/finance", label: "Invoices & Payments", icon: FileSpreadsheet },
    ] : []),
  ] },
  ...(admin ? [{ title: "Administration", items: [
    { href: "/console/admin/users", label: "Users & Roles", icon: UserCog },
    { href: "/console/admin/agents", label: "AI Control Center", icon: Bot, match: /^\/console\/admin\/agents(?!\/supplier-stock)/ },
    { href: "/console/admin/email-operations", label: "Email Operations", icon: Mail },
  ] }] : []),
];

export default function Sidebar({ user }: { user: User }) {
  const path = usePathname();
  const search = useSearchParams();
  const [mobileOpen, setMobileOpen] = useState(false);
  const sections = user.role === "supplier_manager"
    ? [{ title: "Supplier Management", items: [{ href: "/console/verification", label: "Verification Center", icon: Factory },
      { href: "/console/product-margins", label: "Product margins", icon: Settings2 },
      { href: "/console/buyer-conversations", label: "Buyer conversations", icon: Mail }] }]
    : user.role === "finance"
      ? [{ title: "Finance", items: [{ href: "/console/verified-inventory", label: "Verified Virtual Inventory", icon: Boxes },
        { href: "/console/inventory", label: "Inventory and Cost Export", icon: Boxes },
        { href: "/console/finance", label: "Invoices & Payments", icon: FileSpreadsheet }] }]
      : groups(user.role === "admin").map((group) => user.role === "sales" ? {
        ...group, items: group.items.filter((item) => item.href !== "/console/uploads"),
      } : group);
  // An item whose link has a query string (for example ?kind=product) is active only when that query matches.
  // An item without a query on the same path stays inactive while a sibling with a matching query is active.
  const allItems = sections.flatMap((g) => g.items);
  const queryMatch = (href: string) => {
    const [base, query] = href.split("?");
    if (!query || path !== base) return false;
    return [...new URLSearchParams(query)].every(([k, v]) => search.get(k) === v);
  };
  const isActive = (it: { href: string; match?: RegExp; exact?: boolean }) => {
    if (it.href.includes("?")) return queryMatch(it.href);
    const claimed = allItems.some((o) => o !== it && o.href.includes("?") && o.href.split("?")[0] === path && queryMatch(o.href));
    if (claimed) return false;
    if (it.match) return it.match.test(path);
    return it.exact ? path === it.href : path === it.href || path.startsWith(`${it.href}/`);
  };
  return (
    <aside className="sticky top-0 z-30 flex w-full shrink-0 flex-col border-b border-line bg-paper lg:sticky lg:h-dvh lg:w-60 lg:border-b-0 lg:border-r">
      <div className="flex min-h-16 items-center justify-between gap-3 px-4 py-3 lg:px-5 lg:pt-5">
        <Link href="/console" onClick={() => setMobileOpen(false)} className="flex items-center gap-2.5 rounded-sm focus-visible:outline-2 focus-visible:outline-accent focus-visible:outline-offset-4">
          <Mark className="size-7" />
          <span className="leading-tight"><span className="label-mono block text-[10px] text-stone">Cardboard Package</span><span className="font-display font-semibold">Trading</span></span>
        </Link>
        <div className="flex items-center gap-3 lg:hidden">
          <span className="max-w-36 truncate text-xs text-stone">{user.name} · {roleLabels[user.role]}</span>
          <button type="button" aria-label={mobileOpen ? "Close navigation" : "Open navigation"} aria-expanded={mobileOpen} onClick={() => setMobileOpen(!mobileOpen)} className="inline-flex size-10 items-center justify-center rounded-md border border-line text-ink hover:bg-bone focus-visible:outline-2 focus-visible:outline-accent">
            {mobileOpen ? <X className="size-5" /> : <Menu className="size-5" />}
          </button>
        </div>
      </div>
      <nav data-testid="console-sidebar-navigation" aria-label="Console" className={`${mobileOpen ? "block" : "hidden"} absolute left-0 top-full w-full max-h-[calc(100dvh-4rem)] space-y-5 overflow-y-auto overscroll-contain bg-paper px-3 pb-3 lg:static lg:block lg:min-h-0 lg:flex-1 lg:px-3 lg:pb-3 lg:pt-5`}>
        {sections.map((g, i) => (
          <div key={i}>
            {g.title && <p className="label-mono mb-1.5 px-2 text-[11px] text-stone">{g.title}</p>}
            <ul className="space-y-0.5">
              {g.items.map((it) => {
                const active = isActive(it as { href: string; match?: RegExp; exact?: boolean });
                const Icon = it.icon;
                const cls = `group relative flex min-h-10 items-center gap-2.5 rounded-md px-2.5 py-2 text-sm transition-colors focus-visible:outline-2 focus-visible:outline-accent focus-visible:outline-offset-1 ${active ? "bg-[#f7eee9] font-medium text-ink" : "text-ink/80 hover:bg-bone hover:text-ink"}`;
                const onClick = () => setMobileOpen(false);
                return (
                  <li key={it.href}>
                    {"external" in it && it.external ? <a href={it.href} onClick={onClick} className={cls}>{active && <span aria-hidden="true" data-testid="nav-active-indicator" className="absolute inset-y-2 left-0 w-[3px] rounded-full bg-accent" />}<Icon className="size-4 shrink-0" strokeWidth={1.6} />{it.label}</a>
                      : <Link href={it.href} onClick={onClick} aria-current={active ? "page" : undefined} data-nav-active={active ? "true" : undefined} className={cls}>{active && <span aria-hidden="true" data-testid="nav-active-indicator" className="absolute inset-y-2 left-0 w-[3px] rounded-full bg-accent" />}<Icon className={`size-4 shrink-0 ${active ? "text-accent" : ""}`} strokeWidth={1.6} />{it.label}</Link>}
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      {mobileOpen && <div className="border-t border-line px-5 py-3 lg:hidden"><p className="label-mono text-[10px] text-stone">{user.initials} · {roleLabels[user.role]}</p><form action="/api/console/logout" method="post"><button className="mt-2 inline-flex min-h-10 items-center gap-2 rounded-sm text-sm text-stone hover:text-ink focus-visible:outline-2 focus-visible:outline-accent focus-visible:outline-offset-2"><LogOut className="size-4" />Sign out</button></form></div>}
      </nav>
      <div className="hidden shrink-0 border-t border-line px-5 py-4 lg:block">
        <p className="truncate text-sm font-medium">{user.name}</p>
        <p className="label-mono mt-0.5 text-[10px] text-stone">{roleLabels[user.role]} · {user.initials}</p>
        <form action="/api/console/logout" method="post"><button className="mt-3 inline-flex items-center gap-1.5 rounded-sm text-sm text-stone hover:text-ink focus-visible:outline-2 focus-visible:outline-accent focus-visible:outline-offset-2"><LogOut className="size-3.5" />Sign out</button></form>
      </div>
    </aside>
  );
}
