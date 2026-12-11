import Link from "next/link";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { Mark } from "@/components/Logo";
import { currentUser, login } from "@/lib/trade/auth";
import { buyerCookie, buyerPortal } from "@/lib/trade/buyer-portal";
import { db } from "@/lib/trade/db";
import { consoleHome } from "@/lib/trade/roles";
import { portal, supplierCookie } from "@/lib/trade/supplier-portal";

export const metadata = { title: "Sign in · Cardboard Package", robots: { index: false, follow: false } };
export const dynamic = "force-dynamic";

type Account = "staff" | "supplier" | "buyer";

function accountType(value: unknown): Account {
  return value === "supplier" || value === "buyer" ? value : "staff";
}

async function signIn(form: FormData) {
  "use server";
  const account = accountType(form.get("account"));
  const invalid = `/login?account=${account}&error=1`;
  const email = String(form.get("email") ?? "").trim();
  const password = String(form.get("password") ?? "");
  if (!email || email.length > 254 || !password) redirect(invalid);

  if (account === "staff") {
    const role = await login(email, password);
    redirect(role ? consoleHome[role] : invalid);
  }

  const credentials = { email, password };
  const response = await (account === "supplier"
    ? portal("/login", credentials, "public")
    : buyerPortal("/login", "POST", credentials)).catch(() => null);
  if (!response?.ok) {
    redirect(!response || response.status >= 500 ? `/login?account=${account}&unavailable=1` : invalid);
  }
  const supplier = account === "supplier";
  const token = supplier
    ? response.headers.get("set-cookie")?.match(/^cp_supplier_session=([A-Za-z0-9_-]{43});/)?.[1]
    : (await response.json().catch(() => null))?.token;
  if (typeof token !== "string" || !/^[A-Za-z0-9_-]{43}$/.test(token)) redirect(invalid);

  (await cookies()).set(supplier ? supplierCookie : buyerCookie, token, {
    httpOnly: true, sameSite: supplier ? "strict" : "lax", secure: process.env.NODE_ENV === "production",
    maxAge: supplier ? 43200 : 604800, path: "/",
  });
  redirect(supplier ? "/supplier/dashboard" : "/buyer");
}

export default async function Login({ searchParams }: {
  searchParams: Promise<{ account?: string; error?: string; ready?: string; unavailable?: string }>;
}) {
  const query = await searchParams;
  const account = accountType(query.account);
  if (account === "staff") db();
  const user = account === "staff" ? await currentUser() : null;
  if (user) redirect(consoleHome[user.role]);
  return (
    <main id="main" className="grid min-h-screen place-items-center bg-bone px-4">
      <form action={signIn} className="w-full max-w-sm rounded-lg border border-line bg-paper p-8">
        <Link href="/" className="flex items-center gap-2.5">
          <Mark className="size-8" /><span className="font-display text-lg font-semibold">Cardboard Package</span>
        </Link>
        <h1 className="mt-7 text-2xl">Sign in</h1>
        {query.ready && <p role="status" className="mt-3 text-sm">Your password is set. Sign in to continue.</p>}
        <input type="hidden" name="account" value={account} />
        <label className="field-label mt-4" htmlFor="email">Email</label>
        <input id="email" name="email" type="email" maxLength={254} required autoComplete="username" className="field" />
        <label className="field-label mt-4" htmlFor="password">Password</label>
        <input id="password" name="password" type="password" required autoComplete="current-password" className="field" />
        {query.error && <p role="alert" className="mt-3 text-sm text-accent-deep">Check your email and password.</p>}
        {query.unavailable && <p role="alert" className="mt-3 text-sm text-accent-deep">Sign-in is temporarily unavailable.</p>}
        <button className="btn btn-ink mt-6 w-full">Sign in</button>
        {account === "supplier" && <Link className="mt-4 inline-block text-sm underline" href="/supplier/forgot-password">Reset password</Link>}
      </form>
    </main>
  );
}
